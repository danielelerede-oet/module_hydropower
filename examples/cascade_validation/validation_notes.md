# Initial validation: Zambia and Japan, 2023

This comparison uses existing PyPSA powerplant inventories and HydroBASINS v1c
and GloFAS v4 static maps. The Zambia native daily discharge cutout covers all
365 flow days of 2023. No new hydrological data were retrieved. These are
candidate-topology diagnostics, not a validation of generation or dispatch.

## Inventory and method

- Zambia: 14 conventional hydro records, 3,171.8 MW.
- Japan: 99 conventional hydro records, 10,690.5 MW. Excluded 47 records
  classified as pumped storage or `Set=Storage` (30,459.5 MW) and seven with
  unspecified technology (1,120 MW). These classifications still require
  independent verification.
- Use identical original plant coordinates for every method, with no basin
  adjustment. Retain the full continental HydroBASINS drainage graph even
  when loading only local polygon geometries.
- LDD alternatives: containing cell and largest upstream area within 10 km,
  subject to a 50 km2 minimum drainage area.

## Resolved plant-to-plant connections

| Method | Zambia | Japan |
| --- | ---: | ---: |
| HydroBASINS 06 | 2 | 0 |
| HydroBASINS 08 | 0 | 7 |
| HydroBASINS 10 | 2 | 19 |
| HydroBASINS 12 | 2 | 19 |
| LDD nearest | 2 | 44 |
| LDD upstream area | 2 | 41 |

Both LDD alternatives and HydroBASINS levels 10 and 12 identify Itezhi
Tezhi -> Kafue Gorge Upper -> Kafue Gorge Lower. Level 06 identifies different
connections and leaves the two Kafue Gorge plants in the same drainage node.
In Japan, the two LDD alternatives share 30 resolved edges (Jaccard 0.545).
Levels 10 and 12 identify the same 19 edges, of which 16 are also identified
by each LDD alternative. More resolved edges do not necessarily imply higher
accuracy. For example, the upstream-area method identifies Tagokura -> Tadami,
whereas the nearest-cell method connects both directly to Taki. Independent
river and plant data are needed to verify the physical ordering.

The median snapping displacement for nearest vs upstream-area is 1.85 vs
8.07 km in Zambia and 2.32 vs 7.59 km in Japan. The maximum-area heuristic
can move plants almost to the search boundary and increase shared-cell
ambiguities. Keep it optional rather than interpreting it as an improvement
for every plant.

## Signed residual diagnostics in Zambia

| Hypothetical effective velocity | Negative volume nearest (km3) | Negative volume upstream area (km3) |
| --- | ---: | ---: |
| Zero lag | 4.164 | 4.147 |
| 0.5 m/s | 3.318 | 3.512 |
| 1 m/s | 2.931 | 2.928 |
| 2 m/s | 3.395 | 3.382 |

Volumes use common valid days per node across sensitivity cases within each
method. The two methods have slightly different valid-day supports. These
negative volumes are diagnostic residuals, not measured water losses.
Kariba accounts for 97.9-100% of the negative volume for nearest, and
94.6-99.2% for upstream-area snapping. Reservoir storage changes and other
water-balance terms may contribute; the residual alone cannot identify the
cause. A minimum residual at 1 m/s does not calibrate the actual wave speed.

The next validation priorities are independent river reach verification,
explicit shared hydraulic resources (e.g. Kariba North Bank and Extension),
and reservoir-aware water balances. Co-located records with different
physical resources must not be merged on coordinates alone. Japan discharge,
MERIT Hydro matching, ERA5 routing and physical head/storage parameters have
not yet been validated. Do not feed signed residuals to an optimisation
model as non-negative local inflows.

## Explicit resource grouping

The original Zambia inventory explicitly identifies Kariba North Bank and its
Extension as `kariba_north_bank`. These 720 and 360 MW installations form one
resource of 1,080 MW while retaining individual membership. Under both LDD
methods and HydroBASINS level 06, the candidate edge from Victoria Falls to
the Kariba resource becomes resolved. The two Lusiwasi records remain distinct
and ambiguous: co-location is not sufficient evidence for grouping them.
The resource mapping does not resolve the negative Kariba discharge residual
or imply a fixed allocation of water between the two installations.

## Reservoir-aware residuals and outlet preservation

Using the original 2023 Zambia discharge and identical nodes within each
comparison, the nearest-cell method identifies exact LISFLOOD outlets 612
(Kafue Gorge Upper) and 661 (Kariba North Bank and Extension). Ordinary
upstream-area snapping identifies neither, because both are moved away from
their outlet cells. The optional preservation rule retains these two outlets
(three plant records) while using ordinary upstream-area snapping elsewhere.

| Hypothetical effective velocity | Nearest, ordinary (km3) | Nearest, reservoir-aware (km3) | Upstream-area with outlet preservation, reservoir-aware (km3) |
| --- | ---: | ---: | ---: |
| Zero lag | 4.164 | 1.976 | 2.045 |
| 0.5 m/s | 3.318 | 4.148 | 3.901 |
| 1 m/s | 2.931 | 1.995 | 2.001 |
| 2 m/s | 3.395 | 1.762 | 1.788 |

Reservoir-aware extraction reduces the negative residual at three of the four
tested lags for nearest-cell matching. It increases the residual at 0.5 m/s.
This does not validate any particular velocity or prove accurate local inflow.
The inlet estimate excludes runoff within the outlet cell and the lag is still
computed along the outlet-to-outlet grid path, not to the individual inlet.
Differences across snapping methods can also reflect changed sampling cells
and valid-day support. Kariba remains the dominant source of negative residuals.

