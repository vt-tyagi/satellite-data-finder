"""
Which satellite data exist over my site? Lists past passes that have a real file in the open catalogues.

  python satellite_data_finder.py --lat 28.6 --lon 77.2 --start 2024-10-01 --end 2024-10-31
  python satellite_data_finder.py --lat 28.6 --lon 77.2 --start 2024-10-01 --end 2024-10-07 --radius 150
  python satellite_data_finder.py --box 70 5 80 15 --start 2024-10-01 --end 2024-10-07
  python satellite_data_finder.py --lat 48.9 --lon 2.3 --start 2025-07-01 --end 2025-07-20 --satellites earthcare_cpr gpm_dpr
  python satellite_data_finder.py --lat 28.6 --lon 77.2 --start 2026-07-01 --end 2026-07-31 --satellites sar rain
  python satellite_data_finder.py --list

Every row of the result is a file found in an open catalogue (NASA, ESA, Copernicus, ISRO MOSDAC, NOAA or EUMETSAT).
The satellites are in satellite_list.py.
Searching needs no login, downloading the files does. All times are UTC. Past data only, no predictions.
"""
import argparse
import itertools
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.cookiejar import DefaultCookiePolicy
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import shapely
from scipy.interpolate import CubicSpline

from satellite_list import catalogues, satellites

# ---------------- settings ----------------
here = Path(__file__).resolve().parent
sites_file = here / "sites.csv"
default_radius_km = 150       # a pass is listed if its data come this close to the site (for an area: only data inside it)
step_seconds = 0.1            # step along the satellite track when looking for the closest point
strips_per_orbit = 25         # in the footprints of the GPM project files
search_margin_km = 200        # catalogue footprints are rough: search wider, then calculate the real distance
max_area_reach_km = 2500      # an area may reach this far from its centre
max_tile_area_reach_km = 500  # satellites with many small tiles (Sentinel-2) are searched only for areas up to this size
min_elevation_deg = 10        # geostationary satellite must be this high above the horizon

nasa_url = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
esa_url = "https://catalog.maap.eo.esa.int/catalogue/collections/{}/items"
copernicus_url = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
noaa_url = "https://{}.s3.amazonaws.com/"
mosdac_url = "https://mosdac.gov.in/apios/datasets.json"
eumetsat_url = "https://api.eumetsat.int/data/browse/1.0.0/collections/{}/dates/{:%Y/%m/%d}/products"
searches_at_once = 5
searches_of_all_visitors = 10  # when several people use the web page at the same time

earth_radius_km = 6371.0
metop_inclination_deg = 98.7
metop_orbit_seconds = 29 * 86400 / 412       # MetOp repeats its track after 412 orbits in 29 days


free_places = threading.Semaphore(searches_of_all_visitors)
web = requests.Session()            # keeps the connections open: a new secure connection for every question is slow
web.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=searches_of_all_visitors))
web.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))      # visitors share the connections, so keep no cookies


# ---------------- small geometry helpers ----------------
def to_xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=-1)


def to_lonlat(xyz):
    return np.degrees(np.arctan2(xyz[..., 1], xyz[..., 0])), np.degrees(np.arctan2(xyz[..., 2], np.hypot(xyz[..., 0], xyz[..., 1])))


def distance_km(a, b):
    """Distance between unit vectors (good for very small distances too)."""
    return 2 * earth_radius_km * np.arcsin(np.clip(np.linalg.norm(a - b, axis=-1) / 2, 0, 1))


def middle(a, b):
    return (a + b) / np.linalg.norm(a + b, axis=-1, keepdims=True)


# ---------------- search area: a polygon instead of a point ----------------
def make_area(lon=(), lat=(), outlines=None):
    """
    Area from the corners of a polygon. The sides are straight in longitude and latitude, as drawn on a world map.
    For a country with islands give a list of outlines: make_area(outlines=[...]).
    Keeps some hundred points on the border and at least 100 inside, equally spaced: the part of them that is covered is the covered part of the area.
    """
    if outlines is None:
        corners = np.column_stack([lon, lat]).astype(float)
        if len(corners) > 1 and (corners[0] == corners[-1]).all():
            corners = corners[:-1]
        if len(corners) < 3:
            raise ValueError("an area needs at least 3 corners")
        after = np.roll(corners, -1, axis=0)
        length = np.linalg.norm(after - corners, axis=1)
        outlines = [np.concatenate([a + np.linspace(0, 1, n, endpoint=False)[:, None] * (b - a)
                                    for a, b, n in zip(corners, after, np.ceil(200 * length / length.sum()).astype(int) + 1)])]
    outlines = [to_xyz(*np.array(o).T) for o in outlines]
    border = np.concatenate(outlines)
    centre = border.mean(axis=0) / np.linalg.norm(border.mean(axis=0))
    area = dict(centre=centre, reach_km=distance_km(border, centre).max())
    area["lon"], area["lat"] = (float(x) for x in to_lonlat(centre))
    if area["reach_km"] > max_area_reach_km:
        raise ValueError(f"the area is too large, it may reach {max_area_reach_km} km from its centre")
    polygon = shapely.union_all([shapely.make_valid(shapely.Polygon(project(o, area))) for o in outlines]) if len(outlines) > 1 else shapely.Polygon(project(border, area))
    border = border[::len(border) // 500 + 1]
    if not polygon.is_valid or polygon.area == 0:
        raise ValueError("the sides of the area cross each other")
    step = np.sqrt(polygon.area / 400)
    inside = np.empty((0, 2))
    while len(inside) < 100:
        west, south, east, north = polygon.bounds
        x, y = np.meshgrid(np.arange(west + step / 2, east, step), np.arange(south + step / 2, north, step))
        inside = np.column_stack([x.ravel(), y.ravel()])
        inside = inside[shapely.contains_xy(polygon, inside)]
        step /= 1.5
    return area | dict(polygon=polygon, border=border, inside=from_project(inside, area))


def make_box(west, south, east, north):
    """Area between two longitudes and two latitudes. If east is smaller than west, the box crosses the date line."""
    if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south < north <= 90) or (east - west) % 360 == 0:
        raise ValueError("a box needs longitudes from -180 to 180, latitudes from -90 to 90, south below north, and west different from east")
    east = east + 360 if east < west else east
    return make_area([west, east, east, west], [south, south, north, north])


def local_axes(area):
    lon = np.radians(area["lon"])
    east = np.array([-np.sin(lon), np.cos(lon), 0])
    return east, np.cross(area["centre"], east)


def project(xyz, area):
    """Flat map around the centre of the area, in km (distances from the centre are exact)."""
    east, north = local_axes(area)
    x, y = xyz @ east, xyz @ north
    sine = np.hypot(x, y)
    scale = earth_radius_km * np.arctan2(sine, xyz @ area["centre"]) / np.maximum(sine, 1e-12)
    return np.column_stack([x * scale, y * scale])


