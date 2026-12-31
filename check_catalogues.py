"""
Asks every catalogue for one day with known files and tests that the page opens without an error.
GitHub runs this every week (.github/workflows/check.yml).

  python check_catalogues.py
"""
import sys

import pandas as pd
import requests
from streamlit.testing.v1 import AppTest

import satellite_data_finder as finder

# ---------------- settings ----------------
start, end = pd.Timestamp("2026-07-01"), pd.Timestamp("2026-07-04")
lon, lat, radius = 77, 12, 300
other_place = {"goes19": (-60, 10)}          # it does not see India
# one or more satellites of every catalogue
to_check = ["gpm_dpr", "ascat_b", "modis_terra", "earthcare_cpr", "sentinel2", "insat3dr", "meteosat_india", "himawari9", "goes19"]
may_fail = ["insat3dr"]            # MOSDAC does not always answer computers outside India

problems = []
for key in to_check:
    text, passes, scans = finder.check_satellite(key, *other_place.get(key, (lon, lat)), start, end, radius)
    rows = passes + scans
    result = "ok"
    if not rows:
        result = f"no files: {text}"
    elif rows[0]["link"]:
        # 401 and 403: the file is there, but needs an account
        answer = requests.get(rows[0]["link"].split("#")[0], headers={"Range": "bytes=0-100"}, timeout=60, stream=True)
        if answer.status_code not in (200, 206, 401, 403):
            result = f"link answers {answer.status_code}: {rows[0]['link']}"
    print(f"{key:16s} {len(rows):4d} files  {result}")
    if result != "ok" and key not in may_fail:
        problems.append(key)

page = AppTest.from_file("web_page.py", default_timeout=60).run()
if page.exception:
    print("web page:", page.exception[0].value)
    problems.append("web page")

if problems:
    sys.exit(f"Please look at: {', '.join(problems)}")
print("Everything works")