In Japan, none of the tested nearest, upstream-area, or outlet-preserving
assignments coincided exactly with an identified reservoir outlet. A coverage check found no positive reservoir IDs in the bounding rectangle of
the 96 Japanese reservoir records expanded by 0.5 degrees on each side.
Increasing the local snapping radius cannot resolve this coverage limitation.
The static map does not provide complete reservoir identification for this
inventory; independent reservoir data are needed.

To reproduce the reservoir diagnostic with existing topology files, run
`validate_glofas_reservoirs.py --case-dir ... --ldd ... --reservoirs ... --discharge ... --methods ldd_nearest ldd_uparea ldd_uparea_preserve`
in the module environment, using the archived experimental topologies.
Omit discharge for a topology-only comparison. The removed snapping
heuristics are no longer generated by the supported workflow.

## Existing ERA5 coverage (Zambia, 2023)

The cached ERA5 cutout has hourly runoff depth in metres, 8,760 timesteps
and 0.3-degree spacing. The existing grid footprint covers all incremental
HydroBASINS level-10 catchments except those associated with Victoria Falls
and Kariba (bounding-box coverage check). The Kafue chain is fully covered.
Validate the three Kafue catchments first; do not extend runoff from the
available cells to uncovered areas. Full geometric area coverage and runoff
quality must still be checked during integration.


## Revised matching configuration

The preceding maximum-upstream-area and outlet-preservation experiments are
historical diagnostics, not supported configuration methods. They demonstrated
why maximizing upstream area is insufficient. The supported reference-area
matching methods now use the PyPSA-Zambia criterion: nearest compatible cell
within 15 km and 20% relative area tolerance by default. HydroBASINS UP_AREA
and MERIT Hydro supply alternative reference areas. Fallback to nearest is
reported explicitly; strict rejection can instead be selected. An already
compatible geometric outlet is naturally retained without a separate toggle.

### Reference-area matching on the real inventories

Reference UP_AREA values were recovered from the previously assigned
HydroBASINS IDs in the level-06 and level-10 topology outputs, by reading
the original shapefile attributes (a spatial-index read failed in the
Zambia environment). The production workflow performs a unique within-
polygon join; the real-data check below reuses the previously established
unique intersecting-basin assignments rather than repeating that join.

| Country | Reference level | Matched records | Nearest fallback | Resolved plant edges |
| --- | ---: | ---: | ---: | ---: |
| Zambia | 06 | 9/14 | 5 | 4 |
| Zambia | 10 | 12/14 | 2 | 2 |
| Japan | 06 | 3/99 | 96 | 42 |
| Japan | 10 | 92/99 | 7 | 36 |

Both reference levels retain the Kafue chain and the two exact LISFLOOD
outlets in Zambia, without any outlet-preservation switch. The level-06
reference for Musonda Falls moves the plant by 14.5 km; level 10 retains
the containing cell, illustrating the limitations of coarse catchment-
outlet areas. The level-10 reference substantially improves compatibility
coverage for Japan, but edge count is not evidence of physical accuracy.
The example workflow now uses level 10, while the existing module-wide
default level remains unchanged. Reservoir-aware residuals for both
Zambia reference levels are unchanged relative to nearest to three
decimal places in km3.

The Zambia implementation also supports a uniquely compatible reservoir
outlet one cell upstream. That relocation rule has not yet been transferred;
it must be applied before topology construction to maintain the same
sampled nodes and path lengths. MERIT Hydro still needs real-data validation.

### Country-level coverage requirement

The initial, subsequently superseded implementation required both matched
plant-count and installed-MW fractions to reach `min_country_coverage` in each country (default 90%).
Fallback cells do not count as matches. The denominator is the adjusted
conventional inventory; dropped plants remain subject to the location-
adjustment limit. The comparison example sets the threshold to zero
to allow deliberately unsuccessful methods to be diagnosed.

| Country | Reference level | Plant coverage | MW coverage | Meets 90% on both |
| --- | ---: | ---: | ---: | --- |
| Zambia | 06 | 64.3% | 98.2% | No |
| Zambia | 08 | 78.6% | 98.7% | No |
| Zambia | 10 | 85.7% | 99.1% | No |
| Zambia | 12 | 100.0% | 100.0% | Yes |
| Japan | 06 | 3.0% | 7.9% | No |
| Japan | 08 | 57.6% | 64.0% | No |
| Japan | 10 | 92.9% | 89.8% | No |
| Japan | 12 | 92.9% | 89.8% | No |

These diagnostics use UP_AREA attributes from previously assigned unique
intersecting HydroBASINS polygons, as described above. At this diagnostic stage, no automatic
resolution selection or tolerance relaxation was performed. Passing the
coverage threshold is a quality-control requirement, not evidence that
all matched plants are on the correct river.

### Adaptive reference-level selection

The workflow now treats the 90% coverage threshold as a target, not a
blocking requirement. It checks levels 06, 08, 10 and 12 in increasing
detail, retaining the first qualifying level per country. When none
qualifies, it chooses the highest minimum of plant and capacity coverage,
with coarser-level tie-breaking. Unmatched plants retain the configured
fallback policy. The original topology/adjustment resolution is unchanged.

A regression using the real inventories, cached UP_AREA references from
the preceding comparisons, and the original GloFAS maps selected level 12
for Zambia (100% plants and MW) and level 10 for Japan (92.9% plants and
89.8% MW). The selected sampling cells exactly reproduce the previous
fixed-level results. The Japanese case produces a warning and continues.
The archive-reading and country-selection workflow was additionally
exercised with synthetic shapefile archives, including a country with
zero matching coverage and cross-border links. Reading the full real
continental archives within this new workflow remains to be tested.


