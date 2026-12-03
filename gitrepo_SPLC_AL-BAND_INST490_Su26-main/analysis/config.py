"""Central configuration for the AL-BAND Summer 2026 ETL pipeline.

Every constant that a future team would need to change for a new election cycle, data vintage, or study area lives HERE and nowhere else.
"""

from pathlib import Path

# ---------------------------------------------------------------------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------------------------------------------------------------------
# config.py is placed at <repo_root>/analysis/config.py, so parent.parent = repo root. 
# 
# NOTE: DATA LAYOUT (important): raw and processed data are NOT stored in this repo. They are gitignored and live in the team's Google Drive
# folder, which sits as a SIBLING of the repo. Committing a snapshot was considered and rejected: the raw Ookla national tile archive alone is
# roughly 450 MB, well above GitHub's 100 MB per-file ceiling, and the processed layers are already publicly downloadable from the published
# ArcGIS Online items, where the required source attributions travel with them. Retrieval paths for every raw source are in docs/decisions.md section 6.
# 
# Changing path variables in this section allows SPLC & future users to change the I/O directories as necessary to suit their needs.
# The "default" directory structure for our codebase is shown below:
#
#   INST490/                                    <- parent workspace (name of paren't directory doesn't matter as it never gets touched directly)
#   |-- gitrepo_SPLC_AL-BAND_INST490_Su26/      <- this Git repo (code & other technical files)
#   `-- INST490_WB13_AL-BAND_Group-Folder_.../  <- Google Drive folder with final reports, raw data, & non-technical files
#       `-- data/
#           |-- raw/
#           `-- processed/
#
# find_data_root() is meant to resolve this in priority order:
#   1. ALBAND_DATA_ROOT environment variable
#   2. .alband_data_root file at the repo root (written by the prompt below)
#   3. interactive prompt, whose answer is saved to that file
#
# The path may be absolute or relative to the repo root, and may point either at the data/ directory itself or at its parent.

import os 

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT_FILE = PROJECT_ROOT / ".alband_data_root" # this file is gitignored, gets written by find_data_root() below via user input.

_EXAMPLE = (
    r"  ..\INST490_WB13_AL-BAND_Group-Folder_Summer-2026\data" "\n"
    r"  C:\Users\<you>\Google Drive\INST490_WB13_AL-BAND_Group-Folder_Summer-2026\data"
)


def _resolve(raw: str) -> Path | None:
    """Normalise a user-supplied path & confirm it holds the 'raw/' directory."""
    text = raw.strip().strip('"').strip("'")
    if not text:
        return None
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    if (path / "raw").is_dir():
        return path
    if path.name != "data" and (path / "data" / "raw").is_dir():
        return path / "data"
    return None


def find_data_root() -> Path:
    env = os.environ.get("ALBAND_DATA_ROOT")
    if env:
        resolved = _resolve(env)
        if resolved:
            return resolved
        raise FileNotFoundError(
            f"ALBAND_DATA_ROOT is set to {env!r}, but no raw/ directory was found there."
        )

    if DATA_ROOT_FILE.exists():
        resolved = _resolve(DATA_ROOT_FILE.read_text(encoding="utf-8"))
        if resolved:
            return resolved
        print(f"[config] {DATA_ROOT_FILE.name} is stale; re-prompting.")

    print("\n" + "-" * 69)
    print("AL-BAND: data directory not configured")
    print("-" * 69)
    print("Raw and processed data are not stored in this repo. They live in the team Google Drive folder, under data/raw/ & data/processed/.")
    print(f"\nEnter the path to that data/ directory. Can be absolute or relative to the repo root ({PROJECT_ROOT}). Examples:\n")
    print(_EXAMPLE)
    print("\nThis is saved to .alband_data_root so you are asked only once.")
    print("-" * 69)

    for attempt in range(5):
        try:
            entered = input("\ndata/ path: ")
        except EOFError:
            raise FileNotFoundError(
                "No data path configured and no interactive terminal available. Set the ALBAND_DATA_ROOT environment variable."
            )
        resolved = _resolve(entered)
        if resolved:
            DATA_ROOT_FILE.write_text(str(resolved), encoding="utf-8")
            print(f"\nSaved to {DATA_ROOT_FILE.name}: {resolved}\n")
            return resolved
        print(f"  No raw/ directory found there. "
              f"{4 - attempt} attempt(s) remaining.")
    raise FileNotFoundError("Could not resolve the data directory.")


