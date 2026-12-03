# AL-BAND — Broadband & Digital Access as Civic Participation Infrastructure

**Northern Alabama, 43 counties (NAL43)**

Client: Southern Poverty Law Center (SPLC)
Course: INST490 iConsultancy, Section WB13, Summer 2026, Prof. Jesse Klein

This repository holds the ETL pipeline that turns raw public data into
ArcGIS-ready layers describing broadband availability, measured performance,
household adoption, and civic participation across the 43 counties of Northern
Alabama.

**Start with [`docs/decisions.md`](docs/decisions.md).** It records every
methodological decision, what it constrains, and — importantly — the corrections
made along the way. Several findings in this project exist *because* a default
setting produced a wrong answer, and that reasoning is the most transferable part
of the work.

## Team

| Role | Person |
|------|--------|
| Project Manager / ETL pipeline co-lead | Matt Gormley |
| Documentation lead / ETL pipeline co-lead | Michael Miceli |
| Research & deliverables | Harlene Kaur |
| Research & deliverables | Ethan Nalima |

SPLC contacts: Fred McBride, Jack Slate, Zach Mahafza (GIS).

---

## What this analysis is for

Two audiences, two different uses.

**Organisers deciding where to work.** The field to read is `access_profile` on
the fixed broadband layer. It sorts every county into one of five
policy-response classes, and the class determines what the conversation at the
door is about — infrastructure that does not exist, or service that exists and is
not affordable. Those are different scripts. Pair it with
`unserved_units_100_20`, which counts households rather than terrain: Jefferson
County sits at 94.65% availability and still contains more unserved residential
units than any county in the study area.

**Policy staff building a legislative case.** The fields to read are the two
inflation diagnostics, `sat_inflation_100_20` and `acs_cell_inflation`. Together
they show that two independent federal data products both overstate broadband
access toward 100%, for two different technical reasons, and quantify the
correction county by county. `acs_income_gradient` is the supporting evidence: a
median 24-point spread in subscription between income brackets *within the same
county*, with availability held constant by construction.

The headline comparison for either audience: the affordability gap (median 26.40
points) is **larger** than the infrastructure gap (median 19.92). In Northern
Alabama the adoption problem exceeds the availability problem, which argues for
subsidy and adoption programmes alongside buildout money.

---

## Deliverables

