"""
The satellites that satellite_data_finder.py knows. To add one, copy a line and change it.

group      name of the group for --satellites
catalogue  nasa (CMR), esa (MAAP), copernicus, mosdac, noaa (Amazon S3) or eumetsat
products   product names in the catalogue; if the same scene is in several products, the last one is used
first/last days with data in the catalogue, checked on 2026-12-30 (no last: still running)
           Himawari and GOES: days in service at this longitude, test data from before are not searched
shape      what the catalogue tells about the position:
             strips   chain of strips along the orbit (GPM project files)
             line     ground track of a nadir instrument
             metop    outline of one orbit, starts near the equator
             orbit    outline of one orbit, starts_at its southernmost or northernmost point
             scene    outline of a small area
note       shown with the results
swath_km   nearest and farthest distance of the data from the middle of the track.
           The narrow beams of radars and lidars count as "covers the site" within 1 km (positions are good to about 0.5 km)
swath_before  (day, swath) for satellites with another swath before that day (their orbit was raised)
"""

sea = "wind only over the sea"
position = "the listed file holds the positions, the image files have the same date and time in their name"

# where the files are, and how to get them (tested on 2026-12-30)
catalogues = {
    "nasa": dict(name="NASA Earthdata", account="https://urs.earthdata.nasa.gov/users/new", page="https://search.earthdata.nasa.gov/",
                 how="Press **get file**. The first time NASA asks you to sign in: the account is free. If it asks to approve an application, accept it once."),
    "esa": dict(name="ESA MAAP", account="https://portal.maap.eo.esa.int/", page="https://explorer.maap.eo.esa.int/",
                how="There is no direct link. Open the ESA explorer, sign in with a free ESA account, and search for the file name."),
    "copernicus": dict(name="Copernicus", account="https://dataspace.copernicus.eu/", page="https://browser.dataspace.copernicus.eu/",
                       how="There is no direct link. Open the Copernicus Browser, sign in with a free account, and search for the file name."),
    "mosdac": dict(name="ISRO MOSDAC", account="https://www.mosdac.gov.in/", page="https://www.mosdac.gov.in/",
                   how="There is no direct link. Sign in to MOSDAC with a free account and order the file by its name and date."),
    "noaa": dict(name="NOAA", account="", page="https://registry.opendata.aws/noaa-goes/",
                 how="Press **get file**, no account is needed. For Himawari the link opens the folder with the files of this scan."),
    "eumetsat": dict(name="EUMETSAT", account="https://eoportal.eumetsat.int/", page="https://data.eumetsat.int/",
                     how="There is no direct link. Open the EUMETSAT Data Store, sign in with a free account, and choose the same product, day and time."),
}

