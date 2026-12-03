"""Compute the flagship gap fields and the access profile classification.

Runs LAST: county_layer -> fcc_broadband_layers -> ookla_layer -> census_layer -> gap_fields. 
Reads the three county-level layers, computes both gaps and the access profile, and rewrites the fixed broadband layer with everything appended. 
Also attaches the cellular-only rate to the mobile layer and the adoption gaps to the census layer.

WHY THIS IS A SEPARATE SCRIPT. Both gaps span independent sources, so they belong to no single source's script. 
 Keeping it separate also makes re-running quick & easy: it touches no raw data and finishes in seconds, 
 so either gap can be recomputed whenever an input changes. 
 The operation is 'idempotent', meaning prior output columns are dropped and recomputed, so running twice is safe.

THE TWO GAPS MEASURE DIFFERENT FAILURES.

  gap_100_20     = advertised availability minus measured performance.
                   Infrastructure: service is reported but does not deliver.

  adopt_gap_25_3 = advertised availability minus wireline subscription.
                   Affordability: service is deliverable but not bought.

WHY THE ADOPTION GAP USES terr_pct_25_3. ACS records whether a household subscribes to wireline service at ANY speed; 
 FCC records availability AT a speed threshold. Differencing subscription-at-any-speed against
 availability-at-100/20 produces false negatives in low-availability counties where households hold sub-100/20 DSL. 
 The 25/3 tier makes it like-for-like. adopt_gap_100_20 is retained because 100/20 is the policy-relevant threshold, but it is not an adoption rate.

WHY THE ACCESS PROFILE HAS AN ABSOLUTE FLOOR. Classifying on the two gaps alone (a median split in each direction) puts the worst-served counties
 in the best class, because both gap metrics approach zero where availability is lowest: there is little advertised service to fall short of
 and little to leave unbought. Tested on this data, a pure median split placed Cleburne, Randolph, Cherokee, Pickens and Bibb in "Connected".
 AVAILABILITY_FLOOR is therefore evaluated first and overrides both gaps: a county where a quarter of units cannot get 100/20 has an availability
 problem whatever its gaps say.

The classification is a policy-response typology, not a ranking. The point is that infrastructure money and subsidy money fix different quadrants, and
that a county can be well-served on one axis while failing on the other; that's why "Connected" contains Madison alongside several peers rather
than standing as an anomaly to explain away.
"""

import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import common

FIXED_LAYER = config.OUT_FIXED
MOBILE_LAYER = config.OUT_MOBILE
OOKLA_LAYER = config.OUT_OOKLA_COUNTY
CENSUS_LAYER = config.OUT_CENSUS

# Below this share of residential units with terrestrial 100/20 availability, a county is classified on availability regardless of either gap.
AVAILABILITY_FLOOR = 75.0

OOKLA_CARRY = [
    "ookla_pct_dev_100_20", "ookla_pct_tiles_100_20", "ookla_avg_d_mbps", "ookla_avg_u_mbps", "ookla_tests", "ookla_confidence",
]

CENSUS_CARRY = [
    "acs_pct_wireline", "acs_pct_cell_only", "acs_pct_no_internet", "acs_income_gradient", "acs_reliability",
]

DERIVED = [
    "gap_100_20", "gap_100_20_tile", "adopt_gap_25_3", "adopt_gap_100_20", "access_profile", "evidence_confidence",
]

CENSUS_ADOPT_FIELDS = [
    "terr_pct_25_3", "terr_pct_100_20", "adopt_gap_25_3", "adopt_gap_100_20",
]


def load(path: Path, label: str, log: common.FixLog) -> gpd.GeoDataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"{label} layer not found:\n{path}\n\nRun the pipeline in order: county_layer, fcc_broadband_layers, ookla_layer, census_layer, then this script."
        )

    layer = gpd.read_file(path)
    layer["county_fips"] = common.pad_fips(layer["county_fips"], 5, log, f"{label}.county_fips")
    log.info(f"loaded {len(layer)} features from {path.name}")
    return layer


def check_vintages(layers: dict, log: common.FixLog) -> None:
    """Warn if the inputs describe different points in time.

    Not an error: Ookla labels each quarter by its start date while FCC and ACS use period end, so a spread of up to a quarter is expected and
    documented. A spread of years is not, and would mean a gap field is subtracting based off two different moments.
    """

    vintages = {
        name: layer["data_vintage"].iloc[0]
        for name, layer in layers.items()
        if "data_vintage" in layer.columns
    }

    years = {str(v)[:4] for v in vintages.values()}
    if len(years) > 1:
        log.warn(
            f"input layers span multiple years: {vintages}. Both gap fields derive sources from different moments;" 
            "either realign the inputs or state the mismatch as a limitation."
        )
    else:
        log.info(f"input vintages: {vintages}")


