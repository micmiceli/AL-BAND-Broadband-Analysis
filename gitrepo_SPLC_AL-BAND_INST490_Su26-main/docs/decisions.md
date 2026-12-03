# AL-BAND Methodology & Data Decisions

Analytical, data-sourcing, and processing decisions for the Summer 2026 AL-BAND
project (SPLC / INST490 iConsultancy, Section WB13). Each entry records what was
decided, why, and what it constrains.

Entries are appended, not rewritten. A superseded decision is marked as such
rather than deleted, so the reasoning trail survives — including the reasoning
that turned out to be wrong.

**Every figure in this document was recomputed against the December 2024 data
vintage and verified directly against the published GeoJSON layers on
2026-08-23.** Figures from earlier drafts computed at the December 2025 vintage
are superseded; where the difference is material, both are shown.

Last updated: 2026-08-23

---

## 1. Study area

### 1.1 The 43 counties are a partition, not a selection

Alabama's 67 counties are divided across three iConsultancy terms with no overlap
and no gaps. AL-BAND (Summer 2026) holds the 43 counties remaining after the two
earlier teams' areas are removed:

- **BB-BAND (Black Belt, 17):** Barbour, Bullock, Butler, Choctaw, Crenshaw,
  Dallas, Greene, Hale, Lowndes, Macon, Marengo, Montgomery, Perry, Pike,
  Russell, Sumter, Wilcox
- **GC-BAND (Gulf Coast, 7):** Baldwin, Clarke, Conecuh, Escambia, Mobile,
  Monroe, Washington

17 + 7 + 43 = 67. Scope is defined by *exclusion* in `config.EXCLUDED_COUNTIES`
rather than by an enumerated inclusion list, so the arithmetic is self-checking:
`county_layer.py` raises if the in-scope count is not exactly 43.

A future team rescoping the project — for example to Florida in a later term —
changes that one list and reruns. Every downstream layer derives its scope from
the county layer, so nothing else needs to be touched.

### 1.2 All 67 counties ship in one layer, with scope as an attribute

`alband_counties_al67.geojson` contains every Alabama county. Scope is expressed
as the boolean field `in_scope_nal43` (43 true, 24 false).

Rationale: one file means one permanent filename and one AGOL overwrite path.
ArcGIS filters the view for analysis (43) versus statewide context (67) without
a second item to maintain. The 24 out-of-scope counties render as muted context
so a reader can see what the study area sits inside.

### 1.3 Priority counties, SPLC-designated, three tiers

Eight of the 43, carried as `priority_county` (boolean) and `priority_tier`
(integer, 0 = not priority):

| Tier | Counties |
|------|----------|
| 1 | Calhoun (01015), Talladega (01121) |
| 2 | Tuscaloosa (01125) |
| 3 | Chambers (01017), Etowah (01055), Jefferson (01073), Madison (01089), Shelby (01117) |

The tier field exists so AGOL can style graduated emphasis; the boolean exists
for simple definition queries. `county_layer.py` raises if any priority FIPS
fails to match a county or falls outside the NAL43 scope.

### 1.4 The priority list tracks people, not terrain — and this vindicates it

**Finding, and a correction to an earlier reading.** An earlier draft of this
document reported that priority counties were statistically indistinguishable
from the rest on gap severity and implied SPLC's list was driven by
non-infrastructure factors. At the 2024 vintage the picture is sharper and more
favourable to the client.

Mean infrastructure gap is 21.64 points for priority counties against 19.22 for
the rest — a real but modest difference. The meaningful pattern is elsewhere:

- **No priority county appears in the top ten by *percent* unserved.**
- **Three appear in the top ten by *magnitude*** of unserved residential units:
  Jefferson (18,778), Tuscaloosa (12,073), Shelby.
- **No priority county falls in the Availability deficit class.** They
  distribute as four Connected, three Dual burden, one Delivery shortfall.

The percentage map tracks terrain; the magnitude map tracks people. SPLC's
priorities align with the latter. This is a finding *for* the client's existing
judgement, not against it, and it should be presented that way.

Practical consequence for the map: priority styling and gap styling must remain
visually distinct, or a reader will infer a correlation that the percentage
measure does not support.

---

## 2. FCC BDC technology tiers — the satellite correction

### 2.1 "Any Technology" is analytically unusable

**This is the single most consequential correction made to the pipeline.**

The original `fcc_broadband_layers.py` filtered on `technology == "Any
Technology"`. That FCC category includes GSO and NGSO satellite (Viasat,
HughesNet, Starlink), which is advertised as available across essentially the
entire country. The result, verified in the published layer:

| Field | Range across 43 counties |
|-------|--------------------------|
| `any_pct_100_20` | 99.98 – 100.00, median 100.00 |
| `terr_pct_100_20` | **35.27 – 99.97, median 89.81** |

Under "Any Technology" every threshold below gigabit is effectively a constant.
A gap field computed against a constant is not a gap field — it is the other
variable wearing a costume.

This is not an allegation of falsification. Providers report what they are
required to report, and satellite genuinely is purchasable nearly everywhere.
The defect is in the default filter and in the reporting incentives it creates,
and it must always be framed that way.

### 2.2 Three tiers are emitted, plus a satellite diagnostic

| Prefix | FCC `technology` value | Role |
|--------|------------------------|------|
| `any_` | `Any Technology` | Documents the inflated figure; **not for analysis** |
| `terr_` | `Any Terrestrial` | **Analysis baseline — use this** |
| `rel_` | `All Wired and Licensed Fixed Wireless` | BEAD "reliable broadband" definition |
| `sat_` | `All Satellite` | Diagnostic input only |

These categories are **hierarchical and overlapping and must never be summed.**

Derived: `sat_inflation_<tier> = any_pct_<tier> − terr_pct_<tier>` — the share of
a county's reported availability that exists only because a satellite dish can
theoretically be pointed at the sky.

| Tier | Range | Median |
|---|---|---|
| `sat_inflation_0_2_0_2` | 0.02 – 37.34 | 4.28 |
| `sat_inflation_10_1` | 0.03 – 47.07 | 5.89 |
| `sat_inflation_25_3` | 0.03 – 56.62 | 7.63 |
| `sat_inflation_100_20` | **0.03 – 64.73** | **10.19** |

Worst affected at 100/20: Randolph (64.73), Bibb (60.08), Clay (59.35),
Cherokee (54.61), Pickens (52.30).

