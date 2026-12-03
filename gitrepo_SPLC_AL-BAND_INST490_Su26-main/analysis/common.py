"""Shared helper functions: coercion, metadata stamping, & safe GeoJSON writing.

Design: coerce first, then validate. Anything mechanically fixable (zero-padding FIPS, flattening list values, normalising nulls) is
repaired automatically and recorded in a FixLog. The validator then only fires on problems that logic cannot safely resolve, and reports
field name, offending value, and feature index so a future user can troubleshoot without reading an entire stack trace 
(yes I know I'm awesome, you're welcome).
"""

from __future__ import annotations

import datetime as _dt
import json
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402


# -----------------------------------------------------------------------------------------------------------------------------------------------------
# Fix logging
# -----------------------------------------------------------------------------------------------------------------------------------------------------

class FixLog:
    """Collects auto-fixes, warnings, and errors for one layer build."""

    def __init__(self, layer_name: str) -> None:
        self.layer = layer_name
        self.fixes: list[str] = []
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def fix(self, message: str) -> None:
        self.fixes.append(message)
        print(f"  [FIX]   {message}")

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"  [WARN]  {message}")

    def error(self, message: str) -> None:
        self.errors.append(message)
        print(f"  [ERROR] {message}")

    def info(self, message: str) -> None:
        print(f"  [INFO]  {message}")

    def write_report(self) -> Path:
        config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d")
        path = config.REPORTS_DIR / f"{self.layer}_validation_{stamp}.md"

        lines = [
            f"# Validation report: {self.layer}",
            "",
            f"Generated: {_dt.datetime.now(_dt.timezone.utc).isoformat()}",
            "",
            f"- Auto-fixes applied: {len(self.fixes)}",
            f"- Warnings: {len(self.warnings)}",
            f"- Errors: {len(self.errors)}",
            "",
        ]
        for title, items in (
            ("Auto-fixes applied", self.fixes),
            ("Warnings", self.warnings),
            ("Errors", self.errors),
        ):
            lines.append(f"## {title}")
            lines.extend(f"- {i}" for i in items) if items else lines.append("_None._")
            lines.append("")

        path.write_text("\n".join(lines), encoding="utf-8")
        print(f"  Validation report: {path}")
        return path


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Coercion
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def pad_fips(series: pd.Series, width: int, log: FixLog | None = None, field: str = "fips") -> pd.Series:
    """Coerce an identifier to a zero-padded fixed-width string.

    Handles ints (1001), floats read from Excel (1001.0), and strings with stray whitespace. 
    This is the single most common join-key defect in the pipeline: an integer FIPS of 1001 will never match a string FIPS of "01001".
    NOTE: We noticed that AGOL specifically has a problem with undoing this on publishing of feature layers, removing zero-padding
    & changing them back to ints. We never fully resolved that issue, so keep an eye out for that. 
    """
    
    before = series.copy()
    out = (
        series.astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
        .str.zfill(width)
        .str[:width]
    )
    overlong = before.astype(str).str.strip().str.len() > width
    if log is not None and overlong.any():
        log.warn(f"{field}: {int(overlong.sum())} value(s) longer than {width} chars were truncated")
    if log is not None:
        changed = int((before.astype(str).str.strip() != out).sum())
        if changed:
            log.fix(f"{field}: zero-padded {changed} value(s) to {width} chars (e.g. {before.iloc[0]!r} -> {out.iloc[0]!r})")
    return out


def flatten_list_columns(df: pd.DataFrame, log: FixLog) -> pd.DataFrame:
    """Convert list/dict-valued cells to delimited strings.

    ArcGIS Online cannot type an array-valued property; publishing either drops the field silently or fails outright.
    """
    for col in df.columns:
        if col == "geometry":
            continue
        mask = df[col].apply(lambda v: isinstance(v, (list, dict, tuple)))
        if mask.any():
            df[col] = df[col].apply(
                lambda v: "; ".join(map(str, v))
                if isinstance(v, (list, tuple))
                else (json.dumps(v) if isinstance(v, dict) else v)
            )
            log.fix(f"{col}: flattened {int(mask.sum())} list/dict value(s) to strings")
    return df


def normalise_nulls(df: pd.DataFrame, log: FixLog) -> pd.DataFrame:
    """Normalise placeholder null strings to real nulls."""
    placeholders = {"", "NULL", "null", "NaN", "nan", "None", "N/A", "n/a", "-"}
    for col in df.columns:
        if col == "geometry" or df[col].dtype.kind not in {"O", "U", "S"}:
            continue
        mask = df[col].isin(placeholders)
        if mask.any():
            df.loc[mask, col] = None
            log.fix(f"{col}: normalised {int(mask.sum())} placeholder null(s)")
    return df