def from_project(xy, area):
    east, north = local_axes(area)
    distance = np.maximum(np.hypot(xy[:, 0], xy[:, 1]), 1e-9)[:, None]
    direction = (xy[:, :1] * east + xy[:, 1:] * north) / distance
    return np.cos(distance / earth_radius_km) * area["centre"] + np.sin(distance / earth_radius_km) * direction


def covered_part(to_border, to_inside):
    """Words for covers_site and the covered percent, from the distances of the border and inside points to the data."""
    percent = 100 * np.mean(to_inside == 0)
    if percent == 100 and (to_border == 0).all():
        return "yes", 100
    if percent > 0 or (to_border == 0).any():
        return "partly", int(np.clip(round(percent), 1, 99))
    return "no", 0


# ---------------- track of the swath centre: seconds since file start, unit vectors ----------------
def smooth_track(seconds, points):
    """Smooth curve through the known points. The unit vectors avoid trouble at the date line and the poles."""
    t = np.arange(seconds[0], seconds[-1], step_seconds)
    xyz = CubicSpline(seconds, points)(t)
    return t, xyz / np.linalg.norm(xyz, axis=1, keepdims=True)


def tracks_from_strips(rings, duration, scan_seconds):
    """
    GPM project files: the footprint is a chain of 25 strips with the same number of scans, only the last one is shorter.
    Strips can be missing where data are missing, so this returns a list of tracks, one for each piece without a gap.
    """
    if len(rings) < 2 or any(len(r) != 5 for r in rings):
        return []
    corners = [to_xyz(r[:, 0], r[:, 1]) for r in rings]            # start left, end left, end right, start right
    starts = np.array([middle(c[0], c[3]) for c in corners])
    ends = np.array([middle(c[1], c[2]) for c in corners])
    steps = distance_km(starts[:-1], starts[1:])
    number = np.append(0, np.cumsum(np.round(steps / np.median(steps)))).astype(int)        # a missing strip is a double step
    length = distance_km(starts, ends)
    if number[-1] != strips_per_orbit - 1 or (length > 1.1 * np.median(length)).any():        # a long strip has a gap inside: see tracks_with_gaps
        return []
    seconds_per_strip = np.ceil(round(duration / scan_seconds) / strips_per_orbit) * scan_seconds
    # neighbouring strips overlap a little or are shifted by a satellite manoeuvre
    breaks = np.where((np.diff(number) > 1) | (distance_km(ends[:-1], starts[1:]) > 150))[0] + 1
    tracks = []
    for piece in np.split(np.arange(len(rings)), breaks):
        joints = middle(ends[piece[:-1]], starts[piece[1:]])
        points = np.concatenate([starts[piece[:1]], joints, ends[piece[-1:]]])
        seconds = np.append(number[piece], number[piece[-1]] + 1) * seconds_per_strip
        tracks.append(smooth_track(np.minimum(seconds, duration), points))
    return tracks


def tracks_with_gaps(rings, duration):
    """
    The same chain of strips, but with data missing inside some strips: these are longer than the others.
    The time follows from the angle along the orbit, seen without the turn of the Earth (one file is one full orbit).
    Returns the tracks of the good strips and of the strips with a gap.
    """
    if len(rings) < 10 or any(len(r) != 5 for r in rings):
        return [], []
    corners = [to_xyz(r[:, 0], r[:, 1]) for r in rings]
    starts = np.array([middle(c[0], c[3]) for c in corners])
    ends = np.array([middle(c[1], c[2]) for c in corners])
    lon, lat = to_lonlat(np.concatenate([starts, ends[-1:]]))
    seconds = np.linspace(0, duration, len(lon))
    for _ in range(20):
        fixed_sky = to_xyz(lon + 360 * seconds / 86164, lat)
        angle = np.append(0, np.cumsum(distance_km(fixed_sky[:-1], fixed_sky[1:]))) / earth_radius_km
        seconds = duration * angle / angle[-1]
    if not 355 < np.degrees(angle[-1]) < 365:           # not a full orbit: unknown how much is missing at the start or the end
        return [], []
    length = distance_km(starts, ends)
    good = length < 1.1 * np.median(length)
    follows = (distance_km(ends[:-1], starts[1:]) < 150) & good[:-1] & good[1:]
    tracks = []
    for piece in np.split(np.arange(len(rings)), np.where(~follows)[0] + 1):
        if good[piece[0]]:
            last = piece[-1]
            # the end of a strip before a gap: as long after its start as for the other strips
            strip_seconds = np.median(np.diff(seconds)[good[:-1].nonzero()[0]] if last < len(rings) - 1 else [duration - seconds[last]])
            points = np.concatenate([starts[piece[:1]], middle(ends[piece[:-1]], starts[piece[1:]]), ends[[last]]])
            tracks.append(smooth_track(np.append(seconds[piece], seconds[last] + strip_seconds), points))
    gaps = []
    sky = to_xyz(lon + 360 * seconds / 86164, lat)
    for i in np.where(~good)[0]:             # part of a circle in the sky, from the start of this strip to the start of the next one
        t = np.arange(seconds[i], seconds[i + 1], step_seconds)
        part, whole = ((t - seconds[i]) / (seconds[i + 1] - seconds[i]))[:, None], np.arccos(np.clip(sky[i] @ sky[i + 1], -1, 1))
        lon_sky, lat_sky = to_lonlat((np.sin((1 - part) * whole) * sky[i] + np.sin(part * whole) * sky[i + 1]) / np.sin(whole))
        gaps.append((t, to_xyz(lon_sky - 360 * t / 86164, lat_sky)))
    return tracks, gaps


def metop_track(start_point, ascending, t):
    """Circular, sun-synchronous MetOp orbit that is over start_point at t = 0."""
    lon0, lat0 = to_lonlat(start_point)
    lat0 = np.degrees(np.arctan(0.99330562 * np.tan(np.radians(lat0))))        # geodetic to geocentric
    tilt = np.radians(metop_inclination_deg)
    if abs(np.sin(np.radians(lat0))) > np.sin(tilt):
        return None
    angle0 = np.arcsin(np.sin(np.radians(lat0)) / np.sin(tilt))
    angle0 = angle0 if ascending else np.pi - angle0
    angle = angle0 + 2 * np.pi * t / metop_orbit_seconds
    turn = lambda a: np.degrees(np.arctan2(np.cos(tilt) * np.sin(a), np.cos(a)))
    lon = lon0 + turn(angle) - turn(angle0) - 360 * t / 86400         # the orbit plane follows the sun
    lat = np.degrees(np.arctan(np.tan(np.arcsin(np.sin(tilt) * np.sin(angle))) / 0.99330562))
    return to_xyz(lon, lat)


