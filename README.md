# Satellite data finder

## [Open the website](https://satellite-data-finder.streamlit.app)

Nothing to install, it runs in the browser. If nobody used it for a while, it needs a moment to wake up.

Which satellite data exist over my place, and when? Give a location and a period, get a list of past passes.
Every row is a real file found in an open data catalogue. There are no predictions of future passes.

## Web page

1. **Where:** draw a point, a rectangle or a polygon on the map, type a point or a box, or take all of India.
2. **When:** at most 366 days, or 31 days with weather (geostationary) satellites.
3. **What:** rain, clouds, sea wind, images, radar images, weather satellites. Then press Search.

The result has a timeline (click a mark to see its file), a list with download links, and a summary by satellite. Both lists can be saved as csv.
The page also has a quick guide, help, issues and feedback.

- For a point, passes within 150 km are listed too (change it under "More choices"). For an area only passes with data inside it are listed.

## Satellites (47)

The page **Satellites** on the website shows the first and last day of each one.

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

## The csv files

`..._passes.csv`, one row per file, times in UTC:

| Column | Meaning |
|---|---|
| satellite | short name, for example `gpm_dpr` for the GPM DPR rain radar |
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

## Acknowledgement

Developed and maintained by [Vaibhav Tyagi](https://vt-tyagi.github.io/). Made for education and to make it easier to find satellite data for research.
The data belong to the agencies that make and share them. Thanks to NASA, JAXA, ESA, Copernicus, ISRO (MOSDAC), NOAA, JMA and EUMETSAT for their open catalogues,
to Anuj Tiwari for the India shapefile, and to Esri for the background map. This is not an official service of these agencies.
If you use the data in your work, please cite the agency that provides them.

## Disclaimer

- **No guarantee:** the website is free and comes as it is. Times, positions and coverage are calculated and can be wrong, and files can be missing. Please check the original file before you use it.
- **Not for safety decisions:** do not use it for weather warnings, navigation, emergencies or other decisions where an error could cause harm.
- **Data rules:** each agency has its own rules for using and citing its data. Please follow them.
- **Map boundaries:** the outlines on the map are only for choosing an area. They are not a legal or official statement about any border.
- **Other websites:** the download links lead to websites that we do not control.
- **Privacy:** this website asks for no name or account and does not save your searches. The place and dates are sent to the data catalogues to find the files. The hosting company may keep its own visitor records.
