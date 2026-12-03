"""Build the Alabama county base-geography layer (all 67 counties).

Polygons, not boundary lines: a LineString layer cannot carry a choropleth, and this layer is the spine every other layer joins to.
Scope is expressed as attributes (in_scope_nal43, priority_county) so one layer serves both the 43-county analysis and the statewide context
map, with a single filename and a single AGOL overwrite path.
"""

import sys
from pathlib import Path

import geopandas as gpd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import common

log = common.FixLog("county_layer")

input_file = config.COUNTY_SHAPEFILE
output_file = config.OUT_COUNTIES

if not input_file.exists():
    raise FileNotFoundError(
        f"County shapefile not found:\n{input_file}\n\n"
        "Confirm the Census shapefile and all sidecar files (.dbf, .shx, .prj, .cpg) are present in data/raw/counties/."
    )

# Load U.S. counties
counties = gpd.read_file(input_file)
log.info(f"loaded {len(counties):,} US counties, CRS {counties.crs}")

# Make sure STATEFP is formatted correctly
counties["STATEFP"] = common.pad_fips(counties["STATEFP"], 2, log, "STATEFP")
counties["GEOID"] = common.pad_fips(counties["GEOID"], 5, log, "GEOID")

# Keep Alabama counties
alabama = counties[counties["STATEFP"] == config.STATE_FIPS].copy()

if len(alabama) != config.EXPECTED_STATE_COUNTY_COUNT:
    raise ValueError(
        f"Expected {config.EXPECTED_STATE_COUNTY_COUNT} Alabama counties, found {len(alabama)}"
    )

# Convert for ArcGIS web maps
alabama = alabama.to_crs(epsg=4326)

# Normalised identity fields. 
# county_fips is the canonical join key across every layer in the project; 
# county_name is stripped of the " County" suffix so it matches the exclusion lists.
alabama["county_fips"] = alabama["GEOID"]
alabama["county_name"] = (alabama["NAME"].astype(str).str.replace(" County", "", regex=False).str.strip())

# ALAND/AWATER are square metres, and there are 18 Alabama counties exceed the int32 ceiling (ex. Baldwin: 4,117,781,416). 
# ArcGIS Online's GeoJSON publisher infers int32 from leading values & then fails to publish with no usable error. 
# Therefore, we made the decision to convert to square kilometres as floats.
alabama["land_area_sqkm"] = (alabama["ALAND"] / 1_000_000).round(3)
alabama["water_area_sqkm"] = (alabama["AWATER"] / 1_000_000).round(3)

# Scope flags. 
# Carrying all 67 counties with attribute-based scope keeps one layer and one overwrite path; AGOL filters the view for analysis vs. statewide context.
alabama["in_scope_nal43"] = ~alabama["county_name"].isin(config.EXCLUDED_COUNTIES)
alabama["priority_county"] = alabama["county_fips"].isin(config.PRIORITY_COUNTY_FIPS)
alabama["priority_tier"] = (alabama["county_fips"].map(config.PRIORITY_COUNTY_TIERS).astype("Float64").fillna(0).astype(int))

n_priority = int(alabama["priority_county"].sum())
if n_priority != config.EXPECTED_PRIORITY_COUNT:
    missing = config.PRIORITY_COUNTY_FIPS - set(alabama["county_fips"])
    raise ValueError(
        f"Expected {config.EXPECTED_PRIORITY_COUNT} priority counties, matched {n_priority}. FIPS not found in the county layer: {sorted(missing)}"
    )
if not alabama.loc[alabama["priority_county"], "in_scope_nal43"].all():
    stray = alabama.loc[alabama["priority_county"] & ~alabama["in_scope_nal43"], "county_name"].tolist()
    raise ValueError(f"Priority counties outside the NAL43 scope: {stray}")

in_scope = int(alabama["in_scope_nal43"].sum())
if in_scope != config.EXPECTED_NAL43_COUNT:
    raise ValueError(
        f"Expected {config.EXPECTED_NAL43_COUNT} in-scope counties, found {in_scope}. Counties flagged in scope: "
        f"{sorted(alabama.loc[alabama['in_scope_nal43'], 'county_name'])}"
    )
log.info(f"in scope: {in_scope} | priority: {int(alabama['priority_county'].sum())}")

# Land and water area in square kilometres (converted from the Census ALAND/AWATER square-metre fields above). 
# Retained as denominators for per-area normalization; Alabama's reservoir surface is large enough that land-area-only density is the meaningful measure.
alabama = alabama[[
    "county_fips", "county_name", "STATEFP", "COUNTYFP", "GEOID", "NAME", "NAMELSAD", "land_area_sqkm", "water_area_sqkm", 
    "in_scope_nal43", "priority_county", "priority_tier", "geometry",
]].copy()

# Remove empty or invalid geometry
alabama = alabama[alabama.geometry.notna() & ~alabama.geometry.is_empty].copy()

invalid = int((~alabama.geometry.is_valid).sum())
if invalid:
    alabama["geometry"] = alabama.geometry.make_valid()
    log.fix(f"repaired {invalid} invalid geometr(ies)")

alabama.insert(0, "feature_id", range(1, len(alabama) + 1))
alabama = common.stamp_metadata(alabama, config.CENSUS_CB_VINTAGE)
alabama = alabama.reset_index(drop=True)


# NEW SAVE
ok = common.validate_layer(
    alabama,
    log,
    expect_geometry=["Polygon", "MultiPolygon"],
    fips_field="county_fips",
    required_fields=["county_fips", "county_name", "in_scope_nal43"],
)

if ok:
    common.write_geojson(alabama, output_file, log)
else:
    log.error("validation failed; layer NOT written")

log.write_report()

if not ok:
    raise SystemExit(1)