### Adjacent upstream reservoir matching

The PyPSA-Zambia adjacent-outlet criterion is now implemented before LDD
graph construction, without an additional configuration switch. Retain
exact outlets; otherwise accept only a unique directly contributing
outlet with a compatible drainage area. Successful independent-area
matches also retain the original area and distance constraints.

Using cached level-12 reference areas in Zambia, Itezhi Tezhi relocates
to the immediately upstream LISFLOOD outlet (final displacement 5.22 km).
Three distinct reservoir outlet cells are matched: Itezhi Tezhi,
Kafue Gorge Upper and Kariba. The two resolved plant-level Kafue
edges remain unchanged. The negative residual volumes are unchanged
to three decimal places in km3 versus the earlier nearest-cell
reservoir-aware diagnostic. The Japan level-10 test identifies no
additional outlets and leaves all sampling locations unchanged.
Synthetic tests verify exact matching, ambiguity handling, consistency
with the independent area reference and tracing from the relocated cell.


## ERA5 incremental runoff and routing: Kafue, 2023

The original Zambia cutout covers all three incremental Kafue catchments.
Integration in EPSG:6933 confirms full area coverage and non-overlap.
The 1,100 contributing level-10 subbasins include one invalid ring
(1101436380), repaired in the validation copy with buffer(0), as in the
module's existing HydroBASINS preprocessing. No area change was apparent
at the reported precision. The original source files were not changed.

| Plant | Incremental area (km2) | Raw ERA5 annual volume (km3) |
| --- | ---: | ---: |
| Itezhi Tezhi | 106803.27 | 46.446 |
| Kafue Gorge Upper | 45978.38 | 8.147 |
| Kafue Gorge Lower | 829.73 | 0.271 |

No missing or negative runoff depths were found in the cached ERA5 cutout.
Runoff aggregation now explicitly rejects such values in contributing
cells before multiplication by the sparse area matrix. The new chunked
aggregation reproduces the previous atlite aggregation for the Kafue.

DIST_MAIN differences reach 974.3, 511.9 and 46.3 km respectively.
At 0.5 m/s the maximum hourly delays are 541, 284 and 26 hours.
No cyclic wrapping is used; initial hours with incomplete contributions
remain missing. The balance accounts separately for known arrivals during
warm-up, complete arrivals, and source-period water arriving after the end
of the simulation. The grouped-lag implementation reproduces individual
subbasin routing for all four cases; the largest absolute volume balance
error is less than 0.00003 m3.

For comparison only, use the reservoir-aware native GloFAS zero-lag signed
incremental residual at the corresponding occupied cells. Pearson
correlations of daily ERA5 runoff with this proxy, over common complete
days across the velocity cases for each plant:

| Plant | Days | Zero lag | 0.5 m/s | 1 m/s | 2 m/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Itezhi Tezhi | 342 | 0.880 | 0.956 | 0.931 | 0.905 |
| Kafue Gorge Upper | 353 | 0.382 | 0.679 | 0.530 | 0.434 |
| Kafue Gorge Lower | 363 | 0.588 | 0.681 | 0.594 | 0.589 |

At Itezhi Tezhi the full-year ERA5 runoff is 46.45 km3 versus
23.25 km3 estimated GloFAS total inlet flow. At Upper the raw ERA5
incremental runoff is 8.15 km3 versus approximately 13.88 km3
zero-lag GloFAS incremental residual. The source volumes are not
directly equivalent measurements: spatial assignment, reservoir storage,
abstraction, losses, and hydrological-model differences can all contribute.
The observed correlation improvement is a one-year sensitivity, not a
calibration or independent validation of velocity. The ERA5 cutout's time
labels are retained, and complete days only are compared. No energy-based
normalization is applied.

The routing is exposed through optional diagnostic outputs
era5_routed_runoff and era5_routing_summary. The standalone validation
script reproduces the individual-subbasin comparison using the cached
Kafue subbasins and the corresponding cached LDD topology.


## Historical discharge bias correction: independent time holdout

The local Zambia GRDC validation files provide daily observed and
previously matched simulated discharge for 1979-2005. Of 55 station IDs
common to the two files, 24 have at least eight years with at least 90%
paired valid days in every calendar month. The remaining 31 fail this
coverage criterion. The stricter coverage requirement differs from the
earlier Zambia experiment involving 42 stations.

The oldest 70% of eligible years (rounded down, with at least five
training and three validation years) are used to estimate annual or
calendar-month volume ratios. All methods are evaluated on the same
later paired days for each station. Months with insufficient coverage
exclude their year; no missing observations are filled. Factors must be
finite and positive. KGE is the original correlation, variability-ratio,
mean-ratio formulation; NRMSE is RMSE divided by the observed mean.

| Method | Median absolute volume bias (%) | Median NRMSE | Median KGE |
| --- | ---: | ---: | ---: |
| None | 38.004 | 0.767 | 0.380 |
| Annual | 20.992 | 0.616 | 0.576 |
| Monthly | 20.722 | 0.548 | 0.595 |

Monthly scaling improves NRMSE at 20 of 24 stations and KGE at 16 of
24 relative to uncorrected discharge. Relative to annual scaling, monthly
scaling improves NRMSE at 20 and KGE at 19 stations. Both correction
methods improve absolute volume bias at 15 stations relative to the
uncorrected series. Hence correction is not universally beneficial.

