# Validation report: precinct_layer

Generated: 2026-08-18T00:20:58.410540+00:00

- Auto-fixes applied: 3
- Warnings: 4
- Errors: 0

## Auto-fixes applied
- FIPS_5: zero-padded 2683 value(s) to 5 chars (e.g. np.int64(1001) -> '01001')
- COUNTYFP: zero-padded 2041 value(s) to 3 chars (e.g. np.int64(1) -> '001')
- dropped entirely-null column(s): ['NOTES']

## Warnings
- 760 of 2,683 records (28.3%) are low-confidence or unmatched; filter on MATCH_CONFIDENCE before interpreting
- 926 of 2,683 in-scope records (34.5%) have missing or out-of-range coordinates and are absent from the map layer; they remain in the Excel export
- largest coordinate losses by county: {'Jefferson': 64, 'Lamar': 50, 'Dekalb': 43, 'Walker': 42, 'Madison': 39, 'Chilton': 36, 'Franklin': 32, 'Tallapoosa': 31, 'Elmore': 27, 'Coffee': 26}
- 2 in-scope counties have NO mappable precinct points: Chilton (01021), Lamar (01075)

## Errors
_None._
