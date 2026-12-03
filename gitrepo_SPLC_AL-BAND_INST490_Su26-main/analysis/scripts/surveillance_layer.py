"""Build the AL-BAND surveillance camera layers from DeFlock / OpenStreetMap.

Produces two outputs:
  1. alband_surveillance_nal43.geojson        : one point per camera whose location falls inside an in-scope county.
  2. alband_surveillance_county_nal43.geojson : per-county counts and density, 43 features.

NAMING. This is NOT a Flock layer. DeFlock catalogues automated licence plate readers and surveillance cameras generally: roughly 90% of the
 Alabama records are Flock Safety, with the remainder Motorola Solutions, Genetec, Avigilon, Axis, Rekor, Neology, and unbranded entries. `brand`
 carries the distinction and `is_flock` flags the subset. Labelling the whole layer "Flock" would misstate what it contains.

READ THIS BEFORE MAPPING COUNTS. These are crowdsourced OpenStreetMap contributions, not an enumeration. 
 Two things drive the numbers: actual ALPR deployment, which has expanded sharply over the past two years, and mapping effort, which has expanded 
 alongside it and partly because of it. This data cannot decompose the two. Counts are therefore a FLOOR on deployment, differences between counties 
 reflect both signals at once, and a county with no mapped cameras has no MAPPING, which is not the same as having no cameras. 
 This is the same inverse-representation problem the project documents on the Ookla axis; state it, and the counts remain usable.

SCOPE. The DeFlock export is national (~131,000 records). A bounding box around Alabama would admit parts of Georgia, Mississippi, Florida and Tennessee 
 and would not exclude the Gulf Coast and Black Belt counties outside the project. Each camera is therefore assigned to a county by point-in-polygon test
 and out-of-scope points are dropped. A cheap bounding-box prefilter runs first purely for speed; the county test is what defines scope.

OSM WAYS. A small number of records are tagged on OSM ways (a road) rather than on a node, contrary to the tagging guidance. DeFlock supplies a
 representative point so the geometry is usable, but the WAY's own tags leak into the record: a `ref` of "US 29;GA 8" and a `start_date` of 1923 belong
 to the highway, not to the camera. These are real cameras with upstream tagging errors, so they are kept and flagged through osm_type rather than
 discarded. `start_date` is dropped entirely for this reason, and because its 33 values span four mutually incompatible formats.

Depends on county_layer.py having run first.
"""

import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import common

COUNTY_LAYER = config.OUT_COUNTIES
SURVEILLANCE_RAW = config.SURVEILLANCE_RAW
POINTS_OUTPUT = config.OUT_SURVEILLANCE
COUNTY_OUTPUT = config.OUT_SURVEILLANCE_COUNTY

# OSM camelCase to project snake_case. Renaming here rather than leaving the source names means the layer reads consistently with every other layer in
# the project rather than announcing which upstream it came from.
FIELD_RENAMES = {
    "osmId": "osm_id",
    "osmType": "osm_type",
    "osmTimestamp": "osm_timestamp",
    "osmVersion": "osm_version",
    "direction": "direction_deg",
    "directions": "directions_all",
    "brand": "brand",
    "operator": "operator",
    "mountType": "mount_type",
    "surveillanceZone": "surveillance_zone",
    "directionCardinal": "direction_cardinal",
    "ref": "road_ref",
}

# Present in the export but deliberately not carried. `startDate` appears on 33 records in at least four formats 
# (1923, 2015/04/11, 2024-06, 2024-12-24) and on way-tagged records describes the road rather than the camera. 
# There is no defensible way to parse it into one field.
DROPPED_SOURCE_FIELDS = ["startDate"]

CATEGORICAL = ["brand", "operator", "mount_type", "surveillance_zone", "osm_type", "direction_cardinal", "road_ref"]

# Alabama in WGS84, padded. Applied before the spatial join purely for speed: 
# the national export holds ~131,000 records and the county test is the expensive step.
AL_BBOX = (-88.60, 30.10, -84.70, 35.10)