At Kafue Hook Bridge (GRDC 1591404), 16 eligible training years during
1979-1996 and seven validation years during 1997-2003 provide 5845 and
2553 paired days respectively. Raw, annual and monthly absolute volume
biases are 65.46%, 20.07% and 21.01%; KGE values are 0.055, 0.683 and
0.694. Monthly scaling improves timing-sensitive errors but does not
remove the positive holdout volume bias.

Reproduce with examples/cascade_validation/validate_discharge_bias.py
using the local paired daily CSV files. Synthetic checks verify exact
recovery of known monthly factors, unchanged fitted factors when
holdout observations are altered, and rejection of insufficient years.
Raw observations and derived experimental factors remain in ignored
local directories; check source licensing before redistributing them.

This is a temporal holdout conditional on the previously established
station-to-grid matching, whose full spatial provenance is not in the
copied CSV files. It is not validation of the new reservoir-aware
sampling cells or ERA5 incremental runoff. Do not apply these
station-level routed-discharge factors to a plant, reservoir inlet,
incremental catchment, or future period without compatible sampling,
quantity definitions and further validation. No operational correction
or electricity-generation calibration is enabled by this experiment.

### Gauge-to-hydraulic-node correspondence

The native GloFAS sampling coordinates behind the cached daily station
series were recovered by comparing the first 12 days of 1979 against
all cells of the original Zambia historical raster (55 unique matches).
All 55 coordinates independently reproduce the 12-day sample starting
1 July 2003. The native daily labels are shifted back one day, as in
the existing extraction. This recovers the simulation cells, not the
original gauge coordinates or reported gauge drainage areas.

Tracing these cells and the occupied reservoir-aware LDD nodes identifies
104 connected station-node pairs (43 with stations eligible for the
temporal holdout). The only exact-cell pair is station 1547350 and
Chishimba Falls; the station lacks sufficient paired years under the
chosen coverage criterion. Among upstream stations with adequate temporal
coverage, a drainage-area ratio within 0.8-1.2 and no mapped intervening
reservoir, two candidates remain:

| Station | Receiving plant | LDD path (km) | Station/plant GloFAS area |
| --- | --- | ---: | ---: |
| 1591404 | Itezhi Tezhi | 119.26 | 0.8969 |
| 1591401 | Kafue Gorge Upper | 29.32 | 0.9961 |

The paths use cell-centre distances, and the absence of a LISFLOOD
reservoir identifier is not proof of absence of regulation. These are
candidate proxies, not direct observations of the plant inlet. The
holdout at station 1591401 has biases of -34.26%, +2.12% and +1.38%
for raw, annual and monthly scaling, respectively (KGE 0.262, 0.106
and 0.381). Its raw bias has the opposite sign to station 1591404.
Applying one uniform factor across the Kafue cascade is unsupported.
Subtracting the two gauge series cannot isolate natural incremental
inflow: the path between them includes Itezhi Tezhi reservoir and
the unmatched portions of the respective drainage areas.

The reproducible audit is validate_station_connectivity.py using the
cached recovered sampling coordinates and reservoir-aware topology.
The original station metadata and matching provenance are still needed
to verify observation locations and drainage-area compatibility before
considering any transfer. No correction is applied operationally.

### Original gauge metadata and historical inlet/outlet comparison

The original GRDC stations.csv and station_matching.csv confirm all 55
recovered sampling coordinates. All 55 satisfy the original matching
criteria (15 km search distance and 20% relative area tolerance).
The audited station table now also records the original reported areas,
matching distances and area errors.

| Gauge | GRDC area (km2) | GloFAS gauge area (km2) | Relative area error |
| --- | ---: | ---: | ---: |
| 1591404 Kafue Hook Bridge | 96239 | 95630.12 | -0.63% |
| 1591401 Kasaka | 153351 | 152314.75 | -0.68% |
| 1591403 Itezhi-Tezhi | 105672 | 106647.27 | +0.92% |

The third station lies one LDD cell (5.35 km) downstream of the Itezhi
Tezhi reservoir outlet. It therefore corresponds to routed release rather
than the upstream reservoir inlet. Its observations cover 1979-1991.
The Chishimba Falls gauge has no valid observations in the copied period.

The original Zambia historical GloFAS files were sampled at the three gauge
cells, the resolved plant outlets and directly contributing reservoir inlet
cells. The daily timestamps were shifted back one day; a complete native
daily time axis and finite non-negative samples were verified for every
year from 1979 through 2005. Summing the relevant inlet cells gives the
following same-model spatial comparisons (not observation-based transfer
validation):

| Gauge | Plant quantity | Period | Plant/gauge volume ratio | Daily correlation |
| --- | --- | --- | ---: | ---: |
| Kafue Hook Bridge | Itezhi Tezhi total inlet | 1979-2005 | 1.1704 | 0.99756 |
| Kasaka | Kafue Upper total inlet | 1979-2004 | 1.0014 | 0.99997 |
| Itezhi-Tezhi | Itezhi Tezhi outlet | 1979-1991 | 1.0002 | 0.99999 |
| Itezhi-Tezhi | Itezhi Tezhi total inlet | 1979-1991 | 0.9792 | 0.63697 |

Kasaka is a strong candidate proxy for total receiving flow at Kafue Upper,
not for its local incremental runoff. Hook Bridge represents a substantial
but incomplete part of the upstream catchment. The nearly identical
long-term volumes at the Itezhi-Tezhi gauge and the simulated inlet conceal
a substantial difference in temporal behaviour; the gauge should instead
be used to assess routed releases.

