# Satellite data finder

## [Open the website](https://satellite-data-finder.streamlit.app)

Nothing to install, it runs in the browser. If nobody used it for a while, it needs a moment to wake up.

Which satellite data exist over my place, and when? Give a location and a period, get a list of past passes.
Every row is a real file found in an open data catalogue. There are no predictions of future passes.

## Web page

On your own computer: run `pip install -r requirements.txt` once (Python 3.12 or newer). Then run `streamlit run web_page.py`, or on Windows double-click `start_web_page.bat`.
The page opens at http://localhost:8501.

1. **Where:** draw a point, a rectangle or a polygon on the map, type a point or a box, or take all of India.
2. **When:** at most 366 days, or 31 days with weather (geostationary) satellites.
3. **What:** rain, clouds, sea wind, images, radar images, weather satellites. Then press Search.

The result has a timeline (click a mark to see its file), a list with download links, and a summary by satellite. Both lists can be saved as csv.
The page also has a quick guide, help, issues and feedback.

- For a point, passes within 150 km are listed too (change it under "More choices"). For an area only passes with data inside it are listed.
- The India outline follows Survey of India records. It comes from [this shapefile](https://github.com/AnujTiwari/India-State-and-Country-Shapefile-Updated-Jan-2020) by Anuj Tiwari,
  simplified by `make_india_outline.py` to about 1 km. Islands smaller than 5 km² are left out.
  The map in the background shows no borders, because many maps draw the border of India differently.

## Host it from GitHub

GitHub keeps the code, but GitHub Pages cannot run Python. Streamlit Community Cloud runs the page for free from the GitHub repository, and updates it after every push.

1. Create a public repository on GitHub and push this folder to it.
2. In `web_page.py` set `github_repository = "your-name/your-repository"`. The Issues and Feedback pages then link to it.
3. On GitHub: Settings, General, Features: tick **Discussions**.
4. On https://share.streamlit.io sign in with GitHub, press **Create app**, choose the repository, the **main file `web_page.py`** and Python 3.12.

The page also runs on https://render.com (New, Blueprint, settings in `render.yaml`), but the free plan there is about ten times slower.

`.github/workflows/check.yml` asks every catalogue once a week, and after each push. GitHub sends an email if one stops working.
If nothing changes in the repository for 60 days, GitHub stops the weekly check: switch it on again under Actions.

## Command line

```
python satellite_data_finder.py --lat 28.6 --lon 77.2 --start 2024-10-01 --end 2024-10-31
python satellite_data_finder.py --lat 28.6 --lon 77.2 --start 2024-10-01 --end 2024-10-07 --radius 150
python satellite_data_finder.py --lat 48.9 --lon 2.3 --start 2026-07-01 --end 2026-07-20 --satellites earthcare_cpr gpm_dpr
python satellite_data_finder.py --lat 28.6 --lon 77.2 --start 2026-07-01 --end 2026-07-31 --satellites sar rain
python satellite_data_finder.py --box 70 5 80 15 --start 2024-10-01 --end 2024-10-07      (west south east north)
python satellite_data_finder.py --list
```

- For places you use often, make a file `sites.csv` with the columns site, lat, lon, place, and use `--site NAME`.
- `--radius` (km): a pass is listed if its data come this close to the place. Default 150 for a point, 0 for a box (only data inside it).
- Searching needs no login. Downloading needs a free account (NASA Earthdata, ESA MAAP, Copernicus, EUMETSAT or MOSDAC). NOAA files need none.
- Needs the Python packages in `requirements.txt`.

## Satellites (47)

Use a name or a whole group with `--satellites`. `--list` shows all names with their first and last day.

| Group | Satellites | Catalogue |
|---|---|---|
| rain | GPM DPR and GMI, TRMM PR and TMI, AMSR2, AMSR-E, SAPHIR, ATMS (Suomi NPP, NOAA-20, NOAA-21) | NASA |
| cloud | EarthCARE CPR and ATLID, CloudSat, CALIPSO | ESA, NASA |
| wind | ASCAT (MetOp-A, B, C), QuikSCAT, OSCAT (Oceansat-2), ScatSat-1 | NASA |
| imager | MODIS (Terra, Aqua), VIIRS (3 satellites), Sentinel-2, Sentinel-3 OLCI | NASA, Copernicus |
| sar | NISAR, Sentinel-1A, B, C, D, ALOS, ALOS-2 | NASA (ASF) |
| geostationary | INSAT-3D, 3DR, 3DS, 3A, Kalpana-1, Meteosat (0 degree, Indian Ocean), Himawari-8 and 9, GOES-16 to 19 | MOSDAC, EUMETSAT, NOAA |

Not included, and why:

- **RISAT-1, RISAT-1A (EOS-04):** the ISRO Bhoonidhi catalogue needs a login even to search.
- **Oceansat-3:** MOSDAC lists the files with times, but not where the satellite was.
- **ERS, JERS, RADARSAT-1:** NASA's open catalogue returns no files for them.
- **ScatSat-1 before April 2018:** only on MOSDAC, again without position.

## Result (folder `results`)

`..._passes.csv`, one row per file, times in UTC:

| Column | Meaning |
|---|---|
| satellite | short name, see `--list` |
| time_utc | time when the middle of the swath is closest to the site; for imagers and SAR the middle of the file |
| covers_site | yes if the site is inside the swath; for an area: yes (all of it), partly or no |
| covered_percent | only for an area: how much of it the file covers (empty for cloud radars and lidars, they see only a line) |
| distance_to_data_km | from the site to the nearest edge of the swath, 0 if covered |
| track_distance_km | from the site (or the middle of the area) to the middle of the swath (empty for imagers and SAR) |
| direction | ascending (going north) or descending (going south), empty for imagers and SAR |
| file_start, file_end | first and last time in the file |
| file, link | file name and download address (empty where the catalogue allows no direct links: ESA, Copernicus, EUMETSAT, MOSDAC) |
| source | the catalogue with the file |
| note | for example "at the end of the data in this file, see also the neighbouring file" |

`..._geostationary.csv` lists the scans of the geostationary satellites. These satellites always see the same area, so there are no passes.

If a catalogue does not answer, the satellite is reported as **NOT CHECKED**, never as "no data".

## Areas

- An area may reach 2500 km from its centre (all of India fits). Sentinel-2 is searched only up to 500 km, because of its many small tiles.
- `time_utc` is when the middle of the swath is closest to the middle of the area. A large area takes several minutes to cross.
- The covered percent was compared with the point search at 1200 random places inside areas (VIIRS, OLCI, MODIS, TRMM): it agrees within 2 %.
- One pass can be spread over several files (MODIS, VIIRS, SAR). Each file has its own row and its own percent.

## How good are times and distances?

| Satellite | Compared with | Time | Distance |
|---|---|---|---|
| GPM DPR | positions in 3 real files | 1 s | 0.4 km |
| EarthCARE CPR | positions in 3 real files | 1 s | 0.4 km |
| ASCAT B, C | MetOp orbit (SGP4), 4 sites, 4 days | 5 s | 7 km, up to 14 s and 43 km at the seam of two files |
| ATMS NOAA-20, 21 | orbit (SGP4), 3 sites, 3 days | 3 s | 4 km |
| AMSR2 | orbit (SGP4), 3 sites, 3 days | 90 s | 47 km |
| CloudSat, CALIPSO | each other (they flew 11-17 s apart) | steady to 1 s | 0.6 km |
| QuikSCAT, OSCAT, ScatSat-1 | constant local time of the equator crossing | not measured | about 25 km |
| MODIS Aqua, VIIRS NOAA-20, 21 | orbit (SGP4), 3 sites, 3 days | right file | 60 of 61 passes found, the other one at the swath edge |
| SAR, MODIS Terra, VIIRS NPP | NASA point search, 9 cases | same files | same files |

AMSR2, AMSR-E, TMI and GMI scan in a cone and look away from the point below the satellite: take their times as good to about 2 minutes.
GMI, TRMM, AMSR-E, SAPHIR, ATMS on Suomi NPP and ATLID use the same methods but were not compared separately (Suomi NPP crosses the equator at a steady local time, within 10 s). ASCAT-A was checked only for a usable orbit in every file.
Where a site lies at the seam between two ASCAT files, each file gets its own row and its own closest point.

## Good to know

- 0 files near today can mean "not in the catalogue yet". On 2026-12-30 the newest Suomi NPP files were from 2 November, Terra MODIS from 1 December,
  Sentinel-1A from 29 June 2026 and ALOS-2 from May 2025.
- A few files have a poor outline or missing data near the place. They are listed with covers_site "unknown", some of them without time.
- Sentinel-2 lists only the tiles that cover the site.
- The GPM radar footprint in the NASA catalogue is only about 150 km wide, the real swath is about 250-280 km.
  A simple point search on the NASA website therefore misses passes. This tool searches wider and calculates the distance.
- If a file exists in several versions, the newest is listed (GPM: version 08).
- ASCAT gives wind only over the sea, and has a gap of about 670 km in the middle of its swath.
- "Covers the site" does not promise good values: rain, land or quality flags can still leave gaps inside the file.
- During a GPM manoeuvre (rare) the position can be wrong by some tens of km near that part of the orbit.
- `profileTime` in the EarthCARE CPR files counts leap seconds: seconds since 2000-01-01 minus 5 gives UTC.