def metop_start(rings, duration):
    """
    ASCAT: the footprint is only an outline. Its first and last scan lines are edges as long as the swath is wide.
    Take the pair of edges that fits the orbit: starting at one edge, the satellite is at the other when the file ends.
    Returns the start point and "ascending", or None (for example for a file with a gap).
    """
    edges, cut_edges = [], []
    for r in rings:
        xyz = to_xyz(r[:, 0], r[:, 1])
        length = distance_km(xyz[:-1], xyz[1:])
        cut_at_date_line = (np.abs(r[:-1, 0]) == 180) & (np.abs(r[1:, 0]) == 180)
        edges += [middle(xyz[i], xyz[i + 1]) for i in np.where((length > 1500) & (length < 1950) & ~cut_at_date_line)[0]]
        # edges that stop at the date line: (side, latitude there, other end)
        for i in range(len(r) - 1):
            for on_line, other in ((i, i + 1), (i + 1, i)):
                if abs(r[on_line, 0]) == 180 and abs(r[other, 0]) != 180 and length[i] < 1950:
                    cut_edges.append((np.sign(r[on_line, 0]), r[on_line, 1], xyz[other]))
    # a scan line across the date line is stored in two pieces: join them
    for side_a, lat_a, end_a in cut_edges:
        for side_b, lat_b, end_b in cut_edges:
            if side_a > 0 > side_b and abs(lat_a - lat_b) < 0.01 and 1500 < distance_km(end_a, end_b) < 1950:
                edges.append(middle(end_a, end_b))
    best_error, best = 60, None         # km
    for i, first in enumerate(edges):
        for ascending in (True, False):
            end = metop_track(first, ascending, np.array([duration]))
            if end is None:
                continue
            for j, last in enumerate(edges):
                error = distance_km(end[0], last)
                if i != j and error < best_error:
                    best_error, best = error, (first, ascending)
    return best


def metop_tracks(files):
    """Track of every ASCAT file, one at a time to save memory. A file without a clear start takes the orbit of the file nearest in time."""
    starts = [metop_start(f["rings"], (f["end"] - f["start"]).total_seconds()) for f in files]
    known = [i for i, s in enumerate(starts) if s is not None]
    for i, f in enumerate(files):
        t = np.arange(0, (f["end"] - f["start"]).total_seconds(), step_seconds)
        nearest = min(known, key=lambda k: abs(files[k]["start"] - f["start"]), default=None)
        if nearest is None or abs(files[nearest]["start"] - f["start"]) > pd.Timedelta(days=5) or len(t) == 0:
            yield None
        else:
            shift = (f["start"] - files[nearest]["start"]).total_seconds()
            yield t, metop_track(*starts[nearest], t + shift)


def km_between(ring, following):
    """From the end of one piece to the start of the next one."""
    return distance_km(to_xyz(*ring[-1]), to_xyz(*following[0]))


def track_from_line(rings, duration):
    """
    Ground track of CloudSat and CALIPSO: the points are not at equal times.
    The satellite turns at a steady rate, so the time follows from the angle between the points, seen without the turn of the Earth.
    """
    # NASA stores the pieces of many CALIPSO files in the wrong order: the right order gives the shortest way
    orders = itertools.permutations(range(len(rings))) if len(rings) <= 5 else [range(len(rings)), range(len(rings))[::-1]]
    rings = min(([rings[i] for i in order] for order in orders), key=lambda r: sum(km_between(a, b) for a, b in zip(r[:-1], r[1:])))
    points = np.concatenate(rings)
    points[:, 0] = np.where(points[:, 0] == -180, 180, points[:, 0])        # the line is cut at the date line, both ends are the same point
    keep = np.append(True, distance_km(to_xyz(*points[:-1].T), to_xyz(*points[1:].T)) > 1)
    points = points[keep]
    if len(points) < 4:
        return None
    seconds = np.linspace(0, duration, len(points))
    for _ in range(20):
        fixed_sky = to_xyz(points[:, 0] + 360 * seconds / 86164, points[:, 1])
        angle = np.append(0, np.cumsum(distance_km(fixed_sky[:-1], fixed_sky[1:])))
        seconds = duration * angle / angle[-1]
    km_per_second = angle[-1] / duration
    if not 6.5 < km_per_second < 7.0:        # all these satellites move 6.7 km/s over the ground: pieces are missing or in the wrong order
        return None
    return smooth_track(seconds, to_xyz(*points.T))


def one_orbit(duration, inclination, starts_at, step):
    """One orbit that starts at its southernmost or northernmost point and crosses the equator northward at longitude 0."""
    tilt = np.radians(inclination)
    t = np.arange(0, duration, step)
    crossing = duration * (1 / 4 if starts_at == "south" else 3 / 4)
    angle = 2 * np.pi * (t - crossing) / duration
    lon = np.degrees(np.arctan2(np.cos(tilt) * np.sin(angle), np.cos(angle))) - 360 * (t - crossing) / 86400
    lat = np.degrees(np.arctan(np.tan(np.arcsin(np.sin(tilt) * np.sin(angle))) / 0.99330562))
    return t, lon, lat


def equator_longitude(rings, duration, inclination, starts_at, half_width):
    """Turn the orbit around the Earth until the outline has the same distance from it everywhere."""
    outline = np.concatenate(rings) if rings else np.empty((0, 2))
    outline = outline[(np.abs(outline[:, 1]) < 60) & (np.abs(outline[:, 0]) < 179.9)]
    if len(outline) < 10:
        return None
    outline = to_xyz(outline[:, 0], outline[:, 1])
    _, lon, lat = one_orbit(duration, inclination, starts_at, 20)

    def distances(turn):
        return 2 * earth_radius_km * np.arcsin(np.sqrt(np.clip((1 - (outline @ to_xyz(lon + turn, lat).T).max(axis=1)) / 2, 0, 1)))

    def misfit(turn):
        d = distances(turn)
        return np.median(np.abs(d - np.median(d))) + max(abs(np.median(d) - half_width) - 80, 0)        # the width must be about right

    best = min(np.arange(0, 360, 3), key=misfit)
    best = min(np.arange(best - 3, best + 3, 0.25), key=misfit)
    return best if misfit(best) < 40 else None


def orbit_tracks(files, inclination, starts_at, half_width):
    """
    QuikSCAT, OSCAT, ScatSat: every file is one orbit, from its southernmost or northernmost point to the next one.
    These orbits cross the equator at the same local time every time. A file with a poor outline takes it from the file nearest in time.
    Gives one track at a time to save memory.
    """
    durations = [(f["end"] - f["start"]).total_seconds() for f in files]
    whole = [5900 < d < 6150 for d in durations]
    longitudes = [equator_longitude(f["rings"], d, inclination, starts_at, half_width) if w else None for f, d, w in zip(files, durations, whole)]
    known = [i for i, x in enumerate(longitudes) if x is not None]
    for i, f in enumerate(files):
        k = min(known, key=lambda k: abs(files[k]["start"] - f["start"]), default=None)
        if k is None or not whole[i] or abs(files[k]["start"] - f["start"]) > pd.Timedelta(days=5):
            yield None
            continue
        later = (f["start"] - files[k]["start"]).total_seconds()
        t, lon, lat = one_orbit(durations[i], inclination, starts_at, step_seconds)
        yield t, to_xyz(lon + longitudes[k] - 360 * later / 86400, lat)