FLOCK_BRAND = "Flock Safety"


def flatten_arrays(
    frame: pd.DataFrame,
    log: common.FixLog,
) -> pd.DataFrame:
    """Convert list-valued cells to semicolon-joined strings.

    Dual-head cameras carry `directions` as a list, e.g. [315, 94]. ArcGIS Online cannot infer a field type for an array and the publish fails
    without a useful message. Joining to "315;94" keeps the information readable in a popup and typeable as text.
    """

    for column in frame.columns:
        if column == "geometry":
            continue

        is_array = frame[column].map(lambda v: isinstance(v, (list, tuple, np.ndarray)))
        if not is_array.any():
            continue

        count = int(is_array.sum())
        frame[column] = frame[column].map(
            lambda v: ";".join(str(x) for x in v)
            if isinstance(v, (list, tuple, np.ndarray)) else v
        )
        log.info(f"flattened {count} array values in {column!r}")

    return frame


def load_cameras(log: common.FixLog) -> gpd.GeoDataFrame:
    """Read the DeFlock export and normalise its fields."""

    if not SURVEILLANCE_RAW.exists():
        raise FileNotFoundError(
            f"Camera export not found:\n{SURVEILLANCE_RAW}\n\nExport the data from https://maps.deflock.org and save it unmodified."
        )

    cameras = gpd.read_file(SURVEILLANCE_RAW)
    log.info(f"read {len(cameras):,} camera records from {SURVEILLANCE_RAW.name}")

    if cameras.crs is None:
        log.warn("export has no declared CRS; assuming EPSG:4326")
        cameras = cameras.set_crs(epsg=4326)
    elif cameras.crs.to_epsg() != 4326:
        cameras = cameras.to_crs(epsg=4326)

    geometry_types = set(cameras.geometry.geom_type)
    if geometry_types != {"Point"}:
        log.warn(f"expected only Point geometry, found {geometry_types}")

    cameras = flatten_arrays(cameras, log)

    drop_now = [c for c in DROPPED_SOURCE_FIELDS if c in cameras.columns]
    if drop_now:
        log.info(f"dropping unparseable source fields: {drop_now}")
        cameras = cameras.drop(columns=drop_now)

    present = {k: v for k, v in FIELD_RENAMES.items() if k in cameras.columns}
    cameras = cameras.rename(columns=present)

    unexpected = [
        c for c in cameras.columns
        if c not in list(FIELD_RENAMES.values()) + ["geometry"]
    ]
    if unexpected:
        log.info(f"dropping unmapped source fields: {unexpected}")
        cameras = cameras.drop(columns=unexpected)

    # direction arrives as a mix of int and float across records.
    if "direction_deg" in cameras.columns:
        cameras["direction_deg"] = pd.to_numeric(
            cameras["direction_deg"], errors="coerce"
        ).round(1)

    # Cardinal directions arrive in mixed case ('W' alongside 'n').
    if "direction_cardinal" in cameras.columns:
        cameras["direction_cardinal"] = (
            cameras["direction_cardinal"].str.upper()
        )

    # AGOL renders nulls as blank cells in a popup, which reads as missing data rather than as unrecorded. An explicit token is clearer.
    for column in CATEGORICAL:
        if column in cameras.columns:
            cameras[column] = (
                cameras[column].fillna("Unrecorded").astype(str)
            )

    if "brand" in cameras.columns:
        cameras["is_flock"] = (
            cameras["brand"] == FLOCK_BRAND
        ).astype("int8")
        brands = cameras["brand"].value_counts()
        log.info(
            f"{int(cameras['is_flock'].sum()):,} of {len(cameras):,} records "
            f"are {FLOCK_BRAND}; {len(brands)} distinct brand values"
        )

    if "osm_timestamp" in cameras.columns:
        parsed = pd.to_datetime(
            cameras["osm_timestamp"], errors="coerce", utc=True
        )
        cameras["osm_updated"] = parsed.dt.strftime("%Y-%m-%d")
        cameras["osm_year"] = parsed.dt.year.astype("Int64")
        newest = parsed.max()
        if pd.notna(newest):
            log.info(f"most recent OSM edit in export: {newest.date()}")

    return cameras.reset_index(drop=True)