satellites = {
    # ---------------- rain radars and microwave imagers ----------------
    "gpm_dpr": dict(group="rain", name="GPM DPR rain radar", catalogue="nasa", products=["GPM_2ADPR"], shape="strips", scan_seconds=0.7,
                    swath_km=(0, 139), swath_before=("2023-11-08", (0, 127)), first="2014-03-08"),
    "gpm_gmi": dict(group="rain", name="GPM GMI microwave", catalogue="nasa", products=["GPM_2AGPROFGPMGMI"], shape="strips", scan_seconds=1.875, swath_km=(0, 465), first="2014-03-04"),
    "trmm_pr": dict(group="rain", name="TRMM PR rain radar", catalogue="nasa", products=["GPM_2APR"], shape="strips", scan_seconds=0.6,
                    swath_km=(0, 123), swath_before=("2001-08-24", (0, 107)), first="1997-12-07", last="2015-04-01"),
    "trmm_tmi": dict(group="rain", name="TRMM TMI microwave", catalogue="nasa", products=["GPM_1CTRMMTMI"], shape="strips", scan_seconds=1.9,
                     swath_km=(0, 439), swath_before=("2001-08-24", (0, 380)), first="1997-12-07", last="2015-04-08"),
    "amsr2": dict(group="rain", name="GCOM-W AMSR2 microwave", catalogue="nasa", products=["GPM_1CGCOMW1AMSR2"], shape="strips", scan_seconds=1.5, swath_km=(0, 725), first="2012-07-02"),
    "amsre": dict(group="rain", name="Aqua AMSR-E microwave", catalogue="nasa", products=["GPM_1CAQUAAMSRE"], shape="strips", scan_seconds=1.5, swath_km=(0, 722), first="2002-06-01", last="2011-10-04"),
    "saphir": dict(group="rain", name="Megha-Tropiques SAPHIR", catalogue="nasa", products=["GPM_1CMT1SAPHIR"], shape="strips", scan_seconds=1.638, swath_km=(0, 852), first="2011-10-13", last="2021-12-31"),
    "atms_npp": dict(group="rain", name="Suomi NPP ATMS sounder", catalogue="nasa", products=["GPM_1CNPPATMS"], shape="strips", scan_seconds=8 / 3, swath_km=(0, 1300), first="2011-11-08"),
    "atms_noaa20": dict(group="rain", name="NOAA-20 ATMS sounder", catalogue="nasa", products=["GPM_1CNOAA20ATMS"], shape="strips", scan_seconds=8 / 3, swath_km=(0, 1300), first="2017-11-29"),
    "atms_noaa21": dict(group="rain", name="NOAA-21 ATMS sounder", catalogue="nasa", products=["GPM_1CNOAA21ATMS"], shape="strips", scan_seconds=8 / 3, swath_km=(0, 1300), first="2023-02-01"),

    # ---------------- cloud radars and lidars (one line below the satellite) ----------------
    "earthcare_cpr": dict(group="cloud", name="EarthCARE CPR cloud radar", catalogue="esa", collection="EarthCAREL1Validated_MAAP", products=["CPR_NOM_1B"], shape="line", swath_km=(0, 1), first="2024-06-12"),
    "earthcare_atlid": dict(group="cloud", name="EarthCARE ATLID lidar", catalogue="esa", collection="EarthCAREL1Validated_MAAP", products=["ATL_NOM_1B"], shape="line", swath_km=(0, 1), first="2024-07-25"),
    "cloudsat": dict(group="cloud", name="CloudSat cloud radar", catalogue="nasa", products=["CLDSAT_2B_GEOPROF"], shape="line", swath_km=(0, 1), first="2006-06-02", last="2023-12-20"),
    "calipso": dict(group="cloud", name="CALIPSO lidar", catalogue="nasa", products=["CAL_LID_L1-Standard-V5-00"], shape="line", swath_km=(0, 1), first="2006-06-12", last="2023-06-30"),

    # ---------------- sea wind ----------------
    "ascat_a": dict(group="wind", name="MetOp-A ASCAT", catalogue="nasa", products=["ASCATA-L2-25km"], shape="metop", swath_km=(336, 884), note=sea, first="2007-03-28", last="2021-11-15"),
    "ascat_b": dict(group="wind", name="MetOp-B ASCAT", catalogue="nasa", products=["ASCATB-L2-25km"], shape="metop", swath_km=(336, 884), note=sea, first="2012-10-29"),
    "ascat_c": dict(group="wind", name="MetOp-C ASCAT", catalogue="nasa", products=["ASCATC-L2-25km"], shape="metop", swath_km=(336, 884), note=sea, first="2019-10-22"),
    "quikscat": dict(group="wind", name="QuikSCAT", catalogue="nasa", products=["QSCAT_LEVEL_2B_OWV_COMP_12_LCR_3.1"], shape="orbit", inclination=98.6, starts_at="south", swath_km=(0, 900), note=sea, first="1999-10-27", last="2009-11-21"),
    "oscat": dict(group="wind", name="Oceansat-2 OSCAT", catalogue="nasa", products=["OS2_OSCAT_LEVEL_2B_OWV_COMP_12_V2"], shape="orbit", inclination=98.3, starts_at="north", swath_km=(0, 920), note=sea, first="2010-01-16", last="2014-02-20"),
    "scatsat": dict(group="wind", name="ScatSat-1", catalogue="nasa", products=["SCATSAT1_ESDR_L2_WIND_STRESS_V1.1"], shape="orbit", inclination=98.1, starts_at="south", swath_km=(0, 920), note=sea, first="2018-04-01", last="2021-02-28"),

    # ---------------- imagers, 5 or 6 minute files ----------------
    "modis_terra": dict(group="imager", name="Terra MODIS", catalogue="nasa", products=["MOD03"], shape="scene", note=position, first="2000-02-23"),
    "modis_aqua": dict(group="imager", name="Aqua MODIS", catalogue="nasa", products=["MYD03"], shape="scene", note=position, first="2002-07-03"),
    "viirs_npp": dict(group="imager", name="Suomi NPP VIIRS", catalogue="nasa", products=["VNP03MOD"], shape="scene", note=position, first="2012-01-19"),
    "viirs_noaa20": dict(group="imager", name="NOAA-20 VIIRS", catalogue="nasa", products=["VJ103MOD"], shape="scene", note=position, first="2018-01-05"),
    "viirs_noaa21": dict(group="imager", name="NOAA-21 VIIRS", catalogue="nasa", products=["VJ203MOD"], shape="scene", note=position, first="2023-02-10"),
    # many small tiles per pass: only those that cover the site are listed
    "sentinel2": dict(group="imager", name="Sentinel-2 images 10 m", catalogue="copernicus", collection="SENTINEL-2", products=["MSIL1C"], shape="scene", only_covering=True, first="2015-07-04"),
    "sentinel3": dict(group="imager", name="Sentinel-3 OLCI images", catalogue="copernicus", collection="SENTINEL-3", products=["OL_1_EFR"], shape="scene", first="2016-04-06"),

    # ---------------- synthetic aperture radars ----------------
    # not included: RISAT and EOS-04 (Bhoonidhi needs a login even to search), ERS, JERS and RADARSAT-1 (NASA lists no files openly)
    "nisar": dict(group="sar", name="NISAR L-band SAR", catalogue="nasa", products=["NISAR_L2_GCOV_BETA_V1", "NISAR_L2_GCOV_PROVISIONAL_V1", "NISAR_L2_GCOV_V1"], shape="scene", first="2025-09-27"),
    "sentinel1a": dict(group="sar", name="Sentinel-1A C-band SAR", catalogue="nasa", products=["SENTINEL-1A_SP_GRD_HIGH", "SENTINEL-1A_DP_GRD_HIGH"], shape="scene", first="2014-06-15"),
    "sentinel1b": dict(group="sar", name="Sentinel-1B C-band SAR", catalogue="nasa", products=["SENTINEL-1B_SP_GRD_HIGH", "SENTINEL-1B_DP_GRD_HIGH"], shape="scene", first="2016-09-26", last="2021-12-23"),
    "sentinel1c": dict(group="sar", name="Sentinel-1C C-band SAR", catalogue="nasa", products=["SENTINEL-1C_SP_GRD_HIGH", "SENTINEL-1C_DP_GRD_HIGH"], shape="scene", first="2025-03-28"),
    "sentinel1d": dict(group="sar", name="Sentinel-1D C-band SAR", catalogue="nasa", products=["SENTINEL-1D_SP_GRD_HIGH", "SENTINEL-1D_DP_GRD_HIGH"], shape="scene", first="2026-04-15"),
    "alos1": dict(group="sar", name="ALOS PALSAR L-band SAR", catalogue="nasa", products=["ALOS_PSR_L1.5"], shape="scene", first="2006-05-16", last="2011-04-21"),
    "alos2": dict(group="sar", name="ALOS-2 PALSAR-2 L-band SAR", catalogue="nasa", products=["ALOS2_L1_PSR2"], shape="scene", first="2014-08-04"),

    # ---------------- geostationary: always see the same area, no passes ----------------
    "insat3d": dict(group="geostationary", name="INSAT-3D imager", catalogue="mosdac", products=["3DIMG_L1B_STD"], longitude=82.0, first="2013-10-01", last="2024-06-18"),
    "insat3dr": dict(group="geostationary", name="INSAT-3DR imager", catalogue="mosdac", products=["3RIMG_L1B_STD"], longitude=74.0, first="2016-10-11"),
    "insat3ds": dict(group="geostationary", name="INSAT-3DS imager", catalogue="mosdac", products=["3SIMG_L1B_STD"], longitude=82.0, first="2024-05-16"),
    "kalpana1": dict(group="geostationary", name="Kalpana-1 VHRR", catalogue="mosdac", products=["K1-VHR-L1"], longitude=74.0, first="2008-06-01", last="2017-09-19"),
    "insat3a": dict(group="geostationary", name="INSAT-3A VHRR", catalogue="mosdac", products=["3A-VHR-L1"], longitude=93.5, first="2009-06-05", last="2016-06-21"),
    "meteosat_india": dict(group="geostationary", name="Meteosat Indian Ocean", catalogue="eumetsat", products=["EO:EUM:DAT:MSG:HRSEVIRI-IODC"], longitude=45.5, first="2017-02-01"),
    "meteosat_0": dict(group="geostationary", name="Meteosat 0 degree", catalogue="eumetsat", products=["EO:EUM:DAT:MSG:HRSEVIRI"], longitude=0.0, first="2004-01-19"),
    "himawari8": dict(group="geostationary", name="Himawari-8", catalogue="noaa", products=["noaa-himawari8"], folder="AHI-L1b-FLDK/%Y/%m/%d/", longitude=140.7, first="2015-07-07", last="2022-12-13"),
    "himawari9": dict(group="geostationary", name="Himawari-9", catalogue="noaa", products=["noaa-himawari9"], folder="AHI-L1b-FLDK/%Y/%m/%d/", longitude=140.7, first="2022-12-13"),
    "goes16": dict(group="geostationary", name="GOES-16 (East)", catalogue="noaa", products=["noaa-goes16"], folder="ABI-L2-MCMIPF/%Y/%j/", longitude=-75.2, first="2017-12-18", last="2025-04-07"),
    "goes19": dict(group="geostationary", name="GOES-19 (East)", catalogue="noaa", products=["noaa-goes19"], folder="ABI-L2-MCMIPF/%Y/%j/", longitude=-75.2, first="2025-04-07"),
    "goes17": dict(group="geostationary", name="GOES-17 (West)", catalogue="noaa", products=["noaa-goes17"], folder="ABI-L2-MCMIPF/%Y/%j/", longitude=-137.2, first="2019-02-12", last="2023-01-04"),
    "goes18": dict(group="geostationary", name="GOES-18 (West)", catalogue="noaa", products=["noaa-goes18"], folder="ABI-L2-MCMIPF/%Y/%j/", longitude=-137.2, first="2023-01-04"),
}