# ---------------------------------------------------------------------------------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------------------------------------------------------------------------------

def stamp_metadata(gdf: gpd.GeoDataFrame, vintage: str) -> gpd.GeoDataFrame:
    """Attach vintage and generation time to every feature.

    Filenames are permanent (AGOL overwrite matches on name), so the time dimension has to travel inside the data. 
    These two fields are what make future time-series comparison possible.
    Again, yes I'm awesome, and you're very welcome :)
    """
    gdf = gdf.copy()
    gdf["data_vintage"] = vintage
    gdf["generated_utc"] = _dt.datetime.now(_dt.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return gdf


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def validate_layer(gdf: gpd.GeoDataFrame, log: FixLog, *,
                   expect_geometry: str | list[str] | None = None,
                   fips_field: str | None = None,
                   fips_width: int = 5,
                   required_fields: list[str] | None = None) -> bool:
    """Run tiered checks. Returns False if any ERROR-level check fails."""

    if gdf.crs is None:
        log.error("CRS is undefined; expected EPSG:4326")
    elif gdf.crs.to_string() not in {"EPSG:4326", config.OUTPUT_CRS}:
        log.error(f"CRS is {gdf.crs.to_string()}; expected {config.OUTPUT_CRS}")

    if expect_geometry is not None:
        allowed = {expect_geometry} if isinstance(expect_geometry, str) else set(expect_geometry)
        found = set(gdf.geometry.geom_type.dropna().unique())
        if not found <= allowed:
            log.error(f"geometry types {sorted(found - allowed)} not in {sorted(allowed)}")

    empty = int((gdf.geometry.isna() | gdf.geometry.is_empty).sum())
    if empty:
        log.error(f"{empty} feature(s) have null or empty geometry")

    if fips_field and fips_field in gdf.columns:
        bad = gdf[~gdf[fips_field].astype(str).str.fullmatch(rf"\d{{{fips_width}}}")]
        for idx, row in bad.head(10).iterrows():
            log.error(f"{fips_field}: feature {idx} has {row[fips_field]!r} (expected {fips_width}-digit zero-padded string)")
        if len(bad) > 10:
            log.error(f"{fips_field}: {len(bad) - 10} further malformed value(s)")

    for col in gdf.columns:
        if col == "geometry":
            continue
        if gdf[col].apply(lambda v: isinstance(v, (list, dict, tuple))).any():
            log.error(f"{col}: contains list/dict values; ArcGIS cannot type this field")

    for field in (required_fields or []):
        if field not in gdf.columns:
            log.error(f"required field {field!r} is missing")
        else:
            null_pct = 100 * gdf[field].isna().mean()
            if null_pct > 20:
                log.warn(f"{field}: {null_pct:.1f}% null")

    for col in gdf.columns:
        if col == "geometry":
            continue
        if gdf[col].isna().all():
            log.warn(f"{col}: entirely null")
        elif gdf[col].nunique(dropna=True) == 1:
            log.info(f"{col}: single distinct value ({gdf[col].dropna().iloc[0]!r})")

    return not log.errors


# ----------------------------------------------------------------------------------------------------------------------------------------------------
# Output
# ----------------------------------------------------------------------------------------------------------------------------------------------------

def write_geojson(gdf: gpd.GeoDataFrame, path: Path, log: FixLog, *, archive: bool = True) -> None:
    """Write GeoJSON to its permanent filename & archive a dated copy."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()  # GeoJSON driver appends rather than replaces
    gdf.to_file(path, driver="GeoJSON")

    size_mb = path.stat().st_size / 1048576
    log.info(f"wrote {len(gdf):,} features to {path.name} ({size_mb:.2f} MB)")
    if size_mb > config.AGOL_BROWSER_UPLOAD_LIMIT_MB:
        log.warn(f"{path.name} is {size_mb:.2f} MB, over the {config.AGOL_BROWSER_UPLOAD_LIMIT_MB} MB AGOL browser upload ceiling; overwrite will require ArcGIS Pro")

    if archive:
        config.DATA_ARCHIVE.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d")
        dated = config.DATA_ARCHIVE / f"{path.stem}_{stamp}{path.suffix}"
        shutil.copy2(path, dated)
        log.info(f"archived copy: {dated.name}")