def swath_of(satellite, start):
    change_day, old_swath = satellite.get("swath_before", ("1900-01-01", None))
    return old_swath if start < pd.Timestamp(change_day) else satellite["swath_km"]


# ---------------- scenes: outline of a small area ----------------
def distance_to_scene(ring, lon, lat):
    """0 if the site is inside the outline, otherwise km to its nearest edge."""
    corners = to_xyz(ring[:, 0], ring[:, 1])
    part = np.linspace(0, 1, 200)[:, None]
    edge = np.concatenate([a + part * (b - a) for a, b in zip(corners[:-1], corners[1:])])
    edge = edge / np.linalg.norm(edge, axis=1, keepdims=True)
    site = to_xyz(lon, lat)
    # distance to every edge (a great circle): sideways if the site is beside the edge, otherwise to its nearest corner
    first, last = corners[:-1], corners[1:]
    normal = np.cross(first, last)
    length = np.linalg.norm(normal, axis=1)
    first, last, normal = (x[length > 1e-12] for x in (first, last, normal / np.maximum(length, 1e-12)[:, None]))
    beside = ((np.cross(normal, first) @ site) >= 0) & ((np.cross(last, normal) @ site) >= 0)
    sideways = earth_radius_km * np.arcsin(np.clip(np.abs(normal @ site), 0, 1))
    to_edge = min(distance_km(corners, site).min(), np.where(beside, sideways, np.inf).min(initial=np.inf))
    # direction from the site to every point of the outline: if they turn once around the site, it is inside
    east = np.array([-np.sin(np.radians(lon)), np.cos(np.radians(lon)), 0])
    north = np.cross(site, east)
    direction = np.unwrap(np.arctan2(edge @ east, edge @ north))
    inside = abs(direction[-1] - direction[0]) > np.pi and np.dot(corners.mean(axis=0), site) > 0
    return 0.0 if inside or to_edge < 0.001 else to_edge          # a site on the edge is covered


def scene_and_area(rings, area):
    """Distance from the area to the scene, "yes", "partly" or "no", and the covered percent."""
    pieces = []
    for ring in rings:
        corners = to_xyz(ring[:, 0], ring[:, 1])
        part = np.linspace(0, 1, 20, endpoint=False)[:, None]
        edge = np.concatenate([a + part * (b - a) for a, b in zip(corners[:-1], corners[1:])])
        pieces.append(shapely.make_valid(shapely.Polygon(project(edge / np.linalg.norm(edge, axis=1, keepdims=True), area))))
    scene = shapely.union_all(pieces)
    percent = 100 * scene.intersection(area["polygon"]).area / area["polygon"].area
    if percent > 99.99:
        return 0.0, "yes", 100
    if percent > 0:
        return 0.0, "partly", int(np.clip(round(percent), 1, 99))
    return scene.distance(area["polygon"]), "no", 0


def add_scene(rows, key, f, lon, lat, start, end, radius, area=None):
    satellite = satellites[key]
    extra = {}
    if area and f["rings"]:
        to_data, covers, percent = scene_and_area(f["rings"], area)
        if covers == "no" and radius == 0:         # it only touches the border
            return
        extra = dict(covered_percent=percent)
    else:
        to_data = min((distance_to_scene(r, lon, lat) for r in f["rings"]), default=np.nan)
        covers = "yes" if to_data == 0 else "no"
    middle_time = f["start"] + (f["end"] - f["start"]) / 2
    if to_data > (0 if satellite.get("only_covering") else radius) or not start <= middle_time < end:
        return
    known = np.isfinite(to_data)
    note = "middle of the file, the pass is within a few minutes" if f["end"] - f["start"] > pd.Timedelta(minutes=2) else ""
    rows.append(dict(satellite=key, time_utc=middle_time.round("s"), distance_to_data_km=round(to_data, 1), covers_site=covers if known else "unknown",
                     track_distance_km=np.nan, direction="", file_start=f["start"], file_end=f["end"], file=f["file"], link=f["link"], note=note) | extra)


# ---------------- closest approach ----------------
def closest_points(t, track, site_xyz):
    """All closest approaches in one file: an orbit can pass a high-latitude site twice."""
    d = distance_km(track, site_xyz)
    padded = np.concatenate([[np.inf], d, [np.inf]])
    lowest = np.where((d < padded[:-2]) & (d <= padded[2:]))[0]
    for i in lowest:
        before, after = max(i - 50, 0), min(i + 50, len(t) - 1)
        rising = to_lonlat(track[after])[1] > to_lonlat(track[before])[1]
        at_file_end = i in (0, len(t) - 1)
        beyond = 0
        if at_file_end:              # the site can lie ahead of the last scan or behind the first one: how far along the track?
            forward = track[after] - track[before]
            to_site = site_xyz - track[i]
            beyond = d[i] * abs(np.dot(forward, to_site)) / max(np.linalg.norm(forward) * np.linalg.norm(to_site), 1e-12)
        yield t[i], d[i], "ascending" if rising else "descending", at_file_end, beyond


def add_unknown(rows, key, f, start, end):
    if f["end"] <= start or f["start"] >= end:
        return
    rows.append(dict(satellite=key, time_utc=pd.NaT, distance_to_data_km=np.nan, covers_site="unknown", track_distance_km=np.nan, direction="",
                     file_start=f["start"], file_end=f["end"], file=f["file"], link=f["link"], note="outline unclear: no pass time, it may or may not cover the place"))


def pass_note(satellite, at_file_end):
    return "; ".join(n for n in (satellite.get("note"), "the data end or have a gap here, see also the rows before and after" if at_file_end else "") if n)


