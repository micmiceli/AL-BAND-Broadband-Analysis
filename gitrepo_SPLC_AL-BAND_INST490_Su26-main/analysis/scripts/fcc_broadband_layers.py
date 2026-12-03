"""Build the FCC BDC fixed & mobile broadband county layers.

Fixed and mobile stay as separate layers because the FCC publishes them as separate summary files with disjoint schemas.

TECHNOLOGY TIERS: the FCC's "Any Technology" category includes GSO and NGSO satellite, which is advertised as available almost everywhere and
floors every Alabama county at ~100% for every speed tier below Gigabit internet. Using it collapses all variance and makes gap analysis impossible. 
This script creates three tiers plus a satellite-inflation diagnostic; see config.FCC_TECH_TIERS. Use terr_* for analysis.

NOTE: DEPENDS ON county_layer.py HAVING RUN FIRST: county geometry is read from the canonical county layer rather than re-derived, so there's one
source of truth for boundaries & the scope/priority flags come along.
"""

import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Project paths
# ----------------------------------------------------------------------------------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import common

COUNTY_LAYER = config.OUT_COUNTIES
FIXED_FILE = config.FCC_FIXED_CSV
MOBILE_FILE = config.FCC_MOBILE_CSV
FIXED_OUTPUT = config.OUT_FIXED
MOBILE_OUTPUT = config.OUT_MOBILE


# Columns carrying one or two distinct values across all 43 counties. 
# They can't drive a choropleth or a filter and they crowd the popup, so they're dropped at export. 
# any_pct_100_20 and sat_pct_100_20 are deliberately retained despite being equally flat: their flatness at Alabama's statutory threshold 
# is the satellite-overreporting finding itself, and they're the evidentiary columns (behind sat_inflation_100_20).
DEAD_FIELDS = {
    "any_pct_0_2_0_2", "any_pct_10_1", "any_pct_25_3", "any_pct_250_25", "sat_inflation_250_25",
    "sat_pct_0_2_0_2", "sat_pct_10_1", "sat_pct_25_3", "sat_pct_250_25", "sat_pct_1000_100", "sat_inflation_1000_100",
}

# 3G was decommissioned by every national carrier before this data vintage.
# Both fields read 0.00 for all 43 counties, which means a reader could misinterpret a retired technology for absent coverage.
RETIRED_MOBILE_FIELDS = {"mobile_3g_outdoor_pct", "mobile_3g_vehicle_pct"}

def convert_percentage_columns(dataframe: pd.DataFrame, columns: list[str], log: common.FixLog) -> pd.DataFrame:
    """
    Convert FCC percentage fields (0.0-1.0) to numeric percentages (0-100).

    The FCC stores these as proportions; verified against the raw CSV, e.g. speed_100_20 = 0.999999895. 
    Our previous implementation guessed at the unit by testing whether the column max was <= 1, 
    which would silently inflate a genuine sub-1% coverage value by 100x. 
    Unit handling is now explicit via config.FCC_VALUES_ARE_PROPORTIONS.
    """

    for column in columns:
        dataframe[column] = pd.to_numeric(
            dataframe[column],
            errors="coerce",
        )

        values = dataframe[column].dropna()

        if not values.empty and values.max() > 1.0 and config.FCC_VALUES_ARE_PROPORTIONS:
            log.warn(
                f"{column}: expected proportions (0-1) but max is {values.max():.4f}; the source format may have changed. Values left unscaled."
            )
        elif config.FCC_VALUES_ARE_PROPORTIONS:
            dataframe[column] = dataframe[column] * 100

        dataframe[column] = dataframe[column].round(2)

    return dataframe