The zero-lag signed GloFAS difference between Kafue Upper total inlet and
Itezhi Tezhi outlet is negative on approximately 0.61% of days during
1979-1991 and 0.63% during 1992-2005. Its mean annual net volumes are 8.79
and 7.63 km3 respectively. This is not a validated non-negative local
inflow. No observational correction has been transferred to the
incremental runoff or reservoir-aware inlet series. The 2023 runoff
volume discrepancy is not resolved by these historical comparisons.


## Independent optimization and PyPSA-Zambia compatibility

A small reference LP using scipy.optimize.linprog with HiGHS consumes the
physical cascade interface without an energy-system modelling dependency.
It maximizes electricity value using explicit initial and terminal storage
volumes and pre-horizon release history. Storage, turbine releases and
spill are in cubic metres. The balance accounts separately for water
in transit at the end of the horizon and net reach attenuation.

The synthetic parallel-turbine fixture uses a shared reservoir with
1000 m3 usable storage, 2000 m3 of local input over three hourly steps,
a downstream run-of-river plant and 0.5 receiving-node delivery.
With zero lag the optimal value is 3.70; with a one-hour lag and
200 m3 of pre-period release the optimal value is 3.10, and 1000 m3
remains in transit at the end. Both balances close exactly.
No reference discharge is imposed as a fixed optimized release.

The two-resource compatibility fixture uses gross hydraulic conversions
of 0.001 and 0.002 MWh/m3, turbine efficiencies of 0.8, electrical
capacities of 0.6 and 1.6 MW, a one-hour delay, and receiving-time
delivery fractions of 0.3, 0.5 and 0.8. Both initial and terminal
storage are zero; pre-period release is zero. Three hourly local input
volumes at the upstream resource are 1000, 0 and 1000 m3; downstream
local input is zero. Electricity values are 1, 2 and 1 per MWh.

The actual PyPSA-Zambia functions add_cascade_hydro_reservoir and
connect_hydro_reservoirs were exercised using PyPSA 1.2.4 and HiGHS
1.15.1. Assigning the time-dependent gross head ratio times the
receiving-node delivery fraction to both the turbine's hydraulic
output coefficient and the spill link reproduces the independent
volume LP exactly:

| Hour | Upstream electricity (MWh) | Downstream electricity (MWh) |
| --- | ---: | ---: |
| 0 | 0.20 | 0.00 |
| 1 | 0.60 | 0.20 |
| 2 | 0.60 | 0.96 |

Optimal value: 3.36 in both formulations (sign reversed for the
PyPSA minimization objective). Upstream storage is 750, 0 and 0 m3.
The physical reference LP additionally reports 1000 m3 of post-period
transit and zero overall water-balance error.

PyPSA 1.2.4 multiplies the delayed release by the coefficient at the
receiving snapshot in its nodal balance. This is the required
convention for the delivery fractions exported here. Nonzero release
history requires an explicit initial-arrival representation; the
existing Zambia noncyclic delayed links alone do not provide this.
A shared reservoir with turbines at different heads requires a
common hydraulic reference head or a water-volume bus, rather than
independent per-plant storage units. This experiment validates the
formulation on synthetic data, not the physical assumptions or full
electricity-system integration. The Zambia repository was unchanged.

The optional solver example is solve_reference_cascade.py and the
module-environment regression is tests.hydro_optimization_checks.
No PyPSA dependency is introduced into the module.


## Physical-parameter hierarchy and dataset audit (2026-12-14)

Verified the published GloHydroRes v2 record (DOI 10.5281/zenodo.14526360,
CC BY 4.0), its README field names, and the companion paper (Shah et al.,
2025, DOI 10.1038/s41597-025-04975-0). The dataset has 7775 plants across
128 countries. Reported head and total reservoir volume are available
for 68.8% and 60.5% of records respectively, not necessarily as net head
or active storage. The CSV name is GloHydroRes_vs1.csv even for record
version v2. The published MD5 is 0d3fe5f74995e54ba2c26ff1ec15d316.
The actual CSV download and coverage against our inventories still
require network access.

The hierarchical implementation is reviewed plant-specific parameters
first, then explicitly configured estimates for missing parameters.
The three estimate parameters default to null. Reported head may be
multiplied by a user-selected fraction, a turbine efficiency can be
specified, and total reservoir volume may be multiplied by an assumed
usable fraction. These assumptions are marked as estimates, never as
observations. The shared-resource storage capacity uses reviewed values
before estimates from other members, never a sum. The spherical spatial
index preserves the exact matching criteria while avoiding a full
pairwise scan. A synthetic shared-resource check confirms that reviewed
storage of 700000 m3 takes precedence over a 500000 m3 estimate.

Other data sources investigated: JRC's European hydropower database
reports usable reservoir volume for some plants; the US ORNL HESC v2
database offers several storage-estimate levels. GRS (DOI
10.5281/zenodo.7855477) has monthly storage records for 7245 reservoirs
from 1999 to 2018; the observed range is not a measurement of full usable
storage. GDW/GRanD CAP_MIN is a lower reported capacity value, not
dead storage. None is automatically substituted for active volume.
No new country-specific adapters or arbitrary global default values
were introduced. GloFAS 5 migration is explicitly out of scope for
this module branch; the separate Zambia stacked development handles
that version.

### Real-hydrology optimization interface check

The reference LP was exercised on the three-resource Kafue chain with
existing Zambia model parameters (effective heads 40, 387, 173.3 m;
efficiency 0.9; hydraulic energy store capacities 360516, 1155330,
33975 MWh). The latter were converted to volumes using the module's
gross-head conversion at g=9.80665. These are legacy model assumptions,
not independently verified net heads or usable volumes. Initial and
terminal storage and pre-period releases were explicitly set to zero.
Constant unit electricity value and unscaled local inflow were used.
For lagged cases, the first available complete period was selected.
The exercise checks accounting and interface feasibility, not actual
electricity generation or calibration. Results:

| Source | Case | Timesteps | Local volume (km3) | Generation (TWh) | System balance error (m3) |
| --- | --- | ---: | ---: | ---: | ---: |
| GloFAS | zero lag | 365 daily | 37.354589 | 16.293063 | 1.79e-7 |
| GloFAS | 1 m/s | 360 daily | 37.073074 | 16.049955 | 1.58e-6 |
| ERA5 | zero lag | 168 hourly | 2.945155 | 0.312480 | 0 |
| ERA5 | 1 m/s | 168 hourly | 4.299494 | 0.310278 | 4.77e-7 |

The cases cover different time windows; do not use their generation
differences as a quantitative comparison of routing or data sources.
Positive-delay cases explicitly account for post-horizon water in
transit (146839135 and 2636947495 m3 respectively). The nonzero
initial-flow-history requirement in real operational models remains
a consumer decision. No observational correction or Zambia-specific
logic was added to the preprocessing workflow.

Regression checks in this development session: 76 offline pytest checks
and 25 module-environment geospatial/optimization checks passed. The
additional test files are retained locally and excluded via Git's local
exclude file; the tracked test and CI configuration is unchanged.
The interface schema and optional estimate DAG also pass without
external downloads. Full network-dependent integration remains pending.


### Live dataset check (14 December 2026)

The GloHydroRes CSV was downloaded and its MD5 matched the published
checksum. The file has 7778 rows (the actual downloaded record count
supersedes the figure previously quoted from the paper). Under the
current mutually unique 5 km / 20% capacity / technology matching
criteria, Zambia has six matched plants out of 14 (1288.8 MW of
3171.8 MW), four with reported head and three with total reservoir
volume. Japan has 11 matches out of 99 (2079 MW of 10690.50 MW);
all 11 have reported head and total volume. This is coverage of the
matching method, not an estimate of global dataset coverage. Automatic
operational parameters remain disabled. Poor matching coverage must
be investigated before relaxing criteria.

The actual Zambia EWDS v4 response to a January 2–31 request returned
January 3–February 1 valid_time labels. The module's native downloader
had the same erroneous request-date assumption; it now requests the
flow dates (January 1–December 31) and retains the existing one-day
shift when sampling. The local leap-year mocked test was corrected
to reproduce the observed response convention. No migration to v5
or alteration of existing stored hydrology was made.

### Hydraulic inventory coverage diagnostic

The downloaded GloHydroRes file contains 56 records labelled Japan and
14 labelled Zambia (including all source technology types). For the
88 unmatched Japanese model plants, 79 have no source plant within
5 km, five have nearby plants but none within the 20% capacity
tolerance, and four have nearby capacity-compatible plants but no
compatible technology. Increasing the search radius to 15 km while
retaining capacity and technology criteria yields no additional
eligible candidates for these 88 plants. Therefore the dominant issue
is source inventory coverage, rather than the spatial search algorithm.
Some nearby records are labelled pumped storage in the source but
reservoir in the input inventory. Such disagreements require inventory
review and do not justify weakening the technology criterion.

In Zambia, four of the eight unresolved plants have ambiguous
candidates or a shared source, two have technology disagreements,
one has a capacity disagreement and one lacks a nearby source record.
Kariba and Lusiwasi illustrate different shared-source ambiguities;
proximity alone cannot establish that plants use the same usable
storage. Retain the conservative matching thresholds and explicit
missing-parameter flags. Do not automatically widen the radius or
reuse an operational parameter from a neighbouring plant.

Per-plant diagnostics are stored locally under
results/validation/{JPN,ZMB}/hydraulic_matching_diagnostic.csv.

### Code simplification and local workflow verification

Following the review principle of extending existing utilities rather
than maintaining parallel implementations, signed GloFAS residuals
and effective water balance now use the same validated upstream arrival
calculation and routing setup. The redundant nested balance check was
replaced by one absolute/relative tolerance check. ERA5, GloFAS and
cascade inputs share routing-case labels. Dissolved incremental
catchments and ERA5 travel-time routing now use the same original
subbasin assignment. The module remains independent of PyPSA; no
country-specific reproduction of Zambia code is required. No new
dependencies, configuration fields, permanent tests or CI changes
were introduced in this review.

Real-data regression using the 2023 Zambia reservoir-aware LDD
topology and four routing cases (zero lag, 0.5, 1, 2 m/s) reproduces
all signed discharge and effective balance time series and summary
columns within rtol 1e-10 / atol 1e-6, including missing warm-up
values. All 66 local offline tests and 25 module-environment checks
passed. Six downstream Snakemake rules were actually executed using
cached topology, reservoir matching, sampled native discharge and
GloHydroRes inputs, with a temporary local launcher selecting the
already installed Pixi module Python (no environment deployment
or CI changes). The earlier attempt with the development Python
failed because it lacks xarray. The corrected execution completed
all six rules and reproduced the reference GloFAS outputs. It
correctly reported 13 incomplete hydraulic resources and one
unmapped occupied node. This is a downstream integration check,
not a complete network-dependent workflow run.

### Final simplification and remaining data limitations