def area_passes(t, track, area, near, far, radius):
    """
    All passes of one track over the area, as (seconds, distance to data, "yes"/"partly"/"no", covered percent, distance of the centre, direction, at_file_end).
    One pass is a stretch of the track that stays close enough to the area.
    """
    step = np.unique(np.append(np.arange(0, len(t), round(1 / step_seconds)), len(t) - 1))         # 1 s is enough here
    t, track = t[step], track[step]
    to_centre = distance_km(track, area["centre"])
    close = np.where(to_centre < area["reach_km"] + far + radius + 20)[0]
    for piece in np.split(close, np.where(np.diff(close) > 1)[0] + 1):
        if len(piece) < 2:
            continue
        if far <= 1:                # radar or lidar that sees only a line: where does it cross the area?
            xy = project(track[piece], area)
            to_data = shapely.LineString(xy).distance(area["polygon"])
            to_data = 0.0 if to_data < 1 else to_data
            if to_data > radius:
                continue
            i = piece[np.lexsort((to_centre[piece], shapely.distance(shapely.points(xy), area["polygon"]).round(1)))[0]]
            covers, percent, at_file_end = "partly" if to_data == 0 else "no", np.nan, i in (0, len(t) - 1)
        else:
            points = np.concatenate([area["border"], area["inside"]])
            closeness = points @ track[piece].T          # largest at the nearest scan, much faster than all the distances
            nearest = piece[closeness.argmax(axis=1)]
            distance = 2 * earth_radius_km * np.arcsin(np.sqrt(np.clip((1 - closeness.max(axis=1)) / 2, 0, 1)))
            # points ahead of the last scan or behind the first one: how far along the track?
            beyond = np.zeros(len(points))
            for file_end, neighbour in ((0, 1), (len(t) - 1, len(t) - 2)):
                forward = track[file_end] - track[neighbour]
                here = nearest == file_end
                beyond[here] = np.maximum((points[here] - track[file_end]) @ forward / np.linalg.norm(forward) * earth_radius_km, 0)
            beyond = np.minimum(beyond, distance)
            sideways = np.sqrt(distance ** 2 - beyond ** 2)
            to_data = np.hypot(np.maximum(np.maximum(near - sideways, sideways - far), 0), beyond)
            to_data[to_data < 1] = 0
            seen = to_data <= radius
            if not seen.any():
                continue
            covers, percent = covered_part(to_data[:len(area["border"])], to_data[len(area["border"]):])
            at_file_end = (beyond[sideways <= far] > 1).any()
            window = np.arange(nearest[seen].min(), nearest[seen].max() + 1)
            i = window[to_centre[window].argmin()]
            to_data = to_data.min()
        before, after = max(i - 5, 0), min(i + 5, len(t) - 1)
        rising = track[after][2] > track[before][2]
        yield t[i], to_data, covers, percent, to_centre[i], "ascending" if rising else "descending", at_file_end


def add_passes(rows, key, f, tracks, site_xyz, start, end, radius, area=None):
    satellite = satellites[key]
    if not tracks:
        add_unknown(rows, key, f, start, end)
        return
    row = dict(satellite=key, file_start=f["start"], file_end=f["end"], file=f["file"], link=f["link"])
    near, far = swath_of(satellite, f["start"])
    if area:
        for seconds, to_data, covers, percent, to_centre, direction, at_file_end in (p for track in tracks for p in area_passes(*track, area, near, far, radius)):
            pass_time = f["start"] + pd.Timedelta(seconds=float(seconds))
            if start <= pass_time < end:
                rows.append(row | dict(time_utc=pass_time.round("s"), distance_to_data_km=round(float(to_data), 1), covers_site=covers, covered_percent=percent,
                                       track_distance_km=round(float(to_centre), 1), direction=direction, note=pass_note(satellite, at_file_end)))
        return
    for seconds, track_distance, direction, at_file_end, beyond in (p for track in tracks for p in closest_points(*track, site_xyz)):
        sideways = np.sqrt(max(track_distance ** 2 - beyond ** 2, 0))
        to_data = np.hypot(max(near - sideways, sideways - far, 0), beyond)
        to_data = 0 if to_data < 1 else to_data              # as good as the positions are known
        pass_time = f["start"] + pd.Timedelta(seconds=float(seconds))
        if to_data <= radius and start <= pass_time < end:
            rows.append(row | dict(time_utc=pass_time.round("s"), distance_to_data_km=round(to_data, 1), covers_site="yes" if to_data == 0 else "no",
                                   track_distance_km=round(track_distance, 1), direction=direction,
                                   note=pass_note(satellite, at_file_end)))


# ---------------- catalogues ----------------
def ask(url, params, headers=None):
    for wait in (3, 10, None):
        try:
            answer = web.get(url, params=params, headers=headers, timeout=60)
            answer.raise_for_status()
            return answer
        except requests.RequestException as error:
            refused = error.response is not None and 400 <= error.response.status_code < 500 and error.response.status_code != 429
            if wait is None or refused:        # a refused request stays refused, no use to try again
                raise
            print(f"  {type(error).__name__}, next try in {wait} s", flush=True)
            time.sleep(wait)


def utc(text):
    return pd.Timestamp(text).tz_convert(None) if pd.Timestamp(text).tz else pd.Timestamp(text)


def nisar_scene(name):
    """Track, frame, mode and polarisation: two different NISAR scenes can start in the same second."""
    scene = re.search(r"_GCOV_\d+_\d+_[AD]_\d+_\d+_[A-Z]+_", name)
    return scene[0] if scene else ""


def search_nasa(product, lon, lat, start, end, radius, same_file="1min"):
    """same_file: files that start in the same minute (or second, for scenes) are versions of one file."""
    lat = np.clip(lat, -89.999, 89.999)          # NASA refuses a circle exactly around a pole
    params = {"short_name": product, "circle": f"{lon:.6f},{lat:.6f},{radius * 1000:.0f}", "temporal": f"{start.isoformat()}Z,{end.isoformat()}Z", "page_size": 200}
    found, page_key, read = {}, None, 0
    while True:
        answer = ask(nasa_url, params, {"CMR-Search-After": page_key} if page_key else None)
        items = answer.json()["items"]
        read += len(items)
        for item in items:
            u = item["umm"]
            period = u["TemporalExtent"]["RangeDateTime"]
            shape = u.get("SpatialExtent", {}).get("HorizontalSpatialDomain", {}).get("Geometry", {})
            outlines = [g["Boundary"]["Points"] for g in shape.get("GPolygons", [])] or [g["Points"] for g in shape.get("Lines", [])]
            links = [x["URL"] for x in u.get("RelatedUrls", []) if x["Type"] == "GET DATA" and x["URL"].startswith("http")]
            name = next((x["Identifier"] for x in u.get("DataGranule", {}).get("Identifiers", []) if x["IdentifierType"] == "ProducerGranuleId"), u["GranuleUR"])
            f = dict(start=utc(period["BeginningDateTime"]), end=utc(period["EndingDateTime"]), file=name, link=links[0] if links else "",
                     version=("NRT" not in u["CollectionReference"].get("Version", ""), u["CollectionReference"].get("Version", "")),      # preliminary files (NRT) disappear later
                     scene=nisar_scene(name),
                     rings=[np.array([[p["Longitude"], p["Latitude"]] for p in points]) for points in outlines])
            same_orbit = f["start"].round(same_file), f["scene"]
            # the same orbit can exist in several product versions: keep the newest
            if same_orbit not in found or f["version"] >= found[same_orbit]["version"]:
                found[same_orbit] = f
        page_key = answer.headers.get("CMR-Search-After")
        if not page_key or not items:
            if read < int(answer.headers["CMR-Hits"]):
                raise RuntimeError(f"list of {product} is not complete: {read} of {answer.headers['CMR-Hits']} files")
            return list(found.values())


