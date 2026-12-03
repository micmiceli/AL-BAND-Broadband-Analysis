"""Build the AL-BAND Ookla measured-performance layers.

Produces TWO outputs from one pass over the raw national tile file:

  1. alband_ookla_tiles_nal43.geojson  :  tile-level measured performance, the visual surface. 
     One feature per zoom-16 tile (~610 m) whose centroid falls inside an in-scope county.

  2. alband_ookla_county_nal43.geojson  :  county-level aggregate, 43 features.
     This is our ANALYTICAL product: it carries the measured share that gets subtracted from FCC advertised availability to produce the flagship gap
     field. It also carries the measurement-density fields that document the inverse-representation problem.

WHY WE CHOSE A SPATIAL JOIN & NOT A CLIP. 
 The previous version dissolved the 43 counties into a single boundary and called gpd.clip(). 
 That produced no county attribution at all (which makes the gap field impossible) and clipping mutates geometry at boundaries, 
 splitting edge tiles into slivers and duplicating their attributes. 
 Here each tile is assigned to exactly one county by testing its centroid, so geometry is never modified and no tile is double-counted.

WEIGHTING. FCC fixed availability is expressed as a share of residential UNITS. 
 The comparable Ookla quantity is therefore device-weighted, not tile-weighted: 
 a 610 m square holding 400 households should not count the same as one holding 2. 
 Both are computed; ookla_pct_dev_100_20 is the primary measured value and ookla_pct_tiles_100_20 is the robustness check.
 The difference between them is itself reportable.

Depends on county_layer.py having run first.
"""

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
OOKLA_RAW = config.OOKLA_RAW
TILES_OUTPUT = config.OUT_OOKLA_TILES
COUNTY_OUTPUT = config.OUT_OOKLA_COUNTY

# Bounding box for Alabama in WGS84, padded. Applied as a read-time filter so the ~4 million national tiles never show up in memory. 
# This *should* cut a minutes-long run down to a seconds-long one.
AL_BBOX = (-88.60, 30.10, -84.70, 35.10)

# Alabama's statutory service standard, and the old federal floor.
STANDARD_DOWN, STANDARD_UP = 100.0, 20.0
LEGACY_DOWN, LEGACY_UP = 25.0, 3.0

# Measurement confidence thresholds. 
# Counties below them are flagged, never dropped; dropping thin counties would erase exactly the underserved places the project exists to find.

# Thresholds are on ABSOLUTE test count because sample size governs how much weight a measured value can carry. 
 # Normalising by residential units was tested and rejected: it divides away the very quantity being assessed, landing Jefferson's 24,614 tests mid-pack behind Clay's 1,009. 
 # Median tests per tile was also rejected: it takes only five distinct values across 43 counties and sits at 2.0 for most, so it discriminates on noise.
SPARSE_TESTS = 1500
SPARSE_PCT_SINGLE_TEST = 45.0
CONFIDENT_TESTS = 4000
CONFIDENT_PCT_SINGLE_TEST = 35.0


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Raw input
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def load_ookla_tiles(log: common.FixLog) -> gpd.GeoDataFrame:
    """Read the national Ookla tile shapefile, prefiltered to Alabama.

    Reads the zip directly rather than an unpacked directory. A shapefile is four interdependent files & Google Drive sync has already dropped .shp/.shx
    from this dataset once, which is what killed the previous rebuild. Leaving the archive sealed makes that failure structurally impossible.
    """

    if not OOKLA_RAW.exists():
        raise FileNotFoundError(
            f"Ookla raw file not found:\n{OOKLA_RAW}\n\nDownload it from the Ookla open-data S3 bucket; see data/README.md for the URL pattern."
        )

    log.info(f"reading Ookla tiles from {OOKLA_RAW.name}")
    tiles = _load_shapefile(log)

    if tiles.empty:
        raise ValueError(
            "No Ookla tiles fell inside the Alabama bounding box. Check that AL_BBOX is in the same CRS (coordinate reference system) as the source file."
        )

    log.info(f"tiles inside Alabama bbox: {len(tiles):,}")
    return tiles