**Interpretation caveat that must travel with this field.** Because
`any_pct_100_20` is pinned at 99.98–100.00, `sat_inflation_100_20` is
arithmetically almost identical to the unserved rate (`100 − terr_pct_100_20`).
The same five counties top both rankings in the same order. This does not weaken
the finding — the near-identity *is* the finding — but the two fields are not
independent evidence and must not be presented as mutual corroboration.

### 2.3 The correction validates against an independent source

After switching to `Any Terrestrial`, correlation between `terr_pct_100_20` and
Ookla's device-weighted measured share is **r = 0.829**.

Two unrelated sources — one self-reported by carriers, one crowdsourced from
consumer speed tests — agreeing at that level is strong evidence that both are
measuring something real. Under `Any Technology` this correlation was
structurally impossible, because one variable had no variance.

`gap_fields.py` logs this correlation on every run and warns if it falls below
0.5, which is the cheapest available check that a future vintage has not been
mis-filtered.

**Superseded:** an earlier draft reported r = 0.854. That figure was computed at
the December 2025 FCC vintage against Q4 2025 Ookla. 0.829 is the current,
correct value. Any deliverable quoting 0.854 is quoting stale data.

### 2.4 BEAD's stricter definition changes more than we first thought

**This entry supersedes an earlier one that reached the opposite conclusion.**

The earlier draft reported that `rel_` differed from `terr_` in only three
counties by at most 1.19 points, and recorded this as a clean negative finding —
that applying BEAD's stricter test does not change the picture. **At the 2024
vintage that is wrong.**

| County | `terr_pct_100_20` | `rel_pct_100_20` | Difference |
|---|---|---|---|
| **Cleburne** | 53.48 | **23.48** | **30.00** |
| Cherokee | — | — | 7.32 |
| Randolph | — | — | 2.71 |
| Geneva | — | — | 0.23 |
| Etowah | — | — | 0.02 |

Thirty points of Cleburne's terrestrial availability comes from **unlicensed**
fixed wireless, which BEAD does not count as reliable broadband. Under the
funding programme's own definition, Cleburne is not a 53%-served county — it is a
23%-served county, and its BEAD-eligible unserved population is roughly double
what the terrestrial baseline implies.

This is directly actionable for a policy audience arguing about BEAD allocation,
and it is the reason `rel_*` is retained as a full tier rather than dropped.
Cherokee's 7.32-point gap is smaller but non-trivial and warrants the same
treatment.

Cleburne is also the widest infrastructure gap in the study area (48.93 points)
and sits in the Availability deficit class. Three independent measures agree it
is the most under-served county in Northern Alabama.

### 2.5 Fixed and mobile remain separate layers

The FCC publishes them as separate summary files with disjoint schemas — mobile
has no `technology` column at all, and uses `total_area` where fixed uses
`residential_units`. Forcing them into one layer would produce a table half
populated with nulls.

The consequence is that **mobile coverage and fixed availability are not
comparable quantities.** Mobile is measured over land area; fixed is measured
over residential units. No gap field is computed between them, and none should
be. The mobile layer instead carries `acs_pct_cell_only` as a descriptive
companion: where mobile signal reaches, set beside how many households rely on a
phone as their only home internet.

### 2.6 Flat and retired fields

Fields carrying one or two distinct values across all 43 counties are dropped at
export (`DEAD_FIELDS` in `fcc_broadband_layers.py`) because they cannot drive a
choropleth or a filter and they crowd the popup.

Two exceptions are retained deliberately: `any_pct_100_20` and `sat_pct_100_20`
are equally flat, and their flatness *at Alabama's statutory threshold* is the
satellite-overreporting finding itself. They are the evidentiary columns behind
`sat_inflation_100_20`.

`mobile_3g_outdoor_pct` and `mobile_3g_vehicle_pct` are dropped entirely. Both
read 0.00 in every county because 3G was decommissioned by every national carrier
before this data vintage. Retaining them would invite a reader to mistake a
retired technology for absent coverage.

---

## 3. The three-axis analytical stack

| Axis | Source | What it measures | Question answered |
|-------|--------|------------------|---|
| Advertised availability | FCC BDC | What providers say is purchasable | Is it offered? |
| Measured performance | Ookla | What speeds are actually observed | Is it actually fast? |
| Adoption | Census ACS | What households actually subscribe to | Do people buy it? |

Conflating any two of these produces a wrong answer. The entire analytical value
of the project is in keeping them apart and then differencing them deliberately.

### 3.1 The same defect appears in two federal data products

This is the strongest result in the project and it should lead any presentation
of the methodology.

The FCC's headline availability figure is inflated toward 100% by counting
satellite. The Census Bureau's headline subscription figure is inflated toward
100% by counting cellular data plans. **Two independent federal data products,
two different technologies inflating two headline numbers, both corrected by the
same reasoning: remove the technology that does not belong in the denominator.**

| | Uncorrected | Corrected | Median inflation |
|---|---|---|---|
| FCC availability at 100/20 | `any_pct_100_20`, 99.98–100.00 | `terr_pct_100_20`, 35.27–99.97 | 10.19 pts |
| ACS subscription | `acs_pct_bband_any`, 71.96–94.68 | `acs_pct_wireline`, 37.73–82.28 | 23.65 pts |

`acs_cell_inflation` runs 11.78 to 40.33 points, median 23.65.

Measured with the uncorrected ACS row, the affordability gap is roughly six
points and there is no finding. Measured against wireline, the median gap is
26.40 points.

**Naming precision.** `acs_cell_inflation` is computed as
`acs_pct_bband_any − acs_pct_wireline`. B28002's "broadband of any type" row
includes cellular, satellite, and fixed wireless, so the difference captures all
non-wireline broadband types — predominantly cellular, but not exclusively. The
field name is retained because the layers are published and styled against it;
the definition above is the authoritative one.

### 3.2 Wireline, not broadband-of-any-type (`B28002_007E`)

`B28002_004E` — the row a reader naturally reaches for — counts a household as
having broadband if it has cable, fibre, DSL, **a cellular data plan**,
satellite, or fixed wireless. Measured against FCC *fixed* availability that is
not a like-for-like comparison: a phone plan is not a substitute for a home
connection, and treating it as one erases the affordability finding entirely.

`B28002_007E` (cable, fibre, or DSL) is the counterpart to FCC fixed and is the
analysis baseline. `acs_pct_bband_any` is retained as the evidentiary column.