def search_boxes(lon, lat, radius):
    """Boxes (west, south, east, north) around the site, two if the area crosses the date line."""
    high = radius / 111.0
    south, north = max(lat - high, -90), min(lat + high, 90)
    if max(abs(south), abs(north)) > 88:
        return [(-180, south, 180, north)]
    wide = high / np.cos(np.radians(max(abs(south), abs(north))))
    west, east = lon - wide, lon + wide
    if wide >= 180:
        return [(-180, south, 180, north)]
    if west < -180:
        return [(west + 360, south, 180, north), (-180, south, east, north)]
    if east > 180:
        return [(west, south, 180, north), (-180, south, east - 360, north)]
    return [(west, south, east, north)]


def search_esa(collection, product, lon, lat, start, end, radius):
    found = {}
    for box in search_boxes(lon, lat, radius):
        first = 1
        while True:
            page = ask(esa_url.format(collection), {"bbox": ",".join(f"{x:.4f}" for x in box), "datetime": f"{(start - pd.Timedelta(hours=1)).isoformat()}Z/{end.isoformat()}Z",
                                                    "productType": product, "limit": 100, "startRecord": first}).json()
            for item in page["features"]:
                p = item["properties"]
                line = np.array(item["geometry"]["coordinates"]) if item["geometry"]["type"] == "LineString" else None
                f = dict(start=utc(p["start_datetime"]), end=utc(p["end_datetime"]), file=item["id"], link="",          # the address in the catalogue opens only for programs with a key
                         line=line, version=p.get("created", ""))
                frame = item["id"].split("_")[-1]
                # a frame can exist in several processing versions: keep the newest
                if frame not in found or f["version"] >= found[frame]["version"]:
                    found[frame] = f
            first += len(page["features"])
            if first > page["numberMatched"]:
                break
            if not page["features"]:
                raise RuntimeError(f"list of {product} is not complete: {first - 1} of {page['numberMatched']} files")
    return list(found.values())


def search_copernicus(collection, product, lon, lat, start, end, radius):
    found = {}
    first_start = start - pd.Timedelta(minutes=10)        # files last a few minutes; asking for their end time is very slow
    for west, south, east, north in search_boxes(lon, lat, radius):
        area = f"POLYGON(({west:.4f} {south:.4f},{east:.4f} {south:.4f},{east:.4f} {north:.4f},{west:.4f} {north:.4f},{west:.4f} {south:.4f}))"
        where = (f"Collection/Name eq '{collection}' and contains(Name,'{product}') and OData.CSC.Intersects(area=geography'SRID=4326;{area}')"
                 f" and ContentDate/Start ge {first_start.isoformat()}.000Z and ContentDate/Start lt {end.isoformat()}.000Z")
        first = 0
        while True:
            page = ask(copernicus_url, {"$filter": where, "$orderby": "ContentDate/Start asc", "$top": 200, "$skip": first, "$count": "true"}).json()
            total, page = page["@odata.count"], page["value"]
            for item in page:
                shape = item.get("GeoFootprint") or {}
                outlines = [shape["coordinates"]] if shape.get("type") == "Polygon" else shape.get("coordinates", [])
                f = dict(start=utc(item["ContentDate"]["Start"]), end=utc(item["ContentDate"]["End"]), file=item["Name"], version=item["PublicationDate"],
                         link="", rings=[np.array(o[0])[:, :2] for o in outlines])
                tile = re.search(r"_T\d\d[A-Z]{3}_", item["Name"])
                same = (item["Name"][:3], f["start"].round("s"), tile[0] if tile else "")
                if same not in found or f["version"] >= found[same]["version"]:          # keep the newest processing
                    found[same] = f
            first += len(page)
            if first >= total:
                break
            if not page:
                raise RuntimeError(f"list of {product} is not complete: {first} of {total} files")
    return list(found.values())


def days_of(start, end):
    return pd.date_range(start.normalize(), end - pd.Timedelta(seconds=1), freq="D")


def search_noaa(bucket, folder, start, end):
    """GOES: one file per scan. Himawari: one folder per scan, with all bands."""
    files = []
    for day in days_of(start, end):
        himawari = "himawari" in bucket
        page = ask(noaa_url.format(bucket), {"list-type": 2, "prefix": day.strftime(folder)} | ({"delimiter": "/"} if himawari else {})).text
        if "<IsTruncated>false" not in page:
            raise RuntimeError(f"list of {bucket} on {day:%Y-%m-%d} is not complete")
        if himawari:
            names = re.findall(r"<Prefix>([^<]+/\d{4}/)</Prefix>", page)
            files += [(day + pd.Timedelta(hours=int(n[-5:-3]), minutes=int(n[-3:-1])), n) for n in names]
        else:
            names = re.findall(r"<Key>([^<]+)</Key>", page)
            files += [(pd.to_datetime(re.search(r"_s(\d{13})", n)[1], format="%Y%j%H%M%S"), n) for n in names]
    # a folder cannot be downloaded, but this page shows the files in it
    page_of = noaa_url.format(bucket) + ("index.html#" if "himawari" in bucket else "")
    return [dict(time=time_, file=n.split("/")[-1] or n, link=page_of + n) for time_, n in files if start <= time_ < end]


def search_eumetsat(collection, start, end):
    files = []
    for day in days_of(start, end):
        page = ask(eumetsat_url.format(collection.replace(":", "%3A"), day), {"format": "json"}).json()
        if int(page["numberOfProducts"]) != len(page["products"]):
            raise RuntimeError(f"list of {collection} on {day:%Y-%m-%d} is not complete")
        files += [dict(time=utc(p["date"].split("/")[0]), file=p["id"], link="") for p in page["products"]]
    return [f for f in files if start <= f["time"] < end]


def elevation_of_geostationary(lon, lat, satellite_lon):
    angle = np.arccos(np.cos(np.radians(lat)) * np.cos(np.radians(lon - satellite_lon)))
    return np.degrees(np.arctan2(np.cos(angle) - 6378.137 / 42164.0, np.sin(angle)))