def clean_for_arcgis(
    layer: gpd.GeoDataFrame,
    fields: list[str],
) -> gpd.GeoDataFrame:
    """Keep only useful ArcGIS-safe fields, validate geometry, and convert the layer to WGS 84."""

    missing_fields = [
        field
        for field in fields
        if field not in layer.columns
    ]

    if missing_fields:
        raise ValueError(
            f"The following expected fields are missing:\n{missing_fields}\nAvailable fields: {list(layer.columns)}"
        )

    cleaned = layer[fields + ["geometry"]].copy()

    cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    invalid_count = int((~cleaned.geometry.is_valid).sum())

    if invalid_count > 0:
        print(f"Repairing {invalid_count} invalid geometries...")
        cleaned["geometry"] = (cleaned.geometry.make_valid())

    cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    cleaned = cleaned.to_crs(epsg=4326)

    cleaned.insert(0, "feature_id", range(1, len(cleaned) + 1))

    return cleaned.reset_index(drop=True)


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# County polygons
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def load_alband_counties(log: common.FixLog) -> gpd.GeoDataFrame:
    """Load the canonical county layer and return the 43 in scope.

    Geometry comes from alband_counties_al67.geojson rather than being re-derived from the Census shapefile, 
    so there is exactly one definition of county boundaries in the project. Requires county_layer.py to have run first.
    """

    if not COUNTY_LAYER.exists():
        raise FileNotFoundError(
            f"County layer not found:\n{COUNTY_LAYER}\n\nRun county_layer.py first; it builds the canonical county geometry that this script joins to."
        )

    counties = gpd.read_file(COUNTY_LAYER)
    log.info(f"loaded {len(counties)} counties from {COUNTY_LAYER.name}")

    counties["county_fips"] = common.pad_fips(counties["county_fips"], 5, log, "county_fips")

    in_scope = counties[counties["in_scope_nal43"].astype(bool)].copy()

    if len(in_scope) != config.EXPECTED_NAL43_COUNT:
        raise ValueError(
            f"Expected {config.EXPECTED_NAL43_COUNT} in-scope counties in {COUNTY_LAYER.name}, found {len(in_scope)}."
        )

    keep = ["county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "ALAND", "AWATER", "geometry"]
    in_scope = in_scope[[c for c in keep if c in in_scope.columns]].copy()

    return in_scope.reset_index(drop=True)

# --------------------------------------------------------------------------------------------------------------------------------------------------
# Fixed broadband
# --------------------------------------------------------------------------------------------------------------------------------------------------

def prepare_fixed_broadband(log: common.FixLog) -> pd.DataFrame:
    """
    Prepare one residential fixed-broadband summary record per Alabama county, with availability reported at three technology tiers.

    Tiers are HIERARCHICAL and OVERLAPPING: for the love of all that is holy NEVER SUM THEM:
      any_*   Any Technology, including satellite (inflated; kept to document the FCC's overreporting bias)
      terr_*  Any Terrestrial (analysis baseline; fiber, cable, copper, etc.)
      rel_*   All Wired and Licensed Fixed Wireless (BEAD's definition of "reliable broadband")

    sat_inflation_* is the derived difference any_ minus terr_: the share of a county's reported availability 
    that exists only because a satellite dish can theoretically be pointed at the sky.

    NOTE: unique "technology" field types are:
        [Any Technology, All Wired, Any Terrestrial, All Wired and Licensed Fixed Wireless, Copper, Cable/Fiber, Cable, Fiber, 
        All Satellite, GSO Satellite, NGSO Satellite, All Fixed Wireless, Unlicensed Fixed Wireless, Licensed Fixed Wireless, Other ]
    """

    if not FIXED_FILE.exists():
        raise FileNotFoundError(f"Fixed broadband file not found:\n{FIXED_FILE}")

    log.info("Loading FCC fixed broadband summary...")
    fixed = pd.read_csv(FIXED_FILE, dtype={"geography_id": str}, low_memory=False)

    # Filter to county rows BEFORE padding. The file also contains state, CBSA, congressional-district, & national rows whose identifiers 
    # have different widths; padding those first produces tens of thousands of meaningless entries in the fix log.
    counties_only = fixed[fixed["geography_type"] == "County"].copy()
    counties_only["county_fips"] = common.pad_fips(
        counties_only["geography_id"], 5, log, "geography_id"
    )

    alabama = counties_only[
        counties_only["county_fips"].str.startswith(config.STATE_FIPS)
        & (counties_only["area_data_type"] == "Total")
        & (counties_only["biz_res"] == "R")
    ].copy()

    speed_map = config.FCC_SPEED_COLUMNS
    merged: pd.DataFrame | None = None

    for prefix, technology in config.FCC_TECH_TIERS.items():
        tier = alabama[alabama["technology"] == technology].copy()

        if tier.empty:
            raise ValueError(
                f"No rows found for technology {technology!r}. Available values: {sorted(alabama['technology'].unique())}"
            )

        columns = ["county_fips", "geography_desc", "total_units"] + list(speed_map)
        tier = tier[columns].copy()

        renames = {"geography_desc": "fcc_county", "total_units": "residential_units"}
        renames.update(
            {src: f"{prefix}_pct_{label}" for src, label in speed_map.items()}
        )
        tier = tier.rename(columns=renames)

        tier["residential_units"] = (pd.to_numeric(tier["residential_units"], errors="coerce").fillna(0).astype("int64"))

        tier = convert_percentage_columns(tier, [f"{prefix}_pct_{label}" for label in speed_map.values()], log)

        tier = tier.drop_duplicates(subset="county_fips").reset_index(drop=True)

        if len(tier) != config.EXPECTED_STATE_COUNTY_COUNT:
            raise ValueError(
                f"Expected {config.EXPECTED_STATE_COUNTY_COUNT} Alabama county records for {technology!r}, found {len(tier)}."
            )

        if merged is None:
            merged = tier
        else:
            # fcc_county & residential_units are identical across tiers (verified against the raw CSV), so they're carried once only.
            tier = tier.drop(columns=["fcc_county", "residential_units"])
            merged = merged.merge(
                tier, on="county_fips", how="inner", validate="one_to_one"
            )

    # Satellite inflation: how much of the FCC's reported availability disappears once satellite is excluded. 
    # This is the overreporting bias expressed as a mappable per-county quantity.
    for label in speed_map.values():
        merged[f"sat_inflation_{label}"] = (merged[f"any_pct_{label}"] - merged[f"terr_pct_{label}"]).round(2)

    # Absolute magnitude, not just rate. A percentage answers "how much of this county is covered"; SPLC needs "how many households are not."
    # The two orderings disagree sharply: Jefferson's at ~96.30% availability has more unserved residential units than any county in NAL43, 
    # while Cleburne at ~29.29% has fewer than half as many.
    merged["unserved_units_100_20"] = (
        merged["residential_units"]
        * (100 - merged[f"terr_pct_{speed_map['speed_100_20']}"])
        / 100
    ).round(0).astype("int64")

    log.info(f"prepared {len(merged)} county records across {len(config.FCC_TECH_TIERS)} technology tiers")

    baseline = merged[f"terr_pct_{speed_map['speed_100_20']}"]
    log.info(f"terr_pct_100_20 range: {baseline.min():.2f} to {baseline.max():.2f} ({baseline.nunique()} distinct values)")
    if baseline.nunique() <= 2:
        log.warn("terr_pct_100_20 has almost no variance; check that the technology filter is correct and that satellite rows are excluded.")

    return merged


# -----------------------------------------------------------------------------------------------------------------------------------------------------
# Mobile broadband
# -----------------------------------------------------------------------------------------------------------------------------------------------------

def prepare_mobile_broadband(log: common.FixLog) -> pd.DataFrame:
    """Prepare one mobile-broadband summary record per Alabama county."""

    if not MOBILE_FILE.exists():
        raise FileNotFoundError(
            f"Mobile broadband file not found:\n"
            f"{MOBILE_FILE}"
        )

    log.info("Loading FCC mobile broadband summary...")
    mobile = pd.read_csv(
        MOBILE_FILE,
        dtype={"geography_id": str},
        low_memory=False,
    )

    mobile = mobile[mobile["geography_type"] == "County"].copy()
    mobile["county_fips"] = common.pad_fips(mobile["geography_id"], 5, log, "geography_id")

    mobile = mobile[
        mobile["county_fips"].str.startswith(config.STATE_FIPS)
        & (mobile["area_data_type"] == "Total")
    ].copy()

    mobile = mobile[
        [
            "county_fips",
            "geography_desc",
            "total_area",
            "mobilebb_3g_area_st_pct",
            "mobilebb_3g_area_iv_pct",
            "mobilebb_4g_area_st_pct",
            "mobilebb_4g_area_iv_pct",
            "mobilebb_5g_spd1_area_st_pct",
            "mobilebb_5g_spd1_area_iv_pct",
            "mobilebb_5g_spd2_area_st_pct",
            "mobilebb_5g_spd2_area_iv_pct",
        ]
    ]

    mobile = mobile.rename(
        columns={
            "geography_desc": "fcc_county",
            "mobilebb_3g_area_st_pct": "mobile_3g_outdoor_pct",
            "mobilebb_3g_area_iv_pct": "mobile_3g_vehicle_pct",
            "mobilebb_4g_area_st_pct": "mobile_4g_outdoor_pct",
            "mobilebb_4g_area_iv_pct": "mobile_4g_vehicle_pct",
            "mobilebb_5g_spd1_area_st_pct": "mobile_5g1_outdoor_pct",
            "mobilebb_5g_spd1_area_iv_pct": "mobile_5g1_vehicle_pct",
            "mobilebb_5g_spd2_area_st_pct": "mobile_5g2_outdoor_pct",
            "mobilebb_5g_spd2_area_iv_pct": "mobile_5g2_vehicle_pct",
        }
    )

    mobile["total_area"] = pd.to_numeric(mobile["total_area"], errors="coerce").round(2)

    percentage_columns = [
        "mobile_3g_outdoor_pct",
        "mobile_3g_vehicle_pct",
        "mobile_4g_outdoor_pct",
        "mobile_4g_vehicle_pct",
        "mobile_5g1_outdoor_pct",
        "mobile_5g1_vehicle_pct",
        "mobile_5g2_outdoor_pct",
        "mobile_5g2_vehicle_pct",
    ]

    mobile = convert_percentage_columns(mobile, percentage_columns, log)

    mobile = (mobile.drop_duplicates(subset="county_fips").reset_index(drop=True))

    log.info(f"Prepared {len(mobile)} Alabama county mobile records.")

    if len(mobile) != config.EXPECTED_STATE_COUNTY_COUNT:
        raise ValueError(
            f"Expected {config.EXPECTED_STATE_COUNTY_COUNT} Alabama county mobile records, but found {len(mobile)}."
        )

    return mobile


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Join & Export
# ---------------------------------------------------------------------------------------------------------------------------------------------------

def export_layers() -> None:
    """Join FCC data to the official 43 AL-BAND canonical county polygons & export clean ArcGIS-compatible GeoJSON files."""

    log = common.FixLog("fcc_broadband_layers")

    counties = load_alband_counties(log)
    fixed = prepare_fixed_broadband(log)
    mobile = prepare_mobile_broadband(log)

    fixed_layer = counties.merge(fixed, on="county_fips", how="left", validate="one_to_one")

    mobile_layer = counties.merge(mobile, on="county_fips", how="left", validate="one_to_one")

    for name, layer, probe in (
        ("fixed", fixed_layer, "terr_pct_100_20"),
        ("mobile", mobile_layer, "mobile_4g_outdoor_pct"),
    ):
        missing = layer[layer[probe].isna()]
        if not missing.empty:
            rows = missing[["county_fips", "county_name"]].to_string(index=False)
            raise ValueError(f"{len(missing)} AL-BAND counties are missing {name} broadband data:\n{rows}")

    speed_labels = list(config.FCC_SPEED_COLUMNS.values())

    fixed_fields = (
        ["county_fips", "county_name", "fcc_county", "residential_units", "in_scope_nal43", "priority_county", "priority_tier"]
        + [f"{prefix}_pct_{label}"
           for prefix in config.FCC_TECH_TIERS
           for label in speed_labels]
        + [f"sat_inflation_{label}" for label in speed_labels]
        + ["unserved_units_100_20"]
    )
    fixed_fields = [f for f in fixed_fields if f not in DEAD_FIELDS]

    mobile_fields = [
        "county_fips", "county_name", "fcc_county", "total_area", "in_scope_nal43", "priority_county", "priority_tier",
        "mobile_3g_outdoor_pct", "mobile_3g_vehicle_pct", "mobile_4g_outdoor_pct", "mobile_4g_vehicle_pct",
        "mobile_5g1_outdoor_pct", "mobile_5g1_vehicle_pct", "mobile_5g2_outdoor_pct", "mobile_5g2_vehicle_pct",
    ]
    mobile_fields = [f for f in mobile_fields if f not in RETIRED_MOBILE_FIELDS]

    fixed_layer = clean_for_arcgis(fixed_layer, fixed_fields)
    mobile_layer = clean_for_arcgis(mobile_layer, mobile_fields)

    fixed_layer = common.stamp_metadata(fixed_layer, config.FCC_VINTAGE)
    mobile_layer = common.stamp_metadata(mobile_layer, config.FCC_VINTAGE)

    ok = True
    for name, layer, path in (
        ("fixed", fixed_layer, FIXED_OUTPUT),
        ("mobile", mobile_layer, MOBILE_OUTPUT),
    ):
        if len(layer) != config.EXPECTED_NAL43_COUNT:
            log.error(f"expected {config.EXPECTED_NAL43_COUNT} {name} features, found {len(layer)}")
            ok = False
            continue

        valid = common.validate_layer(
            layer,
            log,
            expect_geometry=["Polygon", "MultiPolygon"],
            fips_field="county_fips",
            required_fields=["county_fips", "county_name"],
        )
        if valid:
            common.write_geojson(layer, path, log)
        else:
            log.error(f"{name} layer failed validation; NOT written")
            ok = False

    log.write_report()

    if not ok:
        raise SystemExit(1)

if __name__ == "__main__":
    export_layers()