Rates are computed from raw counts rather than taken from pre-divided percentage
columns, so every denominator in the project is one this pipeline chose. The
entire B28002 correction exists because an inherited denominator was wrong.

### 3.3 Flagship product 1 — the infrastructure gap

`gap_100_20 = terr_pct_100_20 − ookla_pct_dev_100_20`

Advertised availability minus measured performance. **Service is reported but
does not deliver.**

Range **−15.58 to 48.93, median 19.92.** Widest: Cleburne (48.93), Tallapoosa
(47.66), Chambers (45.42), Marshall (35.82), Elmore (27.71).

`gap_100_20_tile` is the same difference computed against the tile-weighted
share (range −7.09 to 50.77, median 25.62), retained as a robustness check.
Divergence between the two means measurement is concentrated in one part of a
county.

**Interpretation constraints that must travel with this field.** BDC reports the
percentage of *residential units* with advertised service; Ookla reports the
performance of *tiles*, weighted here by observed devices. Units are not tiles,
and mean observed speed is not purchasable speed — households buy cheaper tiers
than they could. The gap is real but it is an upper-bound-versus-observed
comparison, not a clean service deficit.

**Negative values.** Bibb (−15.58) and Winston (−0.89). Bibb sits at 39.91%
availability, where the self-selection distortion described in §5.1 is strongest:
the few people testing are the few with good service. Winston at 68.85%
availability with a −0.89 gap is simply agreement between the two sources, not an
artifact. Magnitude matters more than sign — check it before reporting either.

### 3.4 Flagship product 2 — the affordability gap

`adopt_gap_25_3 = terr_pct_25_3 − acs_pct_wireline`

Advertised availability minus wireline subscription. **Service is deliverable but
not bought.**

Range **−11.45 to 50.87, median 26.40.** Widest: Franklin (50.87), Lamar
(45.59), Lawrence (41.65), Fayette (41.06), Marion (40.59). Negative in Randolph
(−11.45) and Clay (−5.66), both low-availability counties.

**The affordability gap exceeds the infrastructure gap: 26.40 against 19.92.**
In Northern Alabama the adoption problem is larger than the availability problem.
That single comparison is the strongest argument in the project for pairing
subsidy and adoption programmes with buildout money rather than funding buildout
alone.

### 3.5 Why the adoption gap uses the 25/3 tier

ACS records whether a household *subscribes* to wireline service at any speed.
FCC records whether service is *available* at a speed threshold. Differencing
subscription-at-any-speed against availability-at-100/20 produces false negatives
in low-availability counties where households hold sub-100/20 DSL — a household
that subscribes to 50/5 counts as subscribed in ACS but as unavailable in FCC.

Against the 25/3 tier the comparison is like-for-like.

`adopt_gap_100_20` (range −19.56 to 50.19, median 21.67) is retained because
100/20 is the policy-relevant threshold, but **it is not an adoption rate** and
must not be reported as one.

### 3.6 The income gradient — the cleanest affordability evidence

`acs_income_gradient` = subscription among households above $75,000 minus
subscription among households under $20,000, **within the same county**.

Range **12.09 to 43.47 points, median 24.08.** Underlying rates: 47.37–84.10%
for the under-$20k bracket against 87.24–98.06% for $75k+.

Availability is held constant by construction — both brackets live in the same
county with the same infrastructure. This preempts the "they simply do not want
it" counterargument more directly than any other field in the project, which is
why it is the evidentiary anchor for the affordability half of the analysis.

Source is S2801, whose income brackets use broadband-of-any-type. The *levels*
therefore carry the same cellular inflation described in §3.1, but a bias that
applies equally to both brackets does not affect the *gradient* between them,
and the gradient is the finding.

**S2801 over B28004.** B28004 offers finer income brackets, but its county-level
cells are far smaller and its margins correspondingly worse. S2801 was chosen for
that reason and because it is already named in the client requirements document.

### 3.7 Access profile — the classification that resolves Huntsville

`access_profile` sorts each county into one of five policy-response classes:

| Class | n | Counties |
|---|---|---|
| **Dual burden** | 12 | Calhoun, Chambers, Colbert, Coosa, Dale, DeKalb, Etowah, Franklin, Jackson, Lamar, Marion, Tallapoosa |
| **Availability deficit** | 11 | Bibb, Blount, Cherokee, Chilton, Clay, Cleburne, Henry, Pickens, Randolph, Walker, Winston |
| **Adoption shortfall** | 9 | Coffee, Covington, Cullman, Fayette, Geneva, Houston, Lauderdale, Lawrence, Morgan |
| **Connected** | 7 | Autauga, Jefferson, Lee, Limestone, Madison, Shelby, Tuscaloosa |
| **Delivery shortfall** | 4 | Elmore, Marshall, St. Clair, Talladega |

This is a **policy-response typology, not a ranking.** Infrastructure money and
subsidy money fix different classes, and a county can be well served on one axis
while failing on the other. Telling those apart is the entire reason for running
three axes rather than one.

It also dissolves the Huntsville paradox. Madison — a technology hub with 98.57%
availability and a 4.55-point infrastructure gap — sits with six peers rather
than standing as an anomaly requiring explanation. Grouping is by access
behaviour, not geography.

**Why the classification has an absolute floor.** Classifying on the two gaps
alone (a median split in each direction) puts the worst-served counties in the
*best* class, because both gap metrics approach zero where availability is
lowest — there is little advertised service to fall short of and little to leave
unbought. Tested on this data, a pure median split placed Cleburne, Randolph,
Cherokee, Pickens and Bibb in "Connected."

`AVAILABILITY_FLOOR = 75.0` is therefore evaluated **first** and overrides both
gaps: a county where a quarter of residential units cannot get terrestrial 100/20
has an availability problem whatever its gaps say.

**Known methodological choice, stated rather than hidden.** The two median
thresholds are computed at run time across all 43 counties, including those the
floor will subsequently override. Floor-classified counties therefore influence
the medians that classify everyone else. This keeps the medians descriptive of
the full study area, which is the intended behaviour, but a reviewer will
reasonably ask and the answer should not be improvised.

Thresholds are computed at run time rather than hard-coded so the classification
tracks the data through a vintage change instead of silently misclassifying
everything.

### 3.8 Magnitude, not only rate

`unserved_units_100_20 = residential_units × (100 − terr_pct_100_20) / 100`