def ask_mosdac(product, start, end, first):
    """One page of the search, 100 files from number "first" on. None if there are no files."""
    search = {"datasetId": product, "startTime": f"{start:%Y-%m-%d}", "endTime": f"{end - pd.Timedelta(seconds=1):%Y-%m-%d}", "count": 100, "startIndex": first}
    for wait in (5, None):
        try:
            answer = web.get(mosdac_url, params=search, timeout=(15, 60))
            page = answer.json()
            if answer.status_code == 200:
                return page
            if "Data unavailable" in str(page.get("message")):       # MOSDAC says this with error 500 when there are no files
                return None
            problem = f"error {answer.status_code}: {page.get('message')}"
        except (requests.RequestException, ValueError) as error:
            problem = type(error).__name__
        if wait is None:
            raise RuntimeError(f"MOSDAC does not answer ({problem})")
        time.sleep(wait)


def search_mosdac(product, start, end):
    # the catalogue has wrong, later times for INSAT-3A (hours doubled): search one day more, the right time is in the file name
    wanted_end, end = end, end + pd.Timedelta(days=1) if product.startswith("3A-") else end
    page = ask_mosdac(product, start, end, 1)
    if page is None:
        return []
    total = page["totalResults"]
    with ThreadPoolExecutor(4) as pool:
        pages = [page] + list(pool.map(lambda first: ask_mosdac(product, start, end, first), range(101, total + 1, 100)))
    entries = {str(e["id"]): e for page in pages if page for e in page.get("entries", [])}
    if len(entries) < total:
        raise RuntimeError(f"list of {product} is not complete: {len(entries)} of {total} files")
    in_name = {key: re.search(r"_(\d\d[A-Z]{3}\d{4}_\d{4})_", e["identifier"]) for key, e in entries.items()}
    files = [dict(time=pd.to_datetime(in_name[key][1], format="%d%b%Y_%H%M") if in_name[key] else pd.to_datetime(str(e.get("dcDate") or e.get("updated") or "")[:19], format="%Y-%m-%dT%H:%M:%S", errors="coerce"), file=e["identifier"], link="") for key, e in entries.items()]
    return [f for f in files if pd.isna(f["time"]) or start <= f["time"] < wanted_end]


# ---------------- one satellite ----------------
def find_passes(key, lon, lat, start, end, radius, area=None):
    """With an area (see make_area), lon and lat are its centre."""
    reach = area["reach_km"] if area else 0
    satellite, rows, site_xyz = satellites[key], [], to_xyz(lon, lat)
    shape = satellite["shape"]
    found = {}
    for product in satellite["products"]:
        if satellite["catalogue"] == "esa":
            files = search_esa(satellite["collection"], product, lon, lat, start, end, reach + radius + search_margin_km)
        elif satellite["catalogue"] == "copernicus":
            # a search for all the small tiles around the site takes minutes: ask only for those at the site if only they are listed
            files = search_copernicus(satellite["collection"], product, lon, lat, start, end, reach + (1 if satellite.get("only_covering") else radius))
        elif shape == "scene":
            files = search_nasa(product, lon, lat, start, end, reach + radius + 50, "1s")
        else:           # footprints of whole orbits can be narrower than the real swath
            files = search_nasa(product, lon, lat, start, end, reach + radius + satellite["swath_km"][1] / 2 + search_margin_km)
        # the same scene in two products (for example first and final version): the last product in the list wins
        found |= {(f["start"].round("s"), f["file"] if satellite["catalogue"] == "copernicus" else f.get("scene", "")): f for f in files}
    files = sorted(found.values(), key=lambda f: f["start"])

    if shape == "metop":
        tracks = metop_tracks(files)
    if shape == "orbit":
        tracks = orbit_tracks(files, satellite["inclination"], satellite["starts_at"], satellite["swath_km"][1])
    for f in files:
        duration = (f["end"] - f["start"]).total_seconds()
        if shape == "scene":
            add_scene(rows, key, f, lon, lat, start, end, radius, area)
            continue
        if satellite["catalogue"] == "esa":
            line = f["line"]              # points at equal time steps
            known = line is not None and len(line) >= 4 and duration > 0
            track = smooth_track(np.linspace(0, duration, len(line)), to_xyz(line[:, 0], line[:, 1])) if known else None
        elif shape in ("metop", "orbit"):
            track = next(tracks)
        elif shape == "line" and f["rings"] and duration > 0:
            track = track_from_line(f["rings"], duration)
        else:
            track = None
        pieces, gaps = [track] if track is not None else [], []
        if shape == "strips" and duration > 0:
            pieces = tracks_from_strips(f["rings"], duration, satellite["scan_seconds"])
            if not pieces:
                pieces, gaps = tracks_with_gaps(f["rings"], duration)
            if not pieces:           # no usable track: list the file only if its outline (can be narrower than the swath) is at the place
                to_outline = min((scene_and_area([r], area)[0] if area else distance_to_scene(r, lon, lat) for r in f["rings"]), default=0)
                if to_outline > radius + 100 or f["end"] <= start or f["start"] >= end:
                    continue
        add_passes(rows, key, f, pieces, site_xyz, start, end, radius, area)
        if gaps:
            in_gaps = []
            add_passes(in_gaps, key, f, gaps, site_xyz, start, end, radius, area)
            # the time is known, but some scans are missing here
            rows += [row | dict(covers_site="unknown", distance_to_data_km=np.nan, note="data gap in this part of the file: it may or may not cover the place") | ({"covered_percent": np.nan} if area else {})
                     for row in in_gaps if row["covers_site"] != "no"]
    return rows


def check_satellite(key, lon, lat, start, end, radius, area=None):
    """Returns the text for the summary, the passes and the geostationary files."""
    satellite = satellites[key]
    first, last = pd.Timestamp(satellite["first"]), pd.Timestamp(satellite.get("last", "2100-01-01")) + pd.Timedelta(days=1)
    if end <= first or start >= last:
        return f"outside its period ({satellite['first']} to {satellite.get('last', 'now')})", [], []
    if area and satellite.get("only_covering") and area["reach_km"] > max_tile_area_reach_km:
        return f"not searched, too many small tiles: the area may reach {max_tile_area_reach_km} km from its centre", [], []
    free_places.acquire()
    try:
        if satellite["group"] != "geostationary":
            rows = [row | dict(source=catalogues[satellite["catalogue"]]["name"]) for row in find_passes(key, lon, lat, start, end, radius, area)]
            text = f"{len(rows)} files with data near the site, {sum(r['covers_site'] == 'yes' for r in rows)} cover it"
            if area:
                text = f"{len(rows)} files with data {'near' if radius else 'in'} the area, {sum(r['covers_site'] == 'yes' for r in rows)} cover it, {sum(r['covers_site'] == 'partly' for r in rows)} cover part of it"
            return text + (f" ({satellite['note']})" if rows and "note" in satellite else ""), rows, []
        lons, lats = to_lonlat(area["border"]) if area else (np.array([lon]), np.array([lat]))
        in_view = elevation_of_geostationary(lons, lats, satellite["longitude"]) >= min_elevation_deg
        what = "area" if area else "site"
        if not in_view.any():
            return f"{what} is not in view", [], []
        files = []
        for product in satellite["products"]:
            if satellite["catalogue"] == "mosdac":
                files += search_mosdac(product, start, end)
            elif satellite["catalogue"] == "noaa":
                files += search_noaa(product, satellite["folder"], start, end)
            else:
                files += search_eumetsat(product, start, end)
        rows = [dict(satellite=key, time_utc=f["time"], file=f["file"], link=f["link"], source=catalogues[satellite["catalogue"]]["name"]) for f in files]
        return f"{len(rows)} scans, {what if in_view.all() else 'part of the area'} always in view", [], rows
    except Exception as error:
        # never report "no data" when the catalogue did not answer
        return f"NOT CHECKED, catalogue problem: {type(error).__name__}: {str(error)[:150]}", [], []
    finally:
        free_places.release()


