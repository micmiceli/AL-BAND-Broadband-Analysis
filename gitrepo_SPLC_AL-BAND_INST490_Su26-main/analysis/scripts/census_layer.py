"""Builds the AL-BAND Census adoption layer from ACS B28002 and S2801.

Produces alband_census_nal43.geojson: one feature per in-scope county carrying household subscription, device access, and income-stratified
subscription fields. This is the adoption axis of the three-layer stack and the input to the affordability half of AL-BAND's flagship gap analysis.

WHY WIRELINE AND NOT "BROADBAND OF ANY TYPE". B28002_004E, the row a reader naturally reaches for, counts a household as having broadband if it has
 cable, fibre, DSL, a CELLULAR DATA PLAN, satellite, or fixed wireless. Measured against FCC fixed availability that produces a median adoption gap
 of ~6 points & the conclusion that Northern Alabama has no affordability problem. Measured against B28002_007E, wireline only, the
 median gap is about 30 points. This is structurally the same error as filtering FCC on "Any Technology" rather than "Any Terrestrial": a
 technology that does not belong in the denominator is inflating it toward 100%, and the correction is retained here as acs_cell_inflation so the
 finding is documented rather than simply avoided.

WHY THE ADOPTION GAP USES terr_pct_25_3, NOT terr_pct_100_20. ACS records whether a household subscribes to wireline service, at any speed. 
 FCC data records whether service is available at a speed threshold. Comparing 'subscription at any speed' against 'availability at 100/20' produced four
 negative counties, all of them low-availability places where households subscribe to sub-100/20 DSL. Against the 25/3 tier the comparison is like-for-like. 
 The 100/20 version is retained as a secondary field because it's the policy-relevant threshold, but it shouldn't be read as an adoption rate. 
 That calculation lives in gap_fields.py; this script only supplies the subscription side.

MARGINS OF ERROR. ACS margins are published at 90% confidence, not 95%. 
 acs_reliability flags counties where the margin on the wireline estimate is large relative to the estimate itself, mirroring ookla_confidence on the
 measured axis so every non-administrative source in the project carries a stated confidence field.

Depends on county_layer.py having run first.
"""

import re
import sys
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import common

COUNTY_LAYER = config.OUT_COUNTIES
B28002_DIR = config.ACS_B28002_DIR
S2801_DIR = config.ACS_S2801_DIR
OUTPUT_FILE = config.OUT_CENSUS

# Margin of error as a percentage of the estimate, on the wireline subscription count. 
# Calibrated against the observed NAL43 distribution: median is 4.6%, maximum is 16.0%.
RELIABLE_MOE_PCT = 5.0
MARGINAL_MOE_PCT = 10.0


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Raw input
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def read_acs_zip(directory: Path, label: str, log: common.FixLog):
    """Read the -Data.csv out of a sealed data.census.gov export.

    The archive is left sealed for the same reason as the Ookla shapefile: an export is several interdependent files & a partial sync is silent.
    The archive filename carries a download timestamp that changes on every re-download, so the directory is globbed rather than a filename being
    hard-coded because re-pulling the table must not require a config edit.

    Row 1 of the CSV is variable codes and row 2 is human-readable labels.
    Row 2 is skipped; without that, pandas reads the label row as data and every numeric column silently becomes an object column.
    """

    if not directory.exists():
        raise FileNotFoundError(
            f"{label} directory not found:\n{directory}\n\nDownload the table from data.census.gov at county level for Alabama and drop the .zip in unmodified."
        )

    archives = sorted(directory.glob("*.zip"))
    if len(archives) != 1:
        raise ValueError(
            f"Expected exactly one .zip in {directory}, found {[a.name for a in archives]}. Remove superseded downloads so the vintage in use is unambiguous."
        )

    archive_path = archives[0]

    with zipfile.ZipFile(archive_path) as archive:
        members = [
            name for name in archive.namelist()
            if name.endswith("-Data.csv")
        ]
        if len(members) != 1:
            raise ValueError(
                f"Expected exactly one -Data.csv inside {archive_path.name}, found {members}."
            )
        with archive.open(members[0]) as handle:
            frame = pd.read_csv(handle, skiprows=[1], dtype=str)

    log.info(f"{label}: read {members[0]} from {archive_path.name}")

    if len(frame) != config.EXPECTED_STATE_COUNTY_COUNT:
        raise ValueError(
            f"{label} returned {len(frame)} rows, expected {config.EXPECTED_STATE_COUNTY_COUNT} Alabama counties. Check that the geography filter was set to all counties in Alabama."
        )

    # GEO_ID arrives as 0500000US01001. The trailing five characters are the county FIPS, already zero-padded, so no coercion is needed.
    frame["county_fips"] = frame["GEO_ID"].str[-5:]

    return frame