Region-wide: **210,406 of 2,000,829 residential units (10.52%)** lack terrestrial
100/20 availability.

The two orderings disagree sharply and both belong on the map:

| By magnitude | By percent |
|---|---|
| Jefferson 18,778 | Randolph 64.73% |
| Walker 13,012 | Bibb 60.09% |
| Tuscaloosa 12,073 | Clay 59.35% |
| Blount 11,272 | Cherokee 54.63% |
| Cherokee 10,233 | Pickens 52.31% |

Jefferson sits at 94.65% availability and still contains more unserved units than
any county in the study area. A percentage answers "how much of this county is
covered"; an organiser deciding where to knock on doors needs "how many
households are not."

**Terminology warning for policy readers.** This field counts units without
terrestrial **100/20**. In BEAD's vocabulary that spans *both* "unserved" (below
25/3) *and* "underserved" (25/3 to 100/20). A reader working from Alabama's BEAD
documentation will interpret the word "unserved" more narrowly than this field
computes it. The field name is retained because the layers are published and
styled against it; **any deliverable using this figure must state the definition
explicitly.**

### 3.9 Ookla measurement is device-weighted

FCC fixed availability is expressed as a share of residential **units**. The
comparable Ookla quantity is therefore device-weighted, not tile-weighted: a
610-metre square holding 400 households should not count the same as one holding
two.

`ookla_pct_dev_100_20` (4.55–94.02, median 69.74) is the primary measured value
and the input to `gap_100_20`. `ookla_pct_tiles_100_20` (4.38–86.87, median
62.56) is the area-weighted robustness check. The difference between them is
itself reportable: it indicates whether measurement is concentrated in populated
parts of a county.

### 3.10 Upload is where the Alabama gap lives

Download speeds are broadly adequate across Northern Alabama — county averages
run 79.21 to 421.32 Mbps. Upload averages run 15.07 to 314.59 Mbps, and the
statutory standard requires 20.

`perf_class` on the tile layer makes this visible as a three-way split across
26,942 tiles:

| Class | Tiles | Share |
|---|---|---|
| Meets 100/20 | 17,129 | 63.6% |
| **Download only** | **4,137** | **15.4%** |
| Meets neither | 5,676 | 21.1% |

"Download only" separates *genuinely slow* from *fast enough to consume, too slow
to participate* — video calls, telehealth, remote work, uploading documents to a
benefits portal. Most broadband analyses report download alone and this category
disappears. It is the single most distinctive analytical choice on the
performance axis.

---

## 4. Civic participation and surveillance — descriptive only

Comparison between broadband access and civic participation is **descriptive
spatial coincidence only. No causal inference.** This line is explicitly
client-confirmed and is not to be crossed in any deliverable, caption, chart
title, or verbal remark.

The precinct layer's opaque provenance and coordinate loss (§6.5) make anything
stronger indefensible regardless.

**The same constraint applies to the surveillance layer.** Camera density and
broadband strength both track urbanisation. The top five counties by camera count
— Jefferson (638), Shelby (201), Madison (160), Tuscaloosa (142), Lee (101) — are
five of the seven Connected counties. Surveillance infrastructure concentrates
where broadband is strongest. Framed carefully that is a pointed observation for
a civil rights client; framed loosely it is a causal claim this data cannot
support.

**The project's data carries no racial variables.** It is county-level and
derived from infrastructure, performance, and subscription sources. Nothing in it
supports a claim about racial disparity and it must not be described as if it
does.

---

## 5. Limitations — stated, not hidden

### 5.1 Ookla self-selection and inverse representation

A speed test is run by someone who already has service and chose to measure it.
Where availability is worst, the tested population is least representative, so
the measured value drifts *upward* and the gap *collapses*.

**Both gap figures are floors, not estimates**, and they are least reliable in
exactly the counties that matter most. No deliverable should quote them as
precise counts.

This is handled as a mappable field rather than a buried caveat:

| Field | Low | Moderate | High |
|---|---|---|---|
| `ookla_confidence` | 15 | 19 | 9 |
| `acs_reliability` | 4 | 15 | 24 |
| `evidence_confidence` | 15 | 19 | 9 |

`evidence_confidence` takes the weaker of the two measured sources, so a county
classified off thin Ookla coverage and a wide ACS margin never reads as equally
certain as one built on tens of thousands of tests.

Thinnest measurement: Coosa (101 tiles, 368 tests), Pickens (137 tiles, 564
tests), Cleburne (137 tiles, 618 tests). Densest: 2,793 tiles and 25,328 tests.
Across the tile layer, **33.1% of tiles rest on a single test and 65.6% on fewer
than five.**

**Confidence thresholds were recalibrated.** The original approach flagged
counties on tile count and median tests per tile, which put 33 of 43 counties in
Low and made the field useless. Two alternatives were tested and rejected:
normalising by residential units *divides away the very quantity being assessed*
(landing Jefferson's 24,000+ tests mid-pack behind Clay's 1,009), and median
tests per tile takes only five distinct values across 43 counties, sitting at 2.0
for most, so it discriminates on noise. The current thresholds use **absolute
test count plus single-test tile share**, producing a usable 15/19/9 split.

Counties below threshold are flagged, never dropped. Dropping thin counties would
erase exactly the underserved places the project exists to find.

### 5.2 ACS is a five-year average

ACS 5-year 2020–2024 is effectively centred near 2022. It does **not** become
point-aligned with a December 2024 FCC snapshot, and no choice of vintage would
make it so. What the shared endpoint buys is a defensible common boundary across
sources, nothing more. State exactly that.

ACS margins of error are published at the **90%** confidence level, not 95%.
`acs_moe_wireline_pct` (1.10–16.00%, median 4.60%) carries the margin on the
wireline estimate as a percentage of the estimate, and `acs_reliability` tiers it.

### 5.3 Vintage spread across sources

The three differenced sources do not describe a single instant:

| Source | `data_vintage` | Note |
|---|---|---|
| FCC BDC | `2024-12-31` | As-of date |
| ACS 5-year | `2024-12-31` | Period end of a 2020–2024 average |
| Ookla | `2024-10-01` | Quarter **start**; Q4 runs through 2024-12-31 |

The Ookla stamp differs by labelling convention, not by data — Ookla names each
quarterly release by its start date. `gap_fields.py` compares input vintages on
every run and warns if they span more than one year.