def _load_shapefile(log: common.FixLog) -> gpd.GeoDataFrame:
    """Read the shapefile with the bbox pushed down to the OGR reader.

    The bbox (bounding box) filter is not an optimisation detail. The national file holds roughly four million tiles; without a pushdown this 
    materialises all of them before a single Alabama record is selected.
    """

    if OOKLA_RAW.suffix.lower() != ".zip":
        raise ValueError(
            f"Expected the sealed Ookla .zip, got {OOKLA_RAW.name}. Point config.OOKLA_RAW at the downloaded archive."
        )

    # geopandas reads inside a zip via the /vsizip/ virtual filesystem, but only if the .shp member is named explicitly.
    with zipfile.ZipFile(OOKLA_RAW) as archive:
        members = [
            name for name in archive.namelist()
            if name.lower().endswith(".shp")
        ]

    if len(members) != 1:
        raise ValueError(
            f"Expected exactly one .shp inside {OOKLA_RAW.name}, found {members}."
        )

    log.info(f"reading zipped shapefile member {members[0]}")

    # GDAL's /vsizip/ virtual filesystem, not the fsspec-style zip:// scheme.
    # The pyogrio engine hands the path straight to GDAL, which needs forward slashes; a Windows path with backslashes and a drive-letter colon
    # fails here with a misleading "no such file" error. as_posix() converts 'C:\<user>\...' to 'C:/<user>/...,' which GDAL accepts including the spaces.
    path = f"/vsizip/{OOKLA_RAW.as_posix()}/{members[0]}"

    tiles = gpd.read_file(path, bbox=AL_BBOX, engine="pyogrio")

    if tiles.crs is None:
        raise ValueError("The Ookla shapefile has no defined CRS.")
    if tiles.crs.to_epsg() != 4326:
        tiles = tiles.to_crs(epsg=4326)

    return tiles


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Counties
# ---------------------------------------------------------------------------------------------------------------------------------------------------