def to_numeric(
    frame: pd.DataFrame,
    prefix: str,
    label: str,
    log: common.FixLog,
) -> pd.DataFrame:
    """Coerce estimate and margin columns, logging any suppressed cells.

    ACS uses annotation characters in place of values where the sample was too small: '-' for a suppressed estimate, '**' for a margin that cannot
    be computed, '(X)' for not applicable. These become NaN rather than being silently read as zero, which would understate a rate.
    """

    columns = [c for c in frame.columns if c.startswith(prefix)]
    suppressed = 0

    for column in columns:
        original = frame[column]
        coerced = pd.to_numeric(original, errors="coerce")
        lost = int(coerced.isna().sum() - original.isna().sum())
        if lost:
            flagged = sorted(
                {
                    v for v in original[coerced.isna() & original.notna()]
                    if not re.fullmatch(r"-?\d+(\.\d+)?", str(v))
                }
            )
            log.warn(
                f"{label}.{column}: {lost} suppressed cells {flagged[:3]} coerced to null"
            )
            suppressed += lost
        frame[column] = coerced

    if not suppressed:
        log.info(f"{label}: all {len(columns)} numeric columns clean")

    return frame


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Derived fields
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def derive_b28002(frame: pd.DataFrame, log: common.FixLog) -> pd.DataFrame:
    """Subscription rates from the detailed table.

    Rates are computed from counts rather than taken from a pre-divided percentage column so that every denominator in the project is one this
    script chose. The whole B28002 correction exists because an inherited denominator was wrong.
    """

    households = frame["B28002_001E"]

    out = pd.DataFrame({
        "county_fips": frame["county_fips"],
        "acs_households": households.astype("int64"),
    })

    rates = {
        # Primary. Cable, fiber, or DSL: the counterpart to FCC fixed.
        "acs_pct_wireline": "B28002_007E",
        # Wireline as the sole subscription.
        "acs_pct_wireline_only": "B28002_008E",
        # Evidentiary. The headline row, inflated by cellular.
        "acs_pct_bband_any": "B28002_004E",
        "acs_pct_any_subscription": "B28002_002E",
        "acs_pct_cellular": "B28002_005E",
        # Households whose only home internet is a phone.
        "acs_pct_cell_only": "B28002_006E",
        "acs_pct_satellite": "B28002_009E",
        "acs_pct_no_internet": "B28002_013E",
    }

    for name, source in rates.items():
        out[name] = (frame[source] / households * 100).round(2)

    # Direct parallel to sat_inflation_* on the FCC layer: 
    # the number of percentage points by which counting cellular inflates the apparent broadband subscription rate.
    out["acs_cell_inflation"] = (out["acs_pct_bband_any"] - out["acs_pct_wireline"]).round(2)

    out["acs_moe_wireline_pct"] = (frame["B28002_007M"] / frame["B28002_007E"] * 100).round(1)

    out["acs_reliability"] = np.select(
        [
            out["acs_moe_wireline_pct"] <= RELIABLE_MOE_PCT,
            out["acs_moe_wireline_pct"] <= MARGINAL_MOE_PCT,
        ],
        ["High", "Moderate"],
        default="Low",
    )

    log.info(
        f"B28002: wireline {out['acs_pct_wireline'].min():.2f} to {out['acs_pct_wireline'].max():.2f}%, cellular inflation median "
        f"{out['acs_cell_inflation'].median():.2f} points"
    )

    return out