**Known inconsistency.** The census layer's `data_vintage` reads
`2024-12-31T00:00:00` rather than `2024-12-31`. This arises in `gap_fields.py`,
which re-stamps the census layer with a value read back from the GeoJSON, where
GeoPandas has parsed it as a datetime. Cosmetic and harmless — the year check
still passes — but the field is not string-identical across layers and anyone
matching on it exactly should know.

**A further consequence.** After `gap_fields.py` runs, the fixed broadband layer
carries FCC availability, Ookla measurements, *and* ACS subscription, but is
stamped uniformly with `FCC_VINTAGE`. Its self-declared vintage describes only
one of its three inputs. Any source table must list all three separately; nothing
downstream should treat that single field as authoritative for the adoption gap.

### 5.4 Ookla is not byte-reproducible

Ookla periodically reaggregates published data to honour data-subject access
requests under GDPR, CCPA, and LGPD. The same quarter downloaded at different
times can yield different tile counts and metrics. This is a material limitation
on "rerun and compare next cycle" and belongs in any methodology section.

### 5.5 Surveillance counts are crowdsourced

These are OpenStreetMap contributions, not an enumeration. Two things drive the
numbers — actual ALPR deployment, which has expanded sharply, and mapping effort,
which has expanded alongside it and partly because of it. The data cannot
decompose the two.

The record dates make this unmistakable: of 2,101 in-scope cameras, **1,171 were
mapped in 2026 and 868 in 2025** — 97% within two years, with a single record
predating 2024.

Counts are therefore a **floor** on deployment. Differences between counties
reflect both signals at once. **Lamar has no mapped cameras, which means Lamar has
no mapping — not that Lamar has no cameras.** This is the same
inverse-representation problem the project documents on the Ookla axis.

Attribute completeness is also partial: `mount_type` is unrecorded for 1,446 of
2,101 records, and `brand` for 39.

---

## 6. Data sources

### 6.1 County boundaries — Census cartographic boundary file

`cb_2024_us_county_500k.shp`, vintage 2024, published 2025-03-12, source CRS
EPSG:4269 (NAD83), reprojected to EPSG:4326.

Cartographic boundary files are generalised for mapping rather than legally
precise like TIGER/Line — the correct trade for web mapping.

`ALAND`/`AWATER` are converted to `land_area_sqkm`/`water_area_sqkm` as floats.
The Census fields are square metres, and 18 Alabama counties exceed the int32
ceiling (Baldwin: 4,117,781,416). AGOL infers int32 from leading values and then
fails to publish with no usable error message. Land area is retained as the
denominator for per-area normalisation; Alabama's reservoir surface is large
enough that land-area-only density is the meaningful measure.

Field names drift between Census vintages — the 2024 release renamed `AFFGEOID`
to `GEOIDFQ`. A future team changing the year must re-verify the schema.

**Superseded:** the original script called `.boundary`, converting polygons to
LineStrings. A line layer cannot carry a choropleth, which blocked the entire
gap-mapping approach. Removed 2026-08-17.

### 6.2 FCC Broadband Data Collection — fixed and mobile summaries

Nationwide "State, County, CD, Tribal, CBSA" summary files, as-of **2024-12-31**,
revised 2026-07-29. `data_vintage = 2024-12-31`.

Filters applied: `geography_type == "County"`, `area_data_type == "Total"`,
`biz_res == "R"` (residential).

Values are stored as **proportions** (0.0–1.0) and multiplied by 100. The unit is
asserted explicitly via `config.FCC_VALUES_ARE_PROPORTIONS` rather than inferred
— see §7.6.

County rows are filtered *before* FIPS padding. The file also contains state,
CBSA, congressional-district and national rows whose identifiers have different
widths; padding those first produces tens of thousands of meaningless entries in
the fix log.

**Convention going forward: anchor on the as-of date, not the release date.** BDC
filings are revised after their as-of date, so a future comparison must know which
was used.

**Unused dimension worth noting:** `area_data_type` also offers `Rural`, `Urban`,
`Tribal`, and `Nontribal`. Within-county rural/urban availability disparity is
available from the same file at the cost of one filter change.

**Superseded:** an earlier build used the 2025 summary files at
`data_vintage = 2025-12-31`. All sources were realigned to December 2024 on
2026-08-19 per Dr. Klein.

### 6.3 Ookla Open Data — fixed performance tiles

Source: `https://github.com/teamookla/ookla-open-data`, direct S3 download,
partitioned as `type=fixed/year=YYYY/quarter=Q/`. File
`2024-10-01_performance_fixed_tiles.zip`, Q4 2024, zoom-16 quadkey tiles
(~610 m). 26,942 tiles fall inside the 43 in-scope counties.

**Q4 2024 was chosen to align with `FCC_VINTAGE`.** The quarter runs 2024-10-01
to 2024-12-31, so the two datasets subtracted from each other in the flagship gap
field describe the same period. Q1/Q2 2026 are available and more current, but
using them would fold three to six months of network construction into a number
reported as an advertised-versus-delivered discrepancy.

**The archive is read sealed**, via GDAL's `/vsizip/` virtual filesystem, rather
than unpacked. A shapefile is four interdependent files and Google Drive sync has
already silently dropped `.shp` and `.shx` from this dataset once, which killed a
previous rebuild. Leaving the archive sealed makes that failure structurally
impossible.

**Spatial join, not clip.** An earlier version dissolved the 43 counties into a
single boundary and called `gpd.clip()`. That produced no county attribution at
all — which makes the gap field impossible — and clipping mutates geometry at
boundaries, splitting edge tiles into slivers and duplicating their attributes.
Each tile is now assigned to exactly one county by testing a representative point
(centroid-equivalent for rectangular tiles), so geometry is never modified and no
tile is double-counted.

A bounding-box filter is pushed down to the OGR reader at read time. The national
file holds roughly four million tiles; without the pushdown every one of them
materialises in memory before a single Alabama record is selected.

**Licence: CC BY-NC-SA 4.0.** NonCommercial is satisfied by academic and
non-profit use. ShareAlike attaches to redistributed derived layers. The required
attribution string is held in `config.OOKLA_CITATION` and belongs in the AGOL item
description for both Ookla layers and in the deliverable source table.

**Resolved:** all three problems recorded against this source in the previous
draft — an incomplete local shapefile missing `.shp`/`.shx`, a ~15-month vintage
misalignment against the FCC data, and a shipped GeoJSON stale relative to its own
script — were fixed in the 2026-08-19 rebuild.