def load_alband_counties(log: common.FixLog) -> gpd.GeoDataFrame:
    """Load the canonical county layer and return the 43 in scope."""

    if not COUNTY_LAYER.exists():
        raise FileNotFoundError(f"County layer not found:\n{COUNTY_LAYER}\n\nRun county_layer.py first.")

    counties = gpd.read_file(COUNTY_LAYER)
    counties["county_fips"] = common.pad_fips(counties["county_fips"], 5, log, "county_fips")

    in_scope = counties[counties["in_scope_nal43"].astype(bool)].copy()

    if len(in_scope) != config.EXPECTED_NAL43_COUNT:
        raise ValueError(f"Expected {config.EXPECTED_NAL43_COUNT} in-scope counties, found {len(in_scope)}.")

    keep = ["county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "land_area_sqkm", "geometry"]
    in_scope = in_scope[[c for c in keep if c in in_scope.columns]]

    log.info(f"loaded {len(in_scope)} in-scope counties")
    return in_scope.to_crs(epsg=4326).reset_index(drop=True)


def attach_county(
    cameras: gpd.GeoDataFrame,
    counties: gpd.GeoDataFrame,
    log: common.FixLog,
) -> gpd.GeoDataFrame:
    """Assign each camera to a county; drop everything out of scope.

    This replaces the bounding-box filter. A box around Alabama admits neighbouring states and does not exclude the Gulf Coast and Black Belt
    counties that are outside the project, so a meaningful share of the export sits outside NAL43.
    """

    min_x, min_y, max_x, max_y = AL_BBOX
    before = len(cameras)
    cameras = cameras.cx[min_x:max_x, min_y:max_y].copy()
    log.info(f"bounding-box prefilter: {before:,} -> {len(cameras):,} records (speed only; the county test below defines scope)")

    joined = gpd.sjoin(
        cameras,
        counties[["county_fips", "county_name", "priority_county", "priority_tier", "geometry"]],
        how="left",
        predicate="within",
    )

    joined = joined[~joined.index.duplicated(keep="first")]
    joined = joined.drop(columns=[c for c in joined.columns if c.startswith("index_")])

    outside = int(joined["county_fips"].isna().sum())
    if outside:
        log.info(f"dropped {outside:,} cameras outside the 43 in-scope counties (neighbouring states, Gulf Coast, Black Belt)")

    inside = joined[joined["county_fips"].notna()].copy()

    if inside.empty:
        raise ValueError("No cameras fell inside the in-scope counties. Check the CRS of both inputs before assuming the export is wrong.")

    if "osm_type" in inside.columns:
        ways = int((inside["osm_type"] == "way").sum())
        if ways:
            log.warn(
                f"{ways} in-scope cameras are tagged on OSM ways rather than nodes, contrary to tagging guidance. Geometry is a "
                "representative point and any road_ref value describes the road, not the camera. Retained and flagged via osm_type."
            )

    log.info(f"cameras assigned to in-scope counties: {len(inside):,}")
    return inside.reset_index(drop=True)


def aggregate_to_counties(
    cameras: gpd.GeoDataFrame,
    counties: gpd.GeoDataFrame,
    log: common.FixLog,
) -> gpd.GeoDataFrame:
    """Count cameras per county and attach county geometry.

    Counties with no mapped cameras are retained with a count of zero rather than dropped; an absent county on this layer would read as
    "no data" when the finding is "none mapped."
    """

    frame = pd.DataFrame(cameras.drop(columns="geometry"))

    summary = (
        frame.groupby("county_fips")
        .agg(
            cameras_total=("osm_id", "size"),
            cameras_flock=("is_flock", "sum"),
        )
        .reset_index()
    )
    summary["cameras_total"] = summary["cameras_total"].astype("int64")
    summary["cameras_flock"] = summary["cameras_flock"].astype("int64")

    layer = counties.merge(summary, on="county_fips", how="left", validate="one_to_one")

    empty = layer["cameras_total"].isna()
    if empty.any():
        names = ", ".join(sorted(layer.loc[empty, "county_name"]))
        log.info(f"{int(empty.sum())} counties have no mapped cameras: {names}")

    layer["cameras_total"] = layer["cameras_total"].fillna(0).astype("int64")
    layer["cameras_flock"] = layer["cameras_flock"].fillna(0).astype("int64")

    if "land_area_sqkm" in layer.columns:
        layer["cameras_per_1000_sqkm"] = (layer["cameras_total"] / layer["land_area_sqkm"] * 1000).round(2)
    else:
        log.warn("land_area_sqkm not on the county layer; density not computed")

    log.info(f"county totals: {int(layer['cameras_total'].sum()):,} cameras, max {int(layer['cameras_total'].max())} in one county")

    return layer.reset_index(drop=True)


def clean_for_arcgis(layer: gpd.GeoDataFrame, fields: list[str], expect_point: bool = False) -> gpd.GeoDataFrame:
    """Keep ArcGIS-safe fields, repair geometry, project to WGS 84."""

    missing = [f for f in fields if f not in layer.columns]
    if missing:
        raise ValueError(f"Expected fields are missing: {missing}\nAvailable: {list(layer.columns)}")

    cleaned = layer[fields + ["geometry"]].copy()
    cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    if not expect_point and int((~cleaned.geometry.is_valid).sum()):
        cleaned["geometry"] = cleaned.geometry.make_valid()
        cleaned = cleaned[cleaned.geometry.notna() & ~cleaned.geometry.is_empty].copy()

    cleaned = cleaned.to_crs(epsg=4326)
    cleaned.insert(0, "feature_id", range(1, len(cleaned) + 1))

    return cleaned.reset_index(drop=True)


def export_layers() -> None:
    """Build and write both camera layers."""

    log = common.FixLog("surveillance_layer")

    counties = load_alband_counties(log)
    cameras = load_cameras(log)
    cameras = attach_county(cameras, counties, log)

    county_layer = aggregate_to_counties(cameras, counties, log)

    point_fields = [
        "osm_id", "county_fips", "county_name", "priority_county", "priority_tier", "brand", "is_flock", "operator",
        "mount_type", "surveillance_zone", "direction_deg", "direction_cardinal", "directions_all", "road_ref",
        "osm_updated", "osm_year", "osm_type", "osm_version",
    ]
    point_fields = [f for f in point_fields if f in cameras.columns]

    county_fields = [
        "county_fips", "county_name", "in_scope_nal43", "priority_county", "priority_tier", "cameras_total", "cameras_flock", "cameras_per_1000_sqkm",
    ]
    county_fields = [f for f in county_fields if f in county_layer.columns]

    point_layer = clean_for_arcgis(cameras, point_fields, expect_point=True)
    county_layer = clean_for_arcgis(county_layer, county_fields)

    point_layer = common.stamp_metadata(point_layer, config.SURVEILLANCE_VINTAGE)
    county_layer = common.stamp_metadata(county_layer, config.SURVEILLANCE_VINTAGE)

    ok = True

    if len(county_layer) != config.EXPECTED_NAL43_COUNT:
        log.error(f"expected {config.EXPECTED_NAL43_COUNT} county features, found {len(county_layer)}")
        ok = False

    for name, layer, path, geometry in (
        ("surveillance_points", point_layer, POINTS_OUTPUT, ["Point"]),
        ("surveillance_county", county_layer, COUNTY_OUTPUT,
         ["Polygon", "MultiPolygon"]),
    ):
        if common.validate_layer(
            layer,
            log,
            expect_geometry=geometry,
            fips_field="county_fips",
            required_fields=["county_fips", "county_name"],
        ):
            common.write_geojson(layer, path, log)
        else:
            log.error(f"{name} failed validation; NOT written")
            ok = False

    log.write_report()

    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    export_layers()