def load_alband_counties(log: common.FixLog) -> gpd.GeoDataFrame:
    """Load the canonical county layer & return the 43 counties in scope.

    Geometry is read from alband_counties_al67.geojson rather than re-derived from the Census shapefile, so there's exactly one definition
    of county boundaries in the project, and that way the scope & priority flags travel with it.
    """

    if not COUNTY_LAYER.exists():
        raise FileNotFoundError(
            f"County layer not found:\n{COUNTY_LAYER}\n\nRun county_layer.py first."
        )

    counties = gpd.read_file(COUNTY_LAYER)
    log.info(f"loaded {len(counties)} counties from {COUNTY_LAYER.name}")

    counties["county_fips"] = common.pad_fips(
        counties["county_fips"], 5, log, "county_fips"
    )

    in_scope = counties[counties["in_scope_nal43"].astype(bool)].copy()

    if len(in_scope) != config.EXPECTED_NAL43_COUNT:
        raise ValueError(
            f"Expected {config.EXPECTED_NAL43_COUNT} in-scope counties in {COUNTY_LAYER.name}, found {len(in_scope)}."
        )

    keep = ["county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "geometry"]
    in_scope = in_scope[[c for c in keep if c in in_scope.columns]].copy()

    return in_scope.to_crs(epsg=4326).reset_index(drop=True)


def attach_county_fips(tiles: gpd.GeoDataFrame, counties: gpd.GeoDataFrame, log: common.FixLog,) -> gpd.GeoDataFrame:
    """Assign each tile to exactly one county by testing its centroid.

    Tiles whose centroid falls outside the 43 in-scope counties (Gulf Coast, Black Belt, neighbouring states, open water) are dropped here.
    That drop is the scope filter, and it's the only one applied.
    """

    centroids = tiles[["geometry"]].copy()
    centroids["geometry"] = tiles.geometry.representative_point()

    joined = gpd.sjoin(
        centroids,
        counties[["county_fips", "county_name", "priority_county", "priority_tier", "geometry"]],
        how="left",
        predicate="within",
    )

    # sjoin can emit duplicate index entries where county polygons overlap at shared borders. Keep first assignment so tile counts stay accurate.
    joined = joined[~joined.index.duplicated(keep="first")]

    for field in ("county_fips", "county_name", "priority_county", "priority_tier"):
        tiles[field] = joined[field]

    outside = int(tiles["county_fips"].isna().sum())
    if outside:
        log.info(f"dropped {outside:,} tiles outside the 43 in-scope counties")

    tiles = tiles[tiles["county_fips"].notna()].copy()

    if tiles.empty:
        raise ValueError(
            "No Ookla tiles fell inside the 43 in-scope counties. Check the CRS of both inputs before assuming the data is bad."
        )

    log.info(f"tiles assigned to in-scope counties: {len(tiles):,}")
    return tiles.reset_index(drop=True)


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Derived tile fields
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def derive_tile_fields(
    tiles: gpd.GeoDataFrame,
    log: common.FixLog,
) -> gpd.GeoDataFrame:
    """Convert Kbps to Mbps & flag each tile against the two standards."""

    conversions = {
        "avg_d_kbps": "avg_download_mbps",
        "avg_u_kbps": "avg_upload_mbps",
    }

    for source, target in conversions.items():
        if source not in tiles.columns:
            raise ValueError(
                f"Expected column {source!r} in the Ookla file. Available: {sorted(tiles.columns)}"
            )
        tiles[target] = (pd.to_numeric(tiles[source], errors="coerce") / 1000).round(2)

    for field in ("tests", "devices", "avg_lat_ms"):
        if field in tiles.columns:
            tiles[field] = pd.to_numeric(tiles[field], errors="coerce")

    meets_down = tiles["avg_download_mbps"] >= STANDARD_DOWN
    meets_up = tiles["avg_upload_mbps"] >= STANDARD_UP

    tiles["meets_100_20"] = (meets_down & meets_up).astype("int8")
    tiles["meets_25_3"] = (
        (tiles["avg_download_mbps"] >= LEGACY_DOWN)
        & (tiles["avg_upload_mbps"] >= LEGACY_UP)
    ).astype("int8")

    # The three-way split is meant to be the styling field: it separates "genuinely slow" from "fast enough to download, too slow to upload,", 
    # which is where AL-BAND believes the real Alabama gap lives.
    tiles["perf_class"] = np.select(
        [meets_down & meets_up, meets_down & ~meets_up],
        ["Meets 100/20", "Download only"],
        default="Meets neither",
    )

    single = int((tiles["tests"] <= 1).sum()) if "tests" in tiles else 0
    if single:
        log.info(
            f"{single:,} tiles ({single / len(tiles) * 100:.1f}%) rest on a single test"
        )

    return tiles


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# County aggregation
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def aggregate_to_counties(
    tiles: gpd.GeoDataFrame,
    counties: gpd.GeoDataFrame,
    log: common.FixLog,
) -> gpd.GeoDataFrame:
    """Aggregate tiles up to one record per county & attach county geometry."""

    frame = pd.DataFrame(tiles.drop(columns="geometry"))
    weight = frame["devices"].fillna(0).clip(lower=0)
    frame = frame.assign(_w=weight)

    def weighted(group: pd.DataFrame, column: str) -> float:
        w = group["_w"]
        values = group[column]
        valid = values.notna() & (w > 0)
        if not valid.any():
            return float(values.mean()) if values.notna().any() else np.nan
        return float(
            np.average(values[valid], weights=w[valid])
        )

    records = []
    for fips, group in frame.groupby("county_fips", sort=True):
        tile_count = len(group)
        records.append({
            "county_fips": fips,
            "ookla_tiles": int(tile_count),
            "ookla_tests": int(group["tests"].fillna(0).sum()),
            "ookla_devices": int(group["devices"].fillna(0).sum()),
            "ookla_avg_d_mbps": round(weighted(group, "avg_download_mbps"), 2),
            "ookla_avg_u_mbps": round(weighted(group, "avg_upload_mbps"), 2),
            "ookla_med_d_mbps": round(float(group["avg_download_mbps"].median()), 2),
            "ookla_med_u_mbps": round(float(group["avg_upload_mbps"].median()), 2),
            "ookla_avg_lat_ms": (round(weighted(group, "avg_lat_ms"), 1) if "avg_lat_ms" in group else None),
            # Device-weighted share: the primary measured value, designed so it's comparable to the FCC's unit-based availability share.
            "ookla_pct_dev_100_20": round(weighted(group, "meets_100_20") * 100, 2),
            # Tile share: every 610 m square counts equally. Area-based robustness check on the above field.
            "ookla_pct_tiles_100_20": round(float(group["meets_100_20"].mean()) * 100, 2),
            "ookla_pct_tiles_25_3": round(float(group["meets_25_3"].mean()) * 100, 2),
            "ookla_tiles_1_test": int((group["tests"] <= 1).sum()),
            "ookla_med_tests_per_tile": round(float(group["tests"].median()), 1),
        })

    summary = pd.DataFrame.from_records(records)

    summary["ookla_pct_tiles_1_test"] = (summary["ookla_tiles_1_test"] / summary["ookla_tiles"] * 100).round(2)

    # Measurement confidence, so a thin county is never silently read as a measured finding. 
    # This is meant to be the "inverse-representation problem" made into a field: the counties with the worst access generate the least data.
    summary["ookla_confidence"] = np.select(
        [
            (summary["ookla_tests"] < SPARSE_TESTS)
            | (summary["ookla_pct_tiles_1_test"] > SPARSE_PCT_SINGLE_TEST),
            (summary["ookla_tests"] >= CONFIDENT_TESTS)
            & (summary["ookla_pct_tiles_1_test"] <= CONFIDENT_PCT_SINGLE_TEST),
        ],
        ["Low", "High"],
        default="Moderate",
    )

    layer = counties.merge(summary, on="county_fips", how="left", validate="one_to_one")

    missing = layer[layer["ookla_tiles"].isna()]
    if not missing.empty:
        names = ", ".join(sorted(missing["county_name"]))
        log.warn(
            f"{len(missing)} in-scope counties have zero Ookla tiles and will carry null measured values: {names}"
        )
        layer["ookla_tiles"] = layer["ookla_tiles"].fillna(0)
        layer["ookla_confidence"] = layer["ookla_confidence"].fillna("None")

    low = int((layer["ookla_confidence"] == "Low").sum())
    log.info(f"county aggregate built for {len(layer)} counties; {low} flagged Low confidence")

    return layer.reset_index(drop=True)


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Export
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def clean_for_arcgis(layer: gpd.GeoDataFrame, fields: list[str]) -> gpd.GeoDataFrame:
    """Keep ArcGIS-safe fields, repair geometry, project to WGS 84."""

    missing = [f for f in fields if f not in layer.columns]
    if missing:
        raise ValueError(f"Expected fields are missing: {missing}\nAvailable: {list(layer.columns)}")

    cleaned = layer[fields + ["geometry"]].copy()
    cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    invalid = int((~cleaned.geometry.is_valid).sum())
    if invalid:
        cleaned["geometry"] = cleaned.geometry.make_valid()
        cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    cleaned = cleaned.to_crs(epsg=4326)
    cleaned.insert(0, "feature_id", range(1, len(cleaned) + 1))

    return cleaned.reset_index(drop=True)


def export_layers() -> None:
    """Build and write both Ookla layers."""

    log = common.FixLog("ookla_layer")

    counties = load_alband_counties(log)
    tiles = load_ookla_tiles(log)
    tiles = attach_county_fips(tiles, counties, log)
    tiles = derive_tile_fields(tiles, log)

    county_layer = aggregate_to_counties(tiles, counties, log)

    tile_fields = [
        "quadkey", "county_fips", "county_name", "priority_county", "priority_tier", "avg_download_mbps", "avg_upload_mbps",
        "meets_100_20", "meets_25_3", "perf_class", "tests", "devices", "avg_lat_ms",
    ]
    tile_fields = [f for f in tile_fields if f in tiles.columns]

    county_fields = [
        "county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "ookla_tiles", "ookla_tests", "ookla_devices",
        "ookla_avg_d_mbps", "ookla_avg_u_mbps", "ookla_med_d_mbps", "ookla_med_u_mbps", "ookla_avg_lat_ms", "ookla_pct_dev_100_20", 
        "ookla_pct_tiles_100_20", "ookla_pct_tiles_25_3", "ookla_tiles_1_test", "ookla_pct_tiles_1_test", "ookla_med_tests_per_tile", "ookla_confidence",
    ]
    county_fields = [f for f in county_fields if f in county_layer.columns]

    tile_layer = clean_for_arcgis(tiles, tile_fields)
    county_layer = clean_for_arcgis(county_layer, county_fields)

    tile_layer = common.stamp_metadata(tile_layer, config.OOKLA_VINTAGE)
    county_layer = common.stamp_metadata(county_layer, config.OOKLA_VINTAGE)

    ok = True

    if len(county_layer) != config.EXPECTED_NAL43_COUNT:
        log.error(f"expected {config.EXPECTED_NAL43_COUNT} county features, found {len(county_layer)}")
        ok = False

    for name, layer, path, geom in (
        ("ookla_county", county_layer, COUNTY_OUTPUT,
         ["Polygon", "MultiPolygon"]),
        ("ookla_tiles", tile_layer, TILES_OUTPUT,
         ["Polygon", "MultiPolygon"]),
    ):
        valid = common.validate_layer(
            layer,
            log,
            expect_geometry=geom,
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