### 6.4 Census ACS — B28002 and S2801

American Community Survey 5-Year Estimates, 2020–2024, county level, Alabama.
Tables **B28002** (Presence and Types of Internet Subscriptions in Household) and
**S2801** (Types of Computers and Internet Subscriptions). `data_vintage =
2024-12-31`. Attribution string in `config.ACS_CITATION`.

Both archives are read **sealed and globbed, not named**. A data.census.gov export
is several interdependent files and a partial sync is silent; the archive filename
carries a download timestamp that changes on every re-download, so hard-coding it
would force a config edit on every re-pull. The scripts raise if a directory holds
more than one `.zip`, so the vintage in use is never ambiguous.

Row 1 of the CSV is variable codes and row 2 is human-readable labels. Row 2 is
skipped explicitly; without that, pandas reads the label row as data and every
numeric column silently becomes an object column.

ACS annotation characters (`-` suppressed, `**` uncomputable margin, `(X)` not
applicable) are coerced to null and logged, never read as zero — which would
understate a rate.

**Cross-table consistency check.** `B28002_001E` and `S2801_C01_001E` report the
same universe. The script raises if they disagree in any county, because that
would mean the two exports are different vintages and every derived rate would be
silently mixing them.

### 6.5 Precincts — externally supplied, provenance opaque

`Alabama_Statewide_2020_2024_Precincts.xlsx`, sheet `AL_Precincts_Long`, supplied
by Dr. Klein. `data_vintage = 2020-2024`.

The workbook arrives with `MATCH_METHOD`, `MATCH_CONFIDENCE`, and `MATCH_SCORE`
already populated — meaning Alabama Secretary of State results were matched to
Census 2020 VTD boundaries **outside this repository**, by a methodology that is
not documented and cannot be rerun. **This is the project's largest
reproducibility gap and it is not recoverable by this team.** Those fields are
carried through deliberately so a user can filter on match quality rather than
treating every point as equally reliable.

Consequences, all of which must be stated wherever the layer is used:

- **Coordinate loss.** 1,757 of 2,683 in-scope records have usable coordinates;
  roughly a third do not appear on the map. Losses are **not randomly
  distributed** — some counties lose all of their records. The full in-scope
  table including uncoordinated records is exported to
  `alband_precincts_nal43.xlsx` so the non-mappable third is not lost to
  analysis.
- **Two counties absent entirely.** Only **41 of the 43** in-scope counties have
  mappable precinct points.
- **Match quality.** Of the 1,757 mapped records: 1,185 High, 132 Medium, 170
  Low, and 270 with no value at all (`MATCH_METHOD = unmatched`). **25% are Low
  or unmatched.** Filter on `MATCH_CONFIDENCE` before interpreting.
- **Two election years in one layer.** 2020 (904 mapped records) and 2024 (853).
  **Any map must filter on `ELECTION_YEAR` or points double-plot.** The published
  web map applies `ELECTION_YEAR = 2024` at the map level; this requires no
  republish and no change to the layer.

### 6.6 Surveillance cameras — DeFlock / OpenStreetMap

National export from `https://maps.deflock.org`, 131,541 records, retrieved
2026-08-19 (newest OSM edit in the export: 2026-08-17). 2,101 fall inside the 43
in-scope counties. `data_vintage` is the **retrieval date** — OpenStreetMap is
continuously edited and has no "as of" date in the sense the other four sources
do.

**This is not a Flock layer.** DeFlock catalogues automated licence plate readers
and surveillance cameras generally. Of the 2,101 in-scope records, 1,874 are Flock
Safety; the remainder are Motorola Solutions (108), Genetec (35), Neology (21),
Avigilon (18), Axis (3), Leonardo (2), and 39 unbranded. `brand` carries the
distinction and `is_flock` flags the subset. Labelling the whole layer "Flock"
would misstate what it contains.

**Scope is applied by point-in-polygon test, not by bounding box.** A box around
Alabama would admit parts of Georgia, Mississippi, Florida and Tennessee and
would not exclude the Gulf Coast and Black Belt counties. A cheap bounding-box
prefilter runs first purely for speed; the county test is what defines scope.
Because the raw file stays exactly as retrieved, re-scoping to a different
geography — Florida in a later term, for instance — requires only a different
county layer, not a re-download.

`startDate` is dropped entirely: it appears on 33 records in at least four
mutually incompatible formats (`1923`, `2015/04/11`, `2024-06`, `2024-12-24`),
and on way-tagged records it describes the road rather than the camera.

**Licence: ODbL 1.0.** DeFlock republishes OpenStreetMap data; attribution and
share-alike both apply, and **the attribution is owed to OSM contributors, not to
DeFlock.** String in `config.SURVEILLANCE_CITATION`.

**Resolved:** the previous draft recorded this source as having no script and
unrecovered provenance. `surveillance_layer.py` was written on 2026-08-19 and the
layer is fully reproducible from the raw export.

**Note on a documented edge case that does not occur here.** The script handles
records tagged on OSM *ways* rather than nodes, where the way's own tags leak into
the record. **All 2,101 in-scope records are nodes**, so this path is currently
inactive — the handling is retained for future geographies where it will fire.

---

## 7. Pipeline conventions

### 7.1 Output filenames are permanent

AGOL's *Update Data → Overwrite entire layer* matches on filename. A renamed file
is not offered the overwrite path, forcing "Save as", which orphans the layer and
breaks composite map references — the failure mode that produced the duplicate
items this refactor exists to clean up.

Output filenames therefore **never** carry dates. Time is recorded four other
ways: `data_vintage` (the period the data describes), `generated_utc` (when the
pipeline ran), dated archive copies in `data/processed/archive/` which are never
uploaded, and git history plus this document.

A future team reruns a cycle by changing vintage constants in `config.py`,
rerunning, and overwriting. Same filenames, same item IDs, same maps, new data.

### 7.2 Findings travel as fields, not new layers

New analytical results are added as additive fields on existing layers. This keeps
the layer count stable, keeps the overwrite path intact, and means symbology and
popups survive a rebuild. `gap_fields.py` exists precisely to append cross-source
findings to layers that already exist.

### 7.3 Overwrite, never delete

Standing rule for all AGOL layer management. Superseded items stay until their
replacements are verified and every referencing map is repointed.