def add_adoption_gap_to_census(census, fixed, log: common.FixLog):
    """Carry FCC availability and the adoption gaps onto the census layer.

    The affordability map renders from the census layer, so that layer needs the availability tiers its subscription rate is differenced against.
    Values are identical to the fixed layer's by construction; duplicating them here lets the census layer stand alone in a map without a join.

    Idempotent: prior output columns are dropped + recomputed. Negative values are reported once in compute(), against the fixed layer.
    """
    census = census.copy()
    census = census.drop(columns=[c for c in CENSUS_ADOPT_FIELDS if c in census.columns])

    n_before = len(census)
    census = census.merge(
        fixed[["county_fips", "terr_pct_25_3", "terr_pct_100_20"]],
        on="county_fips", how="left", validate="one_to_one",
    )
    if len(census) != n_before:
        raise ValueError(f"census row count changed on merge: {n_before} -> {len(census)}")

    unmatched = census[census["terr_pct_25_3"].isna()]
    if not unmatched.empty:
        rows = unmatched[["county_fips", "county_name"]].to_string(index=False)
        raise ValueError(f"{len(unmatched)} census counties have no FCC availability value:\n{rows}")

    census["adopt_gap_25_3"] = (census["terr_pct_25_3"] - census["acs_pct_wireline"]).round(2)

    census["adopt_gap_100_20"] = (census["terr_pct_100_20"] - census["acs_pct_wireline"]).round(2)

    log.info(
        f"census adoption gap {census['adopt_gap_25_3'].min():.2f} to {census['adopt_gap_25_3'].max():.2f}, median {census['adopt_gap_25_3'].median():.2f}"
    )

    return census