| Deliverable | Location |
|---|---|
| **Public web app** | **https://uofmd.maps.arcgis.com/apps/instant/sidebar/index.html?appid=b0d44417ee5045a0be1f268cf6f44326** |
| Interactive web map | [`f2cb84eb6d92460fb2e6cf1948b8f33f`](https://uofmd.maps.arcgis.com/home/item.html?id=f2cb84eb6d92460fb2e6cf1948b8f33f) |
| Hosted feature layers | AGOL group `ALBAND_INST490_Su26` |
| Final report | Team Google Drive folder |
| ETL pipeline & methodology | This repository |

**AGOL item IDs** — needed for overwrite, re-linking, or ownership transfer:

| Item | ID |
|---|---|
| Web app (Instant Apps, Sidebar) | `b0d44417ee5045a0be1f268cf6f44326` |
| Web map | `f2cb84eb6d92460fb2e6cf1948b8f33f` |

> **Before sharing any link:** public sharing in ArcGIS Online is per-item. The
> app, the web map, and **every layer beneath them** must each be shared publicly
> and independently. The only reliable test is opening the app URL in a private
> browser window with no active session.

---

## What this repository contains

Code, documentation, and validation evidence. The working data path is the team
Google Drive folder; this repository is the record of **how** that data was
produced.

```
analysis/
  config.py          all tunable constants: paths, county lists, vintages, thresholds
  common.py          shared helpers: coercion, validation, metadata, safe writes
  scripts/           one script per layer
  notebooks/         exploratory work
  reports/           validation reports (committed — these are code artifacts)
  schemas/           schema snapshots
data/                gitignored; real data lives in Google Drive folder
docs/
  decisions.md       methodology and data-sourcing decisions — READ THIS FIRST
exports/
  arcgis-layers/     gitignored
environment.yml      supported environment definition (conda-forge)
requirements.txt     pip fallback; see Setup
```

### Where the data lives

This repository holds **no data**. Raw sources and processed layers live in the
team Google Drive folder, `INST490_WB13_AL-BAND_Group-Folder_Summer-2026`. Drive
is the system of record for data; this repository is the system of record for how
that data was produced.

Committing a zipped snapshot was scoped and rejected. The raw Ookla national tile
archive alone is roughly 450 MB, well above GitHub's 100 MB per-file ceiling, and
duplicating the processed layers here would create a second copy that can drift
silently from the published one. The processed layers are already publicly
downloadable from the ArcGIS Online items linked above, where each carries its
required source attribution in the item description — something a bare archive in
a repository would not.

Redistribution terms differ by source. Ookla data is CC BY-NC-SA 4.0 (attribution
and share-alike apply, non-commercial use only); OpenStreetMap-derived
surveillance data is ODbL 1.0 with attribution owed to OSM contributors; ACS and
Census boundary files are public domain. Full attribution strings live in
`analysis/config.py` and are reproduced in `docs/decisions.md` §6, which also
carries the retrieval paths, filters, and query parameters needed to reconstruct
`data/raw/` from source.

---

## Setup

### 1. Clone the repository

Place it alongside the synced Drive folder in a shared parent directory:

```
INST490/                                           <- parent workspace
├── gitrepo_SPLC_AL-BAND_INST490_Su26/             <- this repo
└── INST490_WB13_AL-BAND_Group-Folder_Summer-2026/ <- Drive folder
    └── data/
        ├── raw/
        └── processed/
```

Note the nesting: `data/` is inside the Drive folder, not a direct sibling of the
repository.

### 2. Build the environment

```bash
conda env create -f environment.yml
conda activate alband
```

**Use conda, not pip, inside this environment.** `shapely` and `pyproj` ship
compiled GEOS and PROJ binaries; mixing installers reproduces the NumPy ABI
conflict that made the base environment unusable. `requirements.txt` exists so
the dependency surface is legible without conda, but the geospatial stack does
not install reliably through pip.

Then set GDAL's data paths so PROJ can find its datum database:

```bash
conda env config vars set GDAL_DATA="$CONDA_PREFIX/Library/share/gdal"
conda env config vars set PROJ_LIB="$CONDA_PREFIX/Library/share/proj"
conda deactivate && conda activate alband
```

Drop `Library/` from both paths on macOS and Linux. **This step is not optional.**
Without `proj.db`, PROJ silently performs a null datum transformation — an error
of roughly a metre, invisible at county scale, large enough to corrupt a
tile-level spatial join.

Verify:

```bash
python -c "import geopandas, pandas, numpy, pyogrio, openpyxl; print(geopandas.__version__)"
```

### 3. Point the pipeline at the data

On first run, any script prompts once for the path to the `data/` directory and
saves the answer to `.alband_data_root` (gitignored). Absolute, or relative to the
repository root:

```
..\INST490_WB13_AL-BAND_Group-Folder_Summer-2026\data
```

To configure without the prompt — required for any non-interactive run — set the
`ALBAND_DATA_ROOT` environment variable. It takes precedence over everything else.

---

## Running the pipeline

Run order matters. Every county-scoped layer joins to the county layer rather
than re-deriving geometry, and `gap_fields.py` consumes the output of three other
scripts.

```bash
python analysis/scripts/county_layer.py           # 1. the spine — everything joins to this
python analysis/scripts/precinct_layer.py         # 2. independent; checks coverage against it
python analysis/scripts/fcc_broadband_layers.py   # 3. advertised availability
python analysis/scripts/ookla_layer.py            # 4. measured performance
python analysis/scripts/census_layer.py           # 5. household adoption
python analysis/scripts/surveillance_layer.py     # 6. independent
python analysis/scripts/gap_fields.py             # 7. MUST RUN LAST
```

`gap_fields.py` reads the three county-level layers, computes both gap fields and
the access profile, and **rewrites** the fixed broadband, mobile, and census
layers with the derived fields appended. It is idempotent — prior output columns
are dropped and recomputed — so re-running after any input changes is safe and
takes about a second. It touches no raw data.

Each script prints tiered output — `[FIX]` for auto-corrections applied, `[WARN]`
for issues that do not block, `[ERROR]` for failures — and writes a full report to
`analysis/reports/<layer>_validation_YYYYMMDD.md`. **A layer that fails validation
is not written**, and the script exits non-zero.

### Output layers

All nine layers are built, validated with zero errors, and published.

| File | Features | Geometry | `data_vintage` | Size |
|--------|----------|----------|---------|---|
| `alband_counties_al67.geojson` | 67 | Polygon / MultiPolygon | 2024 | 0.85 MB |
| `alband_fixed_broadband_nal43.geojson` | 43 | Polygon / MultiPolygon | 2024-12-31 | 0.48 MB |
| `alband_mobile_broadband_nal43.geojson` | 43 | Polygon / MultiPolygon | 2024-12-31 | 0.45 MB |
| `alband_ookla_county_nal43.geojson` | 43 | Polygon / MultiPolygon | 2024-10-01 | 0.45 MB |
| `alband_ookla_tiles_nal43.geojson` | 26,942 | Polygon | 2024-10-01 | 16.10 MB |
| `alband_census_nal43.geojson` | 43 | Polygon / MultiPolygon | 2024-12-31 | 0.46 MB |
| `alband_precincts_nal43.geojson` | 1,757 | Point | 2020-2024 | 1.28 MB |
| `alband_surveillance_nal43.geojson` | 2,101 | Point | 2026-08-19 | 1.19 MB |
| `alband_surveillance_county_nal43.geojson` | 43 | Polygon / MultiPolygon | 2026-08-19 | 0.44 MB |

`alband_precincts_nal43.xlsx` is also written, carrying the full 2,683-row
in-scope table including records with no usable coordinates, so the non-mappable
third is not lost to analysis.

The Ookla tile layer exceeds AGOL's browser upload ceiling and must be
published or overwritten from ArcGIS Pro. Every other layer uploads through the
browser.

---

## Reading the data correctly

Five things will produce wrong answers if you do not know them. All are
documented in full in `docs/decisions.md`.

**Use `terr_*`, never `any_*`.** The FCC's "Any Technology" category includes
satellite, which is advertised as available essentially everywhere and pins every
county between 99.98% and 100.00% at 100/20. `terr_*` ("Any Terrestrial") is the
analysis baseline and spans 35.27–99.97. `any_*` exists only to compute
`sat_inflation_*`, which quantifies the overreporting as a mappable finding.

**Use `acs_pct_wireline`, never `acs_pct_bband_any`.** The identical defect on the
Census side: ACS's headline broadband row counts cellular data plans. Measured
that way the affordability gap is about six points and there is no finding.
Measured on wireline the median gap is 26.40 points.

**The technology tiers are hierarchical and overlapping. Never sum them.**
`any_` ⊇ `terr_` ⊇ `rel_`, and `sat_` overlaps all of them.

**Both gap figures are floors, not estimates.** Measurement is thinnest exactly
where access is worst — a speed test is run by someone who already has service.
Check `evidence_confidence` before quoting any county-level figure; 15 of 43
counties are Low.

**Filter precincts on `ELECTION_YEAR`.** The layer contains both 2020 (904 mapped
records) and 2024 (853). Without a filter, points double-plot. Also filter on
`MATCH_CONFIDENCE`: 25% of mapped records are Low or unmatched, only 41 of the 43
counties have any mappable points, and roughly a third of in-scope records have no
usable coordinates at all.

**Broadband, civic participation, and surveillance are compared descriptively
only.** Spatial coincidence, not causation. Client-confirmed and non-negotiable.
The data carries no racial variables and supports no claim about racial disparity.

---

## Data dictionary

Every layer carries `data_vintage` (the period the data describes),
`generated_utc` (when the pipeline ran), and `feature_id` (a stable 1-based
index). Every county-scoped layer carries `county_fips` — a zero-padded
five-character string and **the canonical join key across the entire project** —
plus `county_name`, `in_scope_nal43`, `priority_county`, and `priority_tier`
(0–3, where 1 is highest SPLC priority).

### `alband_fixed_broadband_nal43` — the flagship analytical layer

After `gap_fields.py` runs, this layer composites all three axes. 47 fields.

| Field | Meaning |
|---|---|
| `residential_units` | FCC residential unit count (denominator) |
| `fcc_county` | FCC's own county label, retained for traceability |
| `any_pct_*` | Availability, Any Technology — **evidence only, includes satellite** |
| `terr_pct_*` | Availability, Any Terrestrial — **analysis baseline** |
| `rel_pct_*` | Availability, All Wired + Licensed Fixed Wireless — BEAD "reliable broadband" |
| `sat_pct_100_20` | Availability, All Satellite — diagnostic input |
| `sat_inflation_*` | `any_ − terr_`: points of availability that exist only via satellite |
| `unserved_units_100_20` | Residential units without terrestrial 100/20. **Spans BEAD's *unserved* and *underserved* categories — state the definition when quoting** |
| `ookla_pct_dev_100_20` | Device-weighted measured share meeting 100/20 |
| `ookla_pct_tiles_100_20` | Tile-weighted equivalent (robustness check) |
| `ookla_avg_d_mbps` / `ookla_avg_u_mbps` | Device-weighted mean speeds |
| `ookla_tests` | Total tests behind the county's measurement |
| `ookla_confidence` | Low / Moderate / High measurement confidence |
| `acs_pct_wireline` | Households subscribing to cable, fibre, or DSL |
| `acs_pct_cell_only` | Households whose only home internet is a phone |
| `acs_pct_no_internet` | Households with no internet access |
| `acs_income_gradient` | Subscription among $75k+ minus under-$20k, same county |
| `acs_reliability` | Low / Moderate / High, from the ACS margin of error |
| **`gap_100_20`** | **Infrastructure gap:** advertised minus measured |
| `gap_100_20_tile` | Same, tile-weighted (robustness check) |
| **`adopt_gap_25_3`** | **Affordability gap:** available (25/3) minus subscribed |
| `adopt_gap_100_20` | Same at 100/20. Policy-relevant threshold but **not an adoption rate** |
| **`access_profile`** | **Policy-response class** — see below |
| `evidence_confidence` | Weaker of `ookla_confidence` and `acs_reliability` |

Speed tier suffixes: `0_2_0_2`, `10_1`, `25_3`, `100_20`, `250_25`, `1000_100`.
`100_20` is Alabama's statutory standard; `25_3` is the legacy federal floor.

**`access_profile` values.** Evaluated in order — the availability floor overrides
both gaps.

| Value | n | Meaning | Policy response |
|---|---|---|---|
| Availability deficit | 11 | Under 75% terrestrial 100/20 availability | Buildout (BEAD) |
| Dual burden | 12 | Above-median on both gaps | Both |
| Delivery shortfall | 4 | Above-median infrastructure gap only | Enforcement, buildout |
| Adoption shortfall | 9 | Above-median affordability gap only | Subsidy, adoption programmes |
| Connected | 7 | Below median on both, above the floor | Maintain |

### `alband_census_nal43` — the adoption axis

29 fields. `acs_pct_wireline` is the analysis baseline; `acs_pct_bband_any` is
evidentiary. `acs_cell_inflation` is the difference between them — predominantly
cellular but including satellite and fixed wireless. `acs_bband_lt20k` and
`acs_bband_75k_plus` are the income-bracket subscription rates behind
`acs_income_gradient`. `acs_moe_wireline_pct` is the ACS margin of error as a
percentage of the wireline estimate, at the **90%** confidence level.
`terr_pct_25_3`, `terr_pct_100_20`, `adopt_gap_25_3` and `adopt_gap_100_20` are
duplicated here by `gap_fields.py` so the affordability map renders from this
layer without a join.

### `alband_ookla_county_nal43` — the performance axis

23 fields. `ookla_pct_dev_100_20` is primary. `ookla_tiles`, `ookla_tests`,
`ookla_devices`, `ookla_tiles_1_test`, `ookla_pct_tiles_1_test` and
`ookla_med_tests_per_tile` are the measurement-density fields that document the
inverse-representation problem; `ookla_confidence` tiers them.

### `alband_ookla_tiles_nal43` — the visual surface

26,942 zoom-16 quadkey tiles (~610 m), one per tile whose representative point
falls inside an in-scope county. `perf_class` is the styling field: **Meets
100/20** (17,129), **Download only** (4,137), **Meets neither** (5,676).
"Download only" is the category most broadband analyses drop, and it is where the
Alabama gap lives — download speeds are broadly adequate, upload is not.

### `alband_mobile_broadband_nal43`

17 fields. Coverage is measured over **land area**, not households, so it is not
comparable to fixed availability and no gap is computed. `mobile_5g1_*` and
`mobile_5g2_*` are the two 5G speed tiers, `_outdoor_` and `_vehicle_` the two
signal environments. 3G fields are dropped — decommissioned before this vintage,
and 0.00 everywhere. `acs_pct_cell_only` is attached as a descriptive companion.

### `alband_precincts_nal43`

1,757 points, carrying the source workbook's fields unchanged plus `county_fips`.
`MATCH_METHOD`, `MATCH_CONFIDENCE` and `MATCH_SCORE` describe a
Secretary-of-State-to-VTD match performed **outside this repository** by an
undocumented methodology; they are retained so a user can filter on match quality.

### `alband_surveillance_nal43` / `_county_`

2,101 camera points and their county aggregates. `brand` distinguishes vendors
(1,874 Flock Safety, plus Motorola, Genetec, Neology, Avigilon and others);
`is_flock` flags the subset. `cameras_per_1000_sqkm` normalises by land area.
Counts are a **floor** — crowdsourced OSM contributions, 97% of them added within
the last two years.

---

## Working practices

**Never commit to `main`.** Branch, open a PR, one approval required — enforced by
branch protection.

**Output filenames are permanent.** ArcGIS Online's *Update Data → Overwrite
entire layer* matches on filename. Renaming a file breaks the overwrite path and
forces "Save as", which orphans the layer and breaks every map referencing it.
Dating lives in `data_vintage` and in `data/processed/archive/`.

**Overwrite, never delete** — applies to AGOL items as well as files.

**Findings travel as fields, not new layers.** A new analytical result is an
additive column on an existing layer, which keeps the overwrite path intact and
means symbology and popups survive a rebuild.

**Record decisions in `docs/decisions.md`**, not in commit messages or Discord. A
short entry stating what was decided and why. Superseded entries are marked, not
deleted.

---

## Reproducing a sweep for a future cycle

The pipeline is built so a future team can rerun it against new data without
touching logic.

1. Complete Setup above with a fresh `data/raw/`.
2. Re-pull each raw source using the URLs, filters, and query parameters in
   `docs/decisions.md` §6. Do not reuse this cycle's files.
3. Update the vintage constants in `analysis/config.py`: `CENSUS_CB_VINTAGE`,
   `FCC_VINTAGE`, `OOKLA_VINTAGE`, `ACS_VINTAGE`, `PRECINCT_VINTAGE`,
   `SURVEILLANCE_VINTAGE`.
4. Adjust `EXCLUDED_COUNTIES` if the study area changes. All county filtering
   derives from that one list, and `county_layer.py` raises if the arithmetic does
   not come out.
5. Run the scripts in order. **Read every `[WARN]`** — source schemas drift
   between vintages and the warnings are how you find out.
6. In ArcGIS Online, use *Update Data → Overwrite entire layer* on each existing
   item, selecting the identically-named regenerated file. Symbology, popups, and
   map references survive.

### Four known limits on reproducibility

**Ookla is not byte-reproducible.** Ookla reaggregates published data to honour
data-subject access requests, so the same quarter downloaded twice can differ.

**The precinct workbook cannot be regenerated.** It was supplied externally with
its matching methodology undocumented.

**Census field names drift.** The 2024 boundary release renamed `AFFGEOID` to
`GEOIDFQ`; S2801's subject-table row numbering has shifted between vintages.
Re-verify the schema against the label row before trusting a variable code.

**OpenStreetMap has no fixed vintage.** The surveillance layer's `data_vintage` is
a retrieval date, and coverage grows continuously.

---

## Data sources

Full manifest with URLs, filters, licences, attributions, and known defects:
**`docs/decisions.md` §6.**

FCC Broadband Data Collection (as-of 2024-12-31) · Census cartographic boundary
files (`cb_2024_us_county_500k`) · Census ACS 5-Year Estimates 2020–2024, tables
B28002 and S2801 · Ookla Open Data, Q4 2024 fixed performance tiles (CC BY-NC-SA
4.0) · Alabama Secretary of State precinct results matched to Census 2020 VTDs,
supplied externally · OpenStreetMap via DeFlock (ODbL 1.0).

Microsoft Airband, M-Lab, Ookla mobile tiles, B28004, and ADECA/BEAD
challenge-process records were each identified, scoped, and set aside for reasons
recorded in `docs/decisions.md` §9.