### 7.4 Validation is tiered and runs before every write

| Tier | Behaviour | Checks |
|------|-----------|--------|
| ERROR | halts; layer **not written**; exit code 1 | FIPS not a zero-padded 5-character string; CRS not EPSG:4326; array- or dict-valued property; geometry type not as declared; null or empty geometry; required field missing |
| WARN | prints, continues | file over the AGOL browser upload ceiling; entirely-null field; over 20% null in a required field |
| INFO | logged only | single-distinct-value field; counts; vintage stamps |

Reports land at `analysis/reports/<layer>_validation_YYYYMMDD.md` and **are
committed** — they are code artifacts, not data, and they are the evidence that
the pipeline validated clean.

The single-distinct-value check is deliberately INFO rather than WARN. It is how
the flat BDC fields were discovered, and it should report without ever blocking a
build.

### 7.5 Coerce first, then validate

Mechanically fixable defects are repaired automatically and recorded in a fix log:
zero-padding FIPS from int or float, flattening list and dict values to delimited
strings, normalising placeholder nulls (`""`, `"NULL"`, `"N/A"`, `"-"`).
Validation then runs on the coerced data, so it fires only on problems logic
cannot safely resolve. Errors report field name, offending value, and feature
index rather than a stack trace.

### 7.6 Explicit units, never inferred

The original `convert_percentage_columns` multiplied a column by 100 whenever its
maximum was ≤ 1. A field with genuine sub-1% coverage would have been silently
inflated 100×. The FCC's proportion format is now asserted via
`config.FCC_VALUES_ARE_PROPORTIONS`, and a maximum above 1.0 raises a warning
that the source format may have changed.

### 7.7 Data lives in Drive; code lives in the repo

Raw and processed data are gitignored and live in the team Google Drive folder, a
sibling of the repo under a shared `INST490/` workspace. `config.py` resolves the
data root in priority order: `ALBAND_DATA_ROOT` environment variable → a saved
`.alband_data_root` file → an interactive one-time prompt whose answer is saved.

Search-based auto-detection was tried and abandoned: an empty placeholder
`data/raw/` in the repo shadowed the real Drive folder, and the failure was
silent. Explicit configuration is worth the one-time prompt.

**Considered and rejected: committing a data snapshot.** A zipped copy of `data/`
was scoped so the repository would stand alone as a complete deliverable for the
client. Within the storage constraints of the platform this was not viable — the
raw Ookla national tile archive alone is roughly 450 MB against GitHub's 100 MB
per-file ceiling, and the directory as a whole exceeds 500 MB. It also proved
unnecessary: the processed layers are publicly downloadable from the published
AGOL items, which carry the source attributions that a bare archive would not,
and §6 documents every raw source's retrieval path in enough detail to rebuild
`data/raw/` from source. Drive remains the system of record for data; this
repository is the system of record for how it was produced.

### 7.8 One source of truth for county geometry

`county_layer.py` builds `alband_counties_al67.geojson`; every county-scoped layer
joins to it rather than re-deriving polygons from the Census shapefile. This
creates the run-order dependency documented in the README, and it means
`in_scope_nal43`, `priority_county` and `priority_tier` propagate to every
downstream layer for free.

**Correction:** an earlier draft stated that `run_pipeline.py` enforces this order.
No such file exists. Run order is enforced by documentation and by each script
raising a clear `FileNotFoundError` naming the script that must run first. An
orchestration entrypoint is listed in §9 as recommended future work.

### 7.9 Naming

Data files: `alband_<content>_<geography>.geojson`, underscores only.

AGOL items: `<TEAM>_<Content>_<Geography>_<Timeframe>`, e.g.
`ALBAND_FixedAccessProfile_NAL43_2024`. Geography codes: `NAL43` (the 43-county
study area), `AL67` (statewide). Python modules keep underscores regardless.

The fixed layer is titled `FixedAccessProfile` rather than `FixedBroadband` in
AGOL, because after `gap_fields.py` runs it is a composite of all three axes
rather than an FCC layer.

### 7.10 Boolean scope flags are kept as booleans

`in_scope_nal43` and `priority_county` are written as GeoJSON booleans rather than
0/1 integers. GeoJSON carries no schema, so ArcGIS Online infers these on publish,
and the inferred type is not identical across every layer that carries them.

Casting to integer was considered and **deliberately deferred**. It changes field
types on layers that are already published and styled, and a partial cast would
make layers disagree with each other. A future team standardising this should cast
in *all* layer scripts in one pass and republish together. Filter expressions in
the current web map were written against the types as published and verified
working.

### 7.11 GeoJSON, not file geodatabase

AGOL coerces `county_fips` to an integer in popup display, so `'01069'` renders as
`1,069`. This is **cosmetic only** — every join in the project completes in Python
before export, and the field is a correct zero-padded string in the underlying
data. Documented as a known limitation rather than worked around, because GeoJSON
is diffable, human-readable, and version-controllable in ways a `.gdb` is not.

---

## 8. Environment

Conda environment `alband`, Python 3.11, geospatial stack from **conda-forge**.

**Install with conda, not pip, inside this environment.** `shapely` and `pyproj`
ship compiled GEOS and PROJ binaries, and mixing installers reproduces the NumPy
1.x/2.x ABI break that made the base environment unusable.

`GDAL_DATA` and `PROJ_LIB` must be set relative to the created environment.
Without `proj.db`, PROJ silently falls back to a null datum transformation —
NAD83 to WGS84 becomes a no-op. The error is roughly a metre, invisible at county
scale, but capable of quietly corrupting a spatial join at tile resolution.

**Resolved 2026-08-23.** The committed `requirements.txt` was previously a full
`pip freeze` of an unrelated Jupyter environment — 130 packages including
`appnope` (macOS-only, hard-fails on Windows), and **missing `openpyxl`**, without
which `precinct_layer.py` cannot read its source workbook. Replaced with a
hand-written direct-dependency list plus an `environment.yml` pinned to
conda-forge. `environment.yml` is the supported path; `requirements.txt` is a
legibility fallback.

**Known wrinkle:** `scipy` is present as a pip-installed package inside the conda
environment, arriving transitively via `mapclassify`/`scikit-learn`. Nothing in
the pipeline imports it, so it is not a live risk, but it is exactly the mixing
this section warns against and a future rebuild should watch for it.

---

## 9. Recommended future work