def compute() -> None:
    log = common.FixLog("gap_fields")

    fixed = load(FIXED_LAYER, "fixed", log)
    ookla = load(OOKLA_LAYER, "ookla_county", log)
    census = load(CENSUS_LAYER, "census", log)

    check_vintages({"fcc": fixed, "ookla": ookla, "acs": census}, log)

    if len(fixed) != config.EXPECTED_NAL43_COUNT:
        raise ValueError(f"Expected {config.EXPECTED_NAL43_COUNT} fixed features, found {len(fixed)}.")

    stale = [c for c in OOKLA_CARRY + CENSUS_CARRY + DERIVED if c in fixed.columns]
    if stale:
        log.info(f"dropping {len(stale)} fields from a previous run")
        fixed = fixed.drop(columns=stale)

    for label, source, wanted in (
        ("Ookla", ookla, OOKLA_CARRY),
        ("Census", census, CENSUS_CARRY),
    ):
        missing = [c for c in wanted if c not in source.columns]
        if missing:
            raise ValueError(f"{label} layer is missing expected fields: {missing}\nAvailable: {list(source.columns)}")

    merged = (
        fixed
        .merge(
            ookla[["county_fips"] + OOKLA_CARRY],
            on="county_fips", how="left", validate="one_to_one",
        )
        .merge(
            census[["county_fips"] + CENSUS_CARRY],
            on="county_fips", how="left", validate="one_to_one",
        )
    )

    for label, probe in (
        ("Ookla", "ookla_pct_dev_100_20"),
        ("Census", "acs_pct_wireline"),
    ):
        unmatched = merged[merged[probe].isna()]
        if not unmatched.empty:
            rows = unmatched[["county_fips", "county_name"]].to_string(
                index=False
            )
            raise ValueError(
                f"{len(unmatched)} counties have no {label} value:\n{rows}"
            )

    # --- Infrastructure: advertised minus delivered ------------------------------------------------
    # Device-weighted is primary. FCC availability is a share of residential UNITS, so the comparable Ookla quantity weights tiles by 
    # observed devices rather than treating every 610 m square alike.
    merged["gap_100_20"] = (merged["terr_pct_100_20"] - merged["ookla_pct_dev_100_20"]).round(2)

    # Area-weighted robustness check. Divergence from the above means measurement is concentrated in one part of the county.
    merged["gap_100_20_tile"] = (merged["terr_pct_100_20"] - merged["ookla_pct_tiles_100_20"]).round(2)

    # --- Affordability: available minus subscribed -------------------------------------------------
    merged["adopt_gap_25_3"] = (merged["terr_pct_25_3"] - merged["acs_pct_wireline"]).round(2)

    merged["adopt_gap_100_20"] = (merged["terr_pct_100_20"] - merged["acs_pct_wireline"]).round(2)

    # --- Access profile ----------------------------------------------------------------------------
    # Thresholds are the observed medians, computed at run time so the classification tracks the data rather than a hard-coded constant 
    # that would silently misclassify everything after a vintage change.
    infra_median = float(merged["gap_100_20"].median())
    adopt_median = float(merged["adopt_gap_25_3"].median())

    high_infra = merged["gap_100_20"] >= infra_median
    high_adopt = merged["adopt_gap_25_3"] >= adopt_median

    merged["access_profile"] = np.select(
        [merged["terr_pct_100_20"] < AVAILABILITY_FLOOR, high_infra & high_adopt, high_infra, high_adopt],
        ["Availability deficit", "Dual burden", "Delivery shortfall", "Adoption shortfall"],
        default="Connected",
    )

    # Weakest link across the two measured sources. 
    # A county classified off thin Ookla coverage and a wide ACS margin should not read as equally certain as one built on tens of thousands of tests.
    rank = {"Low": 0, "Moderate": 1, "High": 2}
    inverse = {v: k for k, v in rank.items()}
    merged["evidence_confidence"] = [
        inverse[min(rank[o], rank[a])]
        for o, a in zip(merged["ookla_confidence"], merged["acs_reliability"])
    ]

    # --- Reporting ---------------------------------------------------------------------------------
    log.info(
        f"infrastructure gap {merged['gap_100_20'].min():.2f} to {merged['gap_100_20'].max():.2f}, median {infra_median:.2f}"
    )
    log.info(
        f"adoption gap {merged['adopt_gap_25_3'].min():.2f} to {merged['adopt_gap_25_3'].max():.2f}, median {adopt_median:.2f}"
    )

    for field, label in (
        ("gap_100_20", "infrastructure"),
        ("adopt_gap_25_3", "adoption"),
    ):
        negative = merged[merged[field] < 0]
        if not negative.empty:
            names = ", ".join(sorted(negative["county_name"]))
            log.warn(
                f"{len(negative)} counties have a negative {label} gap ({names})." 
                "Most often this is low availability, where the measured and subscribed populations are least representative; " 
                "a near-zero value in a mid-availability county is simply agreement between sources. " 
                "Check the magnitude before reporting. The gap is a floor, not an estimate."
            )

    log.info(f"access profile: {merged['access_profile'].value_counts().to_dict()}")

    correlation = merged["terr_pct_100_20"].corr(
        merged["ookla_pct_dev_100_20"]
    )
    log.info(
        f"advertised vs measured correlation r = {correlation:.3f} (independent validation of the terrestrial correction)"
    )
    if correlation < 0.5:
        log.warn(
            f"correlation of {correlation:.3f} is far below the expected ~0.83; check that the inputs share a vintage."
        )

    log.info(
        f"evidence confidence: {merged['evidence_confidence'].value_counts().to_dict()}"
    )

    merged = common.stamp_metadata(merged, config.FCC_VINTAGE)

    valid = common.validate_layer(
        merged,
        log,
        expect_geometry=["Polygon", "MultiPolygon"],
        fips_field="county_fips",
        required_fields=[
            "county_fips", "county_name", "gap_100_20",
            "adopt_gap_25_3", "access_profile",
        ],
    )

    if not valid:
        log.error("gap-augmented fixed layer failed validation; NOT written")
        log.write_report()
        raise SystemExit(1)

    common.write_geojson(merged, FIXED_LAYER, log)

    # --- Mobile: cellular-only households --------------------------------
    # FCC mobile measures coverage over LAND AREA and ACS measures HOUSEHOLD subscription, so these cannot be reasonably compared to infer a gap. 
    # The cellular-only rate is attached as a descriptive companion instead: households whose only home internet is a phone, set beside where
    # mobile signal reaches. Spatial coincidence, not a derived metric.
    mobile = load(MOBILE_LAYER, "mobile", log)
    mobile = mobile.drop(columns=[c for c in ["acs_pct_cell_only"] if c in mobile.columns])
    mobile = mobile.merge(
        census[["county_fips", "acs_pct_cell_only"]],
        on="county_fips", how="left", validate="one_to_one",
    )

    if mobile["acs_pct_cell_only"].isna().any():
        raise ValueError("Some mobile counties have no ACS cellular-only value.")

    mobile = common.stamp_metadata(mobile, config.FCC_VINTAGE)

    if common.validate_layer(
        mobile,
        log,
        expect_geometry=["Polygon", "MultiPolygon"],
        fips_field="county_fips",
        required_fields=["county_fips", "county_name", "acs_pct_cell_only"],
    ):
        common.write_geojson(mobile, MOBILE_LAYER, log)
    else:
        log.error("mobile layer failed validation; NOT written")

        # --- Census: adoption gap on the affordability layer -------------------
    census_out = add_adoption_gap_to_census(census, fixed, log)
    census_out = common.stamp_metadata(
        census_out, census["data_vintage"].iloc[0]
    )

    if common.validate_layer(
        census_out,
        log,
        expect_geometry=["Polygon", "MultiPolygon"],
        fips_field="county_fips",
        required_fields=["county_fips", "county_name", "acs_pct_wireline", "adopt_gap_25_3"],
    ):
        common.write_geojson(census_out, CENSUS_LAYER, log)
    else:
        log.error("census layer failed validation; NOT written")

    log.write_report()





if __name__ == "__main__":
    compute()