The adaptive reference-level evaluator and final LDD snapping now
share the same point/reference-area match function. The search
thresholds and fallback behaviour are unchanged. Re-running the
113-plant combined Zambia/Japan inventory using the cached real
HydroBASINS reference areas and original GloFAS v4 static maps
reproduced the previous node assignments, downstream edges, snapping
statuses and chosen reference levels exactly. Japan remains at
level 10 (92/99 plants, 89.78% of capacity), Zambia at level 12
(14/14 plants, 100% of capacity).

The hydraulic attributes rule now uses the original user inventory
rather than the basin-adjusted coordinates. Physical asset matching
should not depend on a model's hydrological snapping or basin level.
It returns the same results as the earlier original-coordinate
coverage tests in both countries, and its DAG no longer requires
HydroBASINS or basin-adjustment jobs. Extra rows for original
conventional plants outside the final topology are harmless because
the cascade interface joins attributes by plant ID. Unrelated
comments on existing configuration entries were restored.

The grouped ERA5 Kafue routing was recomputed for the entire 2023
(35040 case/hour rows, three nodes) and matches the previous output
within rtol 1e-10 / atol 1e-5 m3; maximum routing volume residual
2.87e-5 m3. The native GloFAS downloader now requests a complete
calendar year per 5-degree spatial tile using atlite's existing
retrieve_data function, rather than twelve monthly requests. The
local leap-year test checks all 366 returned flow days with the
observed end-label convention. Actual annual retrieval of module
v4 data remains untested. No v5 migration is included.

A sensitivity run using the existing opt-in estimates (reported
head factor 0.95, turbine efficiency 0.9, usable volume fraction 0.5)
quantifies the coverage limitation. These numbers are illustrative,
not calibrated defaults:

| Inventory | Plant conversion and storage inputs present | Capacity (MW) | Total capacity (MW) |
| --- | ---: | ---: | ---: |
| Zambia | 4 / 14 | 1250 | 3171.8 |
| Japan | 11 / 99 | 2079 | 10690.50 |

In Zambia four of 13 hydraulic resources pass the parameter and
resource mapping checks (1250 MW). The remaining nine do not.
The Japan count is plant-level, before checking shared-resource
conflicts and full time-series readiness. No complete-country
optimization or observed generation calibration is claimed.

The 2023 Zambia reference model inventory itself lacks explicit
hydraulic head for most plants; reported dam height or existing
energy storage assumptions cannot be treated as measured net head
or usable reservoir volume. The existing CSV override interface
can accept additional verified plant data without adding country-
specific logic. The Wan et al. (2021) Global Hydropower Database
(DOI 10.6084/m9.figshare.11283758) has fewer reported head records
and is noncommercial; GloHydroRes already integrates that source
(see Shah et al., 2025, DOI 10.1038/s41597-025-04975-0). JRC's
European hydropower database includes usable storage for some
plants, but does not close the Zambia/Japan data gap. Do not add a
new mandatory data source or invent a general storage/head factor
solely to increase coverage.

Legacy compatibility: all original rule/function definitions in
powerplants.smk, downloads.smk and _utils.smk remain identical to
HEAD. The unmodified Montenegro integration workflow dry-run has
23 jobs, with no new topology, cascade or GloHydroRes dependency.
A complete official integration run is blocked by the sandbox's
lack of CDS credentials and network access. The standard pytest
fixtures also require these credentials even for offline interface
checks. Validate the interface directly and keep the original
fixtures/CI unchanged. No new test infrastructure is required.

Outstanding work: live full module workflow with authenticated
downloads; plant-specific physical parameter coverage and review
of unresolved shared resources; independent calibration and
electricity-system validation on complete real networks. GloFAS 5
remains exclusively in the separate Zambia development branch.


## Issue audit and consumer integration (14 December 2026)

Open module_hydropower issues: #26 river snapping, #27 hydro cascades,
#35 hydraulic head. Issue #26's existing independent-plant GloFAS profile
now uses the native selected cells when LDD topology is selected.
Daily mean rates are held constant over each flow day rather than
interpolated. The previous legacy atlite path remains the default.
The Zambia 2023 test covers 8760 hourly values for 14 plants and
reproduces daily flow volumes to numerical precision (float64
conversion before the hourly calculation). These profiles retain the
existing national energy normalisation and are not cascade-local
inflows. Shared-node water must be handled through the cascade interface.

Issue #27 is addressed at the preprocessing/data-interface level.
Operational validation in a complete energy-system model, including
run-of-river participation, shared storage, boundary conditions and
unresolved connections, remains pending. Model-independent LP checks
and cached downstream workflow runs do not constitute this validation.

For #35, the maintainer discussion and module_powerplants PR #50
agree on an optional reported head_m column and a separate dams file
with observed dam coordinates, without machine-learning imputation.
The module can now consume reported head_m and reviewed user parameters
without downloading GloHydroRes. Additional GloHydroRes matching is
opt-in (match_glohydrores, default false). Reported head is not silently
promoted to net head. The optional dam-location input and the proposed
hybrid legacy conversion (subtract physical generation from the national
target before calibrating the remainder) are not implemented. Coordinate
these changes with the authors of #50 rather than duplicating their
work. The proposed head/design-flow snapping in #35 is distinct from
the independently tested catchment-area approach in #26.

Two additional Snakemake rules were executed with the existing
Zambia topology and native discharge, using the temporary local
module-environment launcher: snapped GloFAS hourly profile and
inventory-only hydraulic attributes. Both passed without a GloHydroRes
file; a dry run with enrichment enabled requests that file. The 66
offline and 25 module checks also pass. No CI or permanent test
changes. Full live data retrieval and complete official integration
remain unverified. No new PR has been opened.