def check_satellites(chosen, lon, lat, start, end, radius, area=None):
    """Checks several satellites at once and gives each result as soon as it is ready, in the order of the list."""
    with ThreadPoolExecutor(searches_at_once) as pool:
        yield from zip(chosen, pool.map(lambda key: check_satellite(key, lon, lat, start, end, radius, area), chosen))


# ---------------- main ----------------
def main():
    sys.stdout.reconfigure(errors="replace")         # a window or file that cannot show every letter must not stop the program
    groups = list(dict.fromkeys(s["group"] for s in satellites.values()))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", help="name of a place in sites.csv")
    parser.add_argument("--lat", type=float)
    parser.add_argument("--lon", type=float)
    parser.add_argument("--box", type=float, nargs=4, metavar=("WEST", "SOUTH", "EAST", "NORTH"), help="search an area instead of a point")
    parser.add_argument("--start", help="first day, 2024-10-01")
    parser.add_argument("--end", help="last day, included")
    parser.add_argument("--radius", type=float, help=f"km, data must come this close (default: {default_radius_km} for a point, 0 for a box: only data inside it)")
    parser.add_argument("--satellites", nargs="+", default=["all"], choices=["all"] + groups + list(satellites), metavar="NAME", help=f"satellites or groups ({', '.join(groups)}), default: all, see --list")
    parser.add_argument("--output", default=str(here / "results"), help="folder for the csv files")
    parser.add_argument("--list", action="store_true", help="show the satellites and stop")
    args = parser.parse_args()

    if args.list:
        for key, s in satellites.items():
            print(f"{s['group']:14s} {key:16s} {s['name']:28s} {s['first']} to {s.get('last', 'now')}")
        return
    if (args.site is not None) + (args.box is not None) + (args.lat is not None or args.lon is not None) > 1:
        parser.error("give only one place: --site, --box, or --lat and --lon")
    area = None
    if args.box:
        try:
            area = make_box(*args.box)
        except ValueError as error:
            parser.error(str(error))
        name, lat, lon = "box_" + "_".join(f"{x:g}" for x in args.box), area["lat"], area["lon"]
    elif args.site:
        if not sites_file.exists():
            parser.error(f"--site needs the file {sites_file} with the columns site,lat,lon,place")
        try:
            sites = pd.read_csv(sites_file, dtype=str, skipinitialspace=True, index_col=False)
            sites.columns = sites.columns.str.strip()
            here_it_is = sites[sites["site"].str.strip() == args.site]
            lats, lons = pd.to_numeric(here_it_is["lat"]), pd.to_numeric(here_it_is["lon"])
        except (ValueError, KeyError) as error:
            parser.error(f"cannot read {sites_file}, it needs the columns site,lat,lon,place and must be saved as csv UTF-8 ({error})")
        if len(here_it_is) != 1:
            parser.error(f"site {args.site} is {len(here_it_is)} times in {sites_file}, it must be there once: {', '.join(sites['site'].dropna())}")
        if re.search(r"[^\w.-]", args.site):
            parser.error("the name of a site may have only letters, digits, and _ . - because it becomes the file name")
        name, lat, lon = args.site, lats.iloc[0], lons.iloc[0]
    elif args.lat is not None and args.lon is not None:
        name, lat, lon = f"{args.lat:.3f}_{args.lon:.3f}", args.lat, args.lon
    else:
        parser.error("give --site, --box, or --lat and --lon")
    if args.radius is None:
        args.radius = 0 if area else default_radius_km
    if not args.start or not args.end:
        parser.error("give --start and --end")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not 0 <= args.radius <= 2000:
        parser.error("latitude must be -90 to 90, longitude -180 to 180, radius 0 to 2000 km")
    try:
        start, end = (datetime.strptime(day, "%Y-%m-%d") for day in (args.start, args.end))
    except ValueError:
        parser.error("the dates must exist and look like 2024-10-01")
    args.start, args.end = f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}"
    if end < start:
        parser.error("--end is before --start")
    if start.date() > datetime.now(timezone.utc).date():
        parser.error("--start is in the future: this program lists only past data")
    start, end = pd.Timestamp(start), pd.Timestamp(end) + pd.Timedelta(days=1)
    folder = Path(args.output)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        parser.error(f"cannot use the folder {folder}: {error}")

    print(f"{name}: latitude {lat:.4f}, longitude {lon:.4f}, {args.start} to {args.end}, " + (f"within {args.radius:g} km\n" if args.radius else "only data inside\n"))
    chosen = [k for k, s in satellites.items() if {"all", k, s["group"]} & set(args.satellites)]
    passes, scans, summary = [], [], []
    for key, (text, rows, files) in check_satellites(chosen, lon, lat, start, end, args.radius, area):
        passes += rows
        scans += files
        summary.append(text)
        print(f"{satellites[key]['name']:28s} {text}", flush=True)

    label = re.sub(r"[^\w.-]", "_", f"{name}_{args.start}_{args.end}")
    if passes:
        table = pd.DataFrame(passes).sort_values(["time_utc", "file_start"]).reset_index(drop=True)
        table.to_csv(folder / f"{label}_passes.csv", index=False)
        print()
        print(table[["time_utc", "satellite", "covers_site"] + ["covered_percent"] * bool(area) + ["distance_to_data_km", "track_distance_km", "direction", "file"]].head(40).to_string(index=False))
        if len(table) > 40:
            print(f"... {len(table) - 40} more in the csv file")
        print(f"\nSaved {folder / f'{label}_passes.csv'}")
    if scans:
        pd.DataFrame(scans).sort_values(["time_utc", "satellite"]).to_csv(folder / f"{label}_geostationary.csv", index=False)
        print(f"Saved {folder / f'{label}_geostationary.csv'}")
    if any(text.startswith("NOT CHECKED") for text in summary):
        print("\nWARNING: some satellites were NOT CHECKED (see above). Please run them again.")
        sys.exit(1)


if __name__ == "__main__":
    main()