Each item below was scoped, considered, and set aside for a stated reason.
Deciding what *not* to build is part of the work, and the reasoning is recorded
here so a successor does not re-derive it.

### 9.1 Data sources identified but not integrated

**Microsoft Airband.** Cut on grounds of fit, not effort. It measures *usage* at
25/3 rather than performance, which is the wrong axis for a project whose
performance measure is a 100/20 threshold, and its last release covers 2020–2021 —
three to five years behind every other source in the stack. Integrating it would
have introduced a vintage spread wider than the one §5.3 already documents.

**M-Lab.** An independent measured-performance source that would provide a second
opinion against Ookla on the same axis. Within the data and time available, one
measured source with documented confidence tiering was judged more defensible than
two sources with an unresolved disagreement.

**Ookla mobile tiles.** Available from the same S3 bucket at the cost of one path
change. Not built because it would largely duplicate the fixed argument; the
mobile question is served descriptively by `acs_pct_cell_only` on the mobile
layer.

**B28004.** Finer income brackets than S2801, but far smaller county-level cells
and correspondingly worse margins. Revisit only at a geography coarser than county
or a vintage with better sample.

**ADECA / BEAD challenge-process validation.** Alabama's BEAD challenge record
would provide a third, administrative check on FCC availability claims — the only
one of the three that carries legal weight. Not pursued within the resources
available. Given the §2.4 finding on unlicensed fixed wireless, this is the single
highest-value extension for a policy audience.

**Within-county rural/urban split.** Available from the FCC summary file already in
`data/raw/` at the cost of one filter change (`area_data_type` also offers
`Rural`, `Urban`, `Tribal`, `Nontribal`). The cheapest unexploited analysis in the
project.

**ISP concentration analysis.** Provider-count and market-structure measures would
speak to *why* advertised availability and measured performance diverge. Out of
scope for a project framed around access rather than market structure.

### 9.2 Visualisation not built

**Swipe / side-by-side comparison** of advertised versus measured availability.
Scoped as a stretch goal for the public app from the outset. The precomputed gap
field carries the same argument in a single layer and was prioritised because it
survives export to a static report; the swipe tool does not.

### 9.3 Pipeline robustness

None of these currently produce a wrong answer. Each is a silent-failure path that
a future vintage could activate.

- **`pad_fips` truncates without warning.** Values longer than the target width
  are silently trimmed from the right, producing a wrong-but-valid FIPS that
  passes validation. Log a warning before truncating.
- **Null speeds classify as failures.** `NaN >= 100.0` evaluates False, so a tile
  with an uncoercible speed lands in "Meets neither" and drags the measured share
  down. Currently no such tiles exist; log the count rather than assume.
- **`weighted()` falls back to an unweighted mean** when a county has no positive
  device weights, silently making the device-weighted share identical to its own
  robustness check. Add a warning to that branch.
- **`residential_units` is null-filled with zero**, which would make
  `unserved_units_100_20` read as zero for a county with missing data. Prefer
  raising.
- **Mixed units are possible** in `convert_percentage_columns`: the proportion
  check runs per column and only warns, so one unscaled column alongside scaled
  siblings would make `sat_inflation_*` subtract a percentage from a proportion.
  Escalate to a raise.
- **No leak check on precinct scope.** The script verifies that every in-scope
  county *has* records but never that every record belongs to an in-scope county.
  Scope is enforced by title-cased string matching, so a casing mismatch would
  admit out-of-scope precincts silently.

### 9.4 Code consolidation

- **`clean_for_arcgis` exists in four copies** — FCC, Ookla, Census, Surveillance —
  with three different behaviours around geometry repair and logging. One
  implementation belongs in `common.py`.
- **Two array flatteners with different delimiters:**
  `common.flatten_list_columns` joins with `"; "`, `surveillance_layer.flatten_arrays`
  with `";"`.
- **Three Alabama bounding boxes** across three scripts, two of them duplicated
  verbatim. One belongs in `config.py`.
- **`OUTPUT_EXCEL` is hardcoded** in `precinct_layer.py` rather than defined in
  `config.py` like every other output path. That Excel export is also a second
  deliverable artifact that is never metadata-stamped or validated.
- **The precinct layer carries no `feature_id`** because it does not route through
  `clean_for_arcgis`; every other layer has one.

### 9.5 Orchestration

A `main.py` entrypoint running all eight scripts in dependency order, with
optional confirmation of key config constants, was scoped and not built. Within
the time available, correct and complete documentation of the run order was judged
more valuable to a successor than an automation layer wrapping it. The run order
in the README is short, and every script fails loudly and specifically if its
input is missing.

---

## 10. Decision status

### Settled

| Decision | Resolution |
|---|---|
| FCC technology tier for analysis | `terr_` (Any Terrestrial); `any_` retained as evidence |
| ACS subscription measure | Wireline (`B28002_007E`), not broadband-of-any-type |
| Income stratification table | S2801 over B28004 |
| Adoption gap threshold | `terr_pct_25_3`; 100/20 version retained but not an adoption rate |
| Ookla quarter | Q4 2024, aligned to `FCC_VINTAGE` |
| Ookla format | Sealed shapefile zip read via `/vsizip/` |
| Ookla weighting | Device-weighted primary, tile-weighted robustness check |
| Ookla confidence thresholds | Absolute test count + single-test tile share (15/19/9) |
| Access profile floor | `AVAILABILITY_FLOOR = 75.0`, evaluated before both gaps |
| Common vintage endpoint | December 2024 across all sources |
| FCC vintage anchor | As-of date, not release date |
| Output format | GeoJSON, not file geodatabase |
| Boolean field typing in AGOL | Kept as booleans; integer cast deferred |
| Precinct double-plotting | Map-level filter `ELECTION_YEAR = 2024`; no republish |
| `requirements.txt` | Replaced; `environment.yml` is the supported path |
| Microsoft Airband | Cut — see §9.1 |
| Ookla mobile tiles | Not built — see §9.1 |
| Data in the repository | None committed; snapshot scoped and rejected on size — see §7.7 |

### Open

| Item | Status |
|---|---|
| ArcGIS licence expiry 2026-08-31 | Ownership transfer path identified; must complete before expiry |
| Public sharing verification | Every layer, the web map, and the app must each be shared publicly and verified in a private browser session |
| Post-term continuity | SPLC has expressed interest in continued work; hosting and ownership arrangements not yet settled |