Suggested PR sequence (after local consumer integration):
1. Native GloFAS river snapping and profile extraction (#26).
2. Cascade topology, shared resources, incremental ERA5 runoff and
   routing (#27).
3. Reservoir-aware GloFAS extraction and effective local water balance
   (#27).
4. Optional local inflow bias correction (external factors).
5. Model-independent physical cascade interface; coordinate reported
   head and optional dam inputs with #35/#50. Review whether separate
   GloHydroRes rematching belongs here or in the inventory producer.

First validate a local module import in PyPSA-Zambia against the
existing historical cascade baseline with the same inventory and
parameters; change one hydrological assumption at a time. Then
integrate the reusable adapter and cascade optimisation formulation
in upstream PyPSA-Earth. Do not mix the pending GloFAS 5 branch with
this experiment. Compare shared-store handling, signed negative
residuals versus clipping, and noncyclic versus explicitly cyclic
travel-time boundaries. Keep bias calibration independent of
physical conversion and electricity generation targets.


## Consumer validation with PyPSA-Zambia (14 December 2026)

Scope decision: issue #35 is left to its existing contributors, including the
optional dam locations and hybrid conversion of legacy profiles. The duplicate
GloHydroRes matcher, downloader and associated scenario estimates have been
removed from the proposed module workflow. The matching experiment remains
only in ignored local validation results. The module consumes explicit
operational parameters from the inventory producer or model; it does not
impute head or infer usable storage. The existing per-quantity provenance
fields also permit documented estimates supplied by the consuming model.
The 91 offline checks still pass after this removal.

The local consumer uses the prepared 2023 Zambia network
`elec_s_10_ec_lv1.0_3h.nc` (reservoir-aware GloFAS v4, multiplier 0.175).
The actual plant inventory and operational parameter export were transferred
from the isolated Zambia sandbox into the module sandbox; the inventory
matches the cached hydrological data, including the explicit Kariba shared
resource identifier. Five real Snakemake rules executed on the cached
native hydrology and topology: hydraulic attributes, hydraulic resources,
GloFAS water balance, local inflow and physical cascade tables. No external
plant database was required. The temporary launcher selects the existing
module interpreter for scripts; the normal module environment and CI
are unchanged. Three Kafue resources have complete parameters, while the
remaining ten resources lack complete operational parameters. Lusiwasi
still has an unresolved shared-node assignment. This does not block the
closed Kafue subgraph.

For the three Kafue plants the existing head values are 40, 387 and
173.3 m (the last is the legacy dam-height fallback), efficiency 0.9,
and existing hydraulic storage capacities 360516, 1155330 and 33975 MWh.
Volumes are derived from those energy capacities, not measured active
storage. A local consumer script in Zambia's ignored
`results/validation/modelblocks/consumer.py` imports the module tables
and re-expresses the existing water components in units of 1000 m3 and
1000 m3/h. The first seven-day unit-equivalence test reproduces objective
and generation at all three plants to numerical precision. Both variants
needed identical diagnostic load shedding for that truncated cyclic week;
this is not a full historical validation.

The direct PyPSA 1.2.4/HiGHS solves of the entire prepared 2023 network
(2920 three-hourly snapshots, no additional workflow-specific constraints)
then give:

| Case | Itezhi-Tezhi (TWh) | Kafue Upper (TWh) | Kafue Lower (TWh) | Objective | Load shedding (MWh) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Existing hydraulic-energy formulation | 0.406882 | 6.287624 | 2.830626 | 173485600 approx. | 0 |
| Module zero-lag inflows, volume formulation | 0.399044 | 6.169434 | 2.777418 | 186677400 approx. | 0 |
| Module zero-lag, gravity-equivalent diagnostic | 0.406912 | 6.291072 | 2.832178 | 173115300 approx. | 0 |

The initial difference is almost entirely explained by Zambia's original
g = 10 m/s2 versus the module's 9.80665 m/s2. Multiplying only the diagnostic
module inflow by 10/9.80665 makes the annual hydraulic-energy input at the
three plants agree within 0.14%; annual cascade generation differs by only
about 0.05%. This normalization is only a comparison, not a recommended
hydrological calibration or a change to the module. Preserve the physical
gravity constant in future integration and treat the legacy multiplier
and gravity convention explicitly. The short 7–13 January test had
load shedding under the new profiles but not the baseline; both full-year
cases solve without shedding, so the short test is not representative
of annual operation.

For a positive-delay test, both module cases use the common valid 7 January
to 31 December period (359 days; 2872 three-hourly snapshots). The native
daily delay at 1 m/s is 120 h for the first edge, zero for the second
edge. Reservoir storage remains cyclic as in the original network; release
history is zero and transfers do not wrap. The source code of PyPSA 1.2.4
confirms its time-dependent link coefficient is evaluated at the receiving
snapshot, consistent with the module's delivery fraction.

| Case | Kafue generation (TWh) | Objective | Load shedding (MWh) |
| --- | ---: | ---: | ---: |
| Zero lag | 9.26238 | 176462800 approx. | 0 |
| 1 m/s | 9.26027 | 176618191 | 0 |

The maximum nodal water-balance residual over both cases is
1.72e-7 m3/h, including turbine, spill and storage flows.
No new physical calibration is inferred. The positive-delay test
requires actual initial release history for an observed boundary
condition; a zero-history assumption is used solely for this comparison.
Native daily resolution cannot resolve the second edge's sub-day delay.
This is a successful local consumer proof of concept for Kafue, not
yet a production Snakemake adapter or an all-Zambia validation.
The main Zambia branch and pending GloFAS 5 changes were not modified.
No commits or PRs have been made.