def derive_s2801(frame: pd.DataFrame, log: common.FixLog) -> pd.DataFrame:
    """Device access and income-stratified subscription from the subject table.

    S2801 supplies two things B28002 doesn't: computing-device ownership, which is a separate barrier from subscription, and a subscription
    breakdown by household income, which is the affordability evidence. Its income brackets use broadband of any type, so the LEVELS carry the same
    cellular inflation as B28002_004E, but the GRADIENT between brackets within a county is unaffected by a bias that applies to both, and the
    gradient is the finding.

    B28004 offers finer income brackets but its county-level cells are far smaller and its margins correspondingly worse. S2801 was chosen for
    that reason & because it's already named in the client requirements doc.
    """

    households = frame["S2801_C01_001E"]

    out = pd.DataFrame({
        "county_fips": frame["county_fips"],
        "acs_pct_no_computer": (frame["S2801_C01_011E"] / households * 100).round(2),
        "acs_pct_smartphone_only": (frame["S2801_C01_006E"] / households * 100).round(2),
        # Denominators here are the bracket totals, not all households.
        "acs_bband_lt20k": (frame["S2801_C01_022E"] / frame["S2801_C01_020E"] * 100).round(2),
        "acs_bband_75k_plus": (frame["S2801_C01_030E"] / frame["S2801_C01_028E"] * 100).round(2),
    })

    # The affordability signal: percentage points separating subscription among households above $75,000 from those below $20,000, within the same county. 
    # Availability is held constant by construction.
    out["acs_income_gradient"] = (out["acs_bband_75k_plus"] - out["acs_bband_lt20k"]).round(2)

    log.info(
        f"S2801: income gradient {out['acs_income_gradient'].min():.2f} to {out['acs_income_gradient'].max():.2f} points, median "
        f"{out['acs_income_gradient'].median():.2f}"
    )

    return out


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Counties
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def load_alband_counties(log: common.FixLog) -> gpd.GeoDataFrame:
    """Load the canonical county layer and return the 43 in scope."""

    if not COUNTY_LAYER.exists():
        raise FileNotFoundError(
            f"County layer not found:\n{COUNTY_LAYER}\n\nRun county_layer.py first."
        )

    counties = gpd.read_file(COUNTY_LAYER)
    counties["county_fips"] = common.pad_fips(counties["county_fips"], 5, log, "county_fips")

    in_scope = counties[counties["in_scope_nal43"].astype(bool)].copy()

    if len(in_scope) != config.EXPECTED_NAL43_COUNT:
        raise ValueError(
            f"Expected {config.EXPECTED_NAL43_COUNT} in-scope counties, found {len(in_scope)}."
        )

    keep = ["county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "geometry"]
    in_scope = in_scope[[c for c in keep if c in in_scope.columns]]

    log.info(f"loaded {len(in_scope)} in-scope counties")
    return in_scope.to_crs(epsg=4326).reset_index(drop=True)


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------------------------------------------------------------------------------

def clean_for_arcgis(layer: gpd.GeoDataFrame, fields: list[str]) -> gpd.GeoDataFrame:
    """Keep ArcGIS-safe fields, repair geometry, project to WGS 84."""

    missing = [f for f in fields if f not in layer.columns]
    if missing:
        raise ValueError(
            f"Expected fields are missing: {missing}\nAvailable: {list(layer.columns)}"
        )

    cleaned = layer[fields + ["geometry"]].copy()
    cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    if int((~cleaned.geometry.is_valid).sum()):
        cleaned["geometry"] = cleaned.geometry.make_valid()
        cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    cleaned = cleaned.to_crs(epsg=4326)
    cleaned.insert(0, "feature_id", range(1, len(cleaned) + 1))

    return cleaned.reset_index(drop=True)


def export_layer() -> None:
    """Build & write the Census adoption layer."""

    log = common.FixLog("census_layer")

    counties = load_alband_counties(log)

    b28002 = read_acs_zip(B28002_DIR, "B28002", log)
    b28002 = to_numeric(b28002, "B28002_", "B28002", log)

    s2801 = read_acs_zip(S2801_DIR, "S2801", log)
    s2801 = to_numeric(s2801, "S2801_", "S2801", log)

    # Both tables report the same universe. If their household totals ever disagree, the two downloads are different vintages
    # & every derived rate below would be silently mixing them.
    totals = b28002.set_index("county_fips")["B28002_001E"]
    check = s2801.set_index("county_fips")["S2801_C01_001E"]
    mismatched = totals[totals.ne(check.reindex(totals.index))]
    if not mismatched.empty:
        raise ValueError(
            f"{len(mismatched)} counties disagree on household totals between B28002 and S2801." 
            f"The two exports are probably from different ACS vintages. First few: {list(mismatched.index[:5])}"
        )
    log.info("B28002 and S2801 household totals agree across all counties")

    adoption = derive_b28002(b28002, log)
    devices = derive_s2801(s2801, log)

    layer = (
        counties
        .merge(adoption, on="county_fips", how="left", validate="one_to_one")
        .merge(devices, on="county_fips", how="left", validate="one_to_one")
    )

    unmatched = layer[layer["acs_households"].isna()]
    if not unmatched.empty:
        rows = unmatched[["county_fips", "county_name"]].to_string(index=False)
        raise ValueError(f"{len(unmatched)} counties have no ACS record:\n{rows}")

    fields = [
        "county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "acs_households",
        "acs_pct_wireline", "acs_pct_wireline_only", "acs_pct_bband_any", "acs_cell_inflation",
        "acs_pct_any_subscription", "acs_pct_cellular", "acs_pct_cell_only", "acs_pct_satellite", "acs_pct_no_internet",
        "acs_pct_no_computer", "acs_pct_smartphone_only", "acs_bband_lt20k", "acs_bband_75k_plus", "acs_income_gradient",
        "acs_moe_wireline_pct", "acs_reliability",
    ]

    layer = clean_for_arcgis(layer, fields)
    layer = common.stamp_metadata(layer, config.ACS_VINTAGE)

    counts = layer["acs_reliability"].value_counts().to_dict()
    log.info(f"reliability split: {counts}")

    valid = common.validate_layer(
        layer,
        log,
        expect_geometry=["Polygon", "MultiPolygon"],
        fips_field="county_fips",
        required_fields=["county_fips", "county_name", "acs_pct_wireline"],
    )

    if not valid:
        log.error("census layer failed validation; NOT written")
        log.write_report()
        raise SystemExit(1)

    common.write_geojson(layer, OUTPUT_FILE, log)
    log.write_report()


if __name__ == "__main__":
    export_layer()