DATA_ROOT = find_data_root()
DATA_RAW = DATA_ROOT / "raw"
DATA_PROCESSED = DATA_ROOT / "processed"
DATA_ARCHIVE = DATA_PROCESSED / "archive"

# Reports & schema snapshots are code artifacts & they DO live in the Git repo; .gitignore excludes /data/ & /exports/ but not these.
REPORTS_DIR = PROJECT_ROOT / "analysis" / "reports"
SCHEMAS_DIR = PROJECT_ROOT / "analysis" / "schemas"

# This block of files are the individual data sources for different layers; to run analyses on different time series, provided schemas are the same
# all a future user needs to do is change the paths listed below (for example, for 2024 vs. 2020 or 2025 data).
COUNTY_SHAPEFILE = DATA_RAW / "counties" / "cb_2024_us_county_500k.shp"
FCC_FIXED_CSV = DATA_RAW / "broadband" / "fcc_fixed_broadband_summary_2024.csv"
FCC_MOBILE_CSV = DATA_RAW / "broadband" / "fcc_mobile_broadband_summary_2024.csv"
OOKLA_SHAPEFILE = DATA_RAW / "ookla" / "q4_2024" / "gps_fixed_tiles.shp"
PRECINCT_XLSX = DATA_RAW / "precincts" / "Alabama_Statewide_2020_2024_Precincts.xlsx"
PRECINCT_SHEET = "AL_Precincts_Long"

# Output filenames are PERMANENT. AGOL's "Update Data -> Overwrite entire layer" matches on filename; renaming these would break the overwrite path 
# and force "Save as", which orphans the layer. Dating lives in the "data_vintage"/"generated_utc fields" & in DATA_ARCHIVE copies.
OUT_COUNTIES = DATA_PROCESSED / "alband_counties_al67.geojson"
OUT_FIXED = DATA_PROCESSED / "alband_fixed_broadband_nal43.geojson"
OUT_MOBILE = DATA_PROCESSED / "alband_mobile_broadband_nal43.geojson"
OUT_OOKLA = DATA_PROCESSED / "alband_ookla_nal43.geojson"
OUT_PRECINCTS = DATA_PROCESSED / "alband_precincts_nal43.geojson"
OUT_CAMERAS = DATA_PROCESSED / "alband_cameras_al67.geojson"

# -------------------------------------------------------------------------------------------------------------------------------------------------
# Study area
# -------------------------------------------------------------------------------------------------------------------------------------------------
# Alabama's 67 counties are partitioned across three iConsultancy terms (Fall 2025 Gulf Coast, Spring 2026 Black Belt, Summer 2026 everything else).
# AL-BAND (Summer 2026) holds the 43 that remain after the Spring 2026 & Fall 2025 teams' areas are removed.

STATE_FIPS = "01"

BLACK_BELT_COUNTIES = [  # BB-BAND, Spring 2026
    "Barbour", "Bullock", "Butler", "Choctaw", "Crenshaw", "Dallas", "Greene", "Hale", "Lowndes", "Macon", "Marengo", "Montgomery",
    "Perry", "Pike", "Russell", "Sumter", "Wilcox",
]

GULF_COAST_COUNTIES = [  # GC-BAND, Fall 2025
    "Baldwin", "Clarke", "Conecuh", "Escambia", "Mobile", "Monroe", "Washington",
]

EXCLUDED_COUNTIES = set(BLACK_BELT_COUNTIES + GULF_COAST_COUNTIES)

EXPECTED_STATE_COUNTY_COUNT = 67
EXPECTED_NAL43_COUNT = 43

# SPLC-designated priority counties, all within the NAL43. 
# Tier 1 is the highest emphasis; tier 3 is the remaining high-priority set. 
# Tiers drive graduated styling in AGOL (outline weight / colour depth; the neon yellow county outlines shown in our AGOL deliverable).
PRIORITY_COUNTY_TIERS: dict[str, int] = {
    "01015": 1,  # Calhoun
    "01121": 1,  # Talladega
    "01125": 2,  # Tuscaloosa
    "01055": 3,  # Etowah
    "01017": 3,  # Chambers
    "01089": 3,  # Madison
    "01073": 3,  # Jefferson
    "01117": 3,  # Shelby
}

PRIORITY_COUNTY_FIPS: set[str] = set(PRIORITY_COUNTY_TIERS)
EXPECTED_PRIORITY_COUNT = 8

# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Vintages  (stamped onto every feature as `data_vintage`)
# ---------------------------------------------------------------------------------------------------------------------------------------------------

CENSUS_CB_VINTAGE = "2024"      # cb_2024_us_county_500k, published 2025-03-12
OOKLA_VINTAGE = "2024Q4"        # data/raw/ookla/q4_2024/
PRECINCT_VINTAGE = "2020-2024"  # workbook contains both election years

# NOTE: FCC BDC publishes as of June 30 & December 31. Neither CSV carries a vintage column; 
# when replicating in the future recover the "as of" date from the FCC download page and replace this placeholder.
FCC_VINTAGE = "2024-12-31"

# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Analytical constants
# ---------------------------------------------------------------------------------------------------------------------------------------------------

AL_STANDARD_DOWN_MBPS = 100  # Alabama statutory standard: 100/20
AL_STANDARD_UP_MBPS = 20     # ^^^^
FEDERAL_FLOOR_DOWN_MBPS = 25 # legacy federal floor: 25/3
FEDERAL_FLOOR_UP_MBPS = 3

# FCC BDC technology tiers. These categories are HIERARCHICAL and OVERLAPPING; N E V E R sum them. 
# "Any Technology" includes GSO/NGSO satellite, which is advertised as available almost everywhere and floors every county near 100%. 
# Use `terr` for analysis.
FCC_TECH_TIERS = {
    "any": "Any Technology",                        # incl. satellite (inflated)
    "terr": "Any Terrestrial",                      # analysis baseline
    "rel": "All Wired and Licensed Fixed Wireless", # BEAD "reliable broadband"
    "sat": "All Satellite",                         # for inflation diagnostics
}

FCC_SPEED_COLUMNS = {
    "speed_02_02": "0_2_0_2",
    "speed_10_1": "10_1",
    "speed_25_3": "25_3",
    "speed_100_20": "100_20",
    "speed_250_25": "250_25",
    "speed_1000_100": "1000_100",
}

# FCC stores percentages as proportions (0.999999895). Multiply by 100.
FCC_VALUES_ARE_PROPORTIONS = True

OUTPUT_CRS = "EPSG:4326"  # WGS84, required by ArcGIS Online
AGOL_BROWSER_UPLOAD_LIMIT_MB = 10


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Ookla measured performance
# ----------------------------------------------------------------------------------------------------------------------------------------------------

# Q4 2024. Chosen to align with FCC_VINTAGE (2024-12-31): the Ookla quarter runs 2024-10-01 to 2024-12-31, so the two datasets that get subtracted from
# each other in the flagship gap field describe the same moment. Q1/Q2 2026 are available and more current, but using them would fold three to six
# months of network construction into a number we report as an advertised-versus-delivered discrepancy.
OOKLA_VINTAGE = "2024-10-01"
OOKLA_QUARTER_LABEL = "2024Q4"

# Kept sealed. A shapefile is four interdependent files and Drive sync has already dropped .shp and .shx from this dataset once; 
# a zip is one object and cannot partially arrive.
OOKLA_RAW = (
    DATA_ROOT / "raw" / "ookla" / "q4_2024" / "2024-10-01_performance_fixed_tiles.zip"
)

OUT_OOKLA_TILES = (
    DATA_ROOT / "processed" / "alband_ookla_tiles_nal43.geojson"
)
OUT_OOKLA_COUNTY = (
    DATA_ROOT / "processed" / "alband_ookla_county_nal43.geojson"
)

