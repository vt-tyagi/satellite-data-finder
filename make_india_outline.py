"""
Makes india_outline.json, the outline of India for the web page, from the country shapefile in the folder india_boundary.

Source: https://github.com/AnujTiwari/India-State-and-Country-Shapefile-Updated-Jan-2020
        (boundary "as per survey of India records", with all of Jammu and Kashmir and Ladakh)
Needs to run only once, or again if the shapefile changes:  python make_india_outline.py     (needs pyshp)
"""
import json
from pathlib import Path

import numpy as np
import shapefile
import shapely

here = Path(__file__).resolve().parent
shape_file = here / "india_boundary" / "India_Country_Boundary.shp"
output_file = here / "india_outline.json"
detail_deg = 0.01                # about 1 km
smallest_island_km2 = 5
earth_radius_m = 6378137.0       # of the map projection of the shapefile (Web Mercator)


def to_lonlat(xy):
    return np.column_stack([np.degrees(xy[:, 0] / earth_radius_m), np.degrees(2 * np.arctan(np.exp(xy[:, 1] / earth_radius_m)) - np.pi / 2)])


shapes = [shapely.make_valid(shapely.geometry.shape(s.__geo_interface__)) for s in shapefile.Reader(shape_file).iterShapes()]
india = shapely.transform(shapely.union_all(shapes), to_lonlat)

rings = []
for part in shapely.get_parts(india):
    km2 = part.area * 111.2 ** 2 * np.cos(np.radians(part.centroid.y))
    if km2 >= smallest_island_km2:
        rings.append(np.round(shapely.get_coordinates(part.exterior.simplify(detail_deg)), 4).tolist())
rings.sort(key=len, reverse=True)             # the mainland first
output_file.write_text(json.dumps(rings))
print(f"{output_file.name}: {len(rings)} outlines (mainland and islands), {sum(len(r) for r in rings)} points, {output_file.stat().st_size / 1024:.0f} kB")