# Required attribution under CC BY-NC-SA 4.0. Belongs in the AGOL item description for both layers and in the deliverable's source table.
OOKLA_CITATION = (
    "Speedtest® by Ookla® Global Fixed and Mobile Network Performance Maps. "
    "Based on analysis by Ookla of Speedtest Intelligence® data for Q4 2024. "
    "Provided by Ookla and (re)accessed as recently as 18 August 2026. Ookla trademarks used under license and reprinted with permission."
)


# -----------------------------------------------------------------------------------------------------------------------------------------------------
# Census ACS adoption
# -----------------------------------------------------------------------------------------------------------------------------------------------------

# ACS 5-year 2024 covers 2020-2024 and is effectively centred near 2022. 
# It does NOT become point-aligned with a December 2024 FCC snapshot and no choice of vintage makes it so; 
# what the shared endpoint buys is a defensible common boundary across sources. 
# AL-BAND states this as a limitation rather than claiming alignment.
ACS_VINTAGE = "2024-12-31"
ACS_PRODUCT = "ACS 5-Year Estimates, 2020-2024"

# Directories, not filenames: data.census.gov stamps each export with a download timestamp, so re-pulling a table must not require a config edit.
# Exactly one .zip per directory - the script raises if a superseded download is left behind, so the vintage in use is never ambiguous.
ACS_B28002_DIR = DATA_ROOT / "raw" / "ACS" / "B28002"
ACS_S2801_DIR = DATA_ROOT / "raw" / "ACS" / "S2801"

OUT_CENSUS = DATA_ROOT / "processed" / "alband_census_nal43.geojson"

# Public domain, but attribution is expected practice and belongs in the AGOL item description and the deliverable source table.
ACS_CITATION = (
    "U.S. Census Bureau, American Community Survey 5-Year Estimates, 2020-2024. "
    "Tables B28002 (Presence and Types of Internet Subscriptions in Household) and S2801 (Types of Computers and Internet Subscriptions). "
    "Last accessed 18 August 2026. Margins of error are published at the 90 percent confidence level."
)


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Surveillance cameras (DeFlock / OpenStreetMap)
# ----------------------------------------------------------------------------------------------------------------------------------------------------

# OpenStreetMap is continuously edited, so this dataset has no "as of" date in the sense the other four sources do; the vintage is the retrieval date. 
# TODO: Update it whenever the export is re-pulled. 
# The most recent OSM edit present in the export is logged at run time, which is the better number to quote for how current the coverage actually is.
SURVEILLANCE_VINTAGE = "2026-08-19"
SURVEILLANCE_SOURCE = "https://maps.deflock.org"

# The national DeFlock export, unmodified. Scope is applied in the script by point-in-polygon test against the county layer, not by pre-trimming the
# input - so the raw file stays exactly as retrieved and re-scoping the project never requires a re-download (unless you want more recent OSM data).
# This also means that the surveillance layer as it curretly exists can be quickly rescoped to different geography given county geometry
# (for instance, for the teams working on FL in Fall 2026).
SURVEILLANCE_RAW = (
    DATA_ROOT / "raw" / "surveillance" / "cameras.geojson"
)

OUT_SURVEILLANCE = (
    DATA_ROOT / "processed" / "alband_surveillance_nal43.geojson"
)
OUT_SURVEILLANCE_COUNTY = (
    DATA_ROOT / "processed" / "alband_surveillance_county_nal43.geojson"
)

# DeFlock is essentially just a UI layer that republishes OpenStreetMap data, which is ODbL 1.0. 
# Attribution and share-alike both apply, and the attribution is owed to OSM contributors, not to DeFlock. 
# Belongs in the AGOL item description for both layers.
SURVEILLANCE_CITATION = (
    "Automated licence plate reader and surveillance camera locations derived from OpenStreetMap via DeFlock (https://maps.deflock.org), retrieved 18 August 2026. "
    "Map data (c) OpenStreetMap contributors, available under the Open Database Licence (ODbL) 1.0. "
    "Locations are crowdsourced and represent a floor on deployment, not an enumeration."
)