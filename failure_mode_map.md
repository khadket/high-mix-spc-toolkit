# Failure-mode map

> **SIMULATED DATA.** Results quoted here come from the simulated lab in this repository.

For each step of the simulated powder synthesis line: what can go wrong, what it does,
how it would be detected, and what control would prevent or contain it. This is how I
would start the map for a real lab. It would then be checked and extended with the
people who run the equipment.

This is not an FMEA. It has no severity, occurrence or detection scores, because those
need a real lab's failure history and its view of what each failure costs.

**Status column:**

- **Tested:** the fault is injected in the simulation and the detection is scored
  against the ground truth on 20 seeds.
- **Built:** the detection exists in this code, but this fault is not simulated.
- **Proposed:** not built. This is how I would detect it, and the data it needs.

## Dispensing

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| Station drifts, for example powder building up at the dosing head | Every dose on that station is biased by a growing amount, too little to push any dose outside its 2% tolerance | Dose residuals (error divided by the noise expected for that dose size), charted per station with EWMA or CUSUM: 20 of 20 seeds, median 3 working days | Scheduled check-weight test and dosing head cleaning; keep the residual chart running between checks | Tested |
| Single gross dose error, for example a clog or a spill | One dose far off target | The station's own tolerance check; the Shewhart chart on dose residuals | Re-dispense; record the event | Built |
| Tolerance too tight for the smallest doses | At 0.12 g, about a quarter of doses fail the 2% tolerance on ordinary noise (14 of 45 on the headline seed), so the check raises false rejects | A capability index per dose size: 0.38 at 0.12 g against a usual target of 1.33, which a 2% tolerance reaches only above about 0.54 g | An absolute tolerance for small doses, or batch sizes that keep every dose above about 0.5 g | Proposed |
| Dose scatter grows, for example a draft or vibration at the balance | Composition less consistent from run to run | Moving range chart on dose residuals per station | Balance enclosure; check weights | Built |
| Wrong powder loaded in a station position | Wrong composition while every dose looks right | Recovered mass and particle size off the recipe's expectation for every run that used that position | Scan the container barcode when loading a station | Proposed |
| Powder picks up moisture in storage | Dispensed mass includes water, so the composition is short of target | Recovered mass below expectation across every recipe that uses that powder (the water leaves on firing) | Dry storage, a drying step, a limit on how long a container stays open | Proposed |

## Data upload

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| Wrong value reaches the database: decimal shift, target saved instead of the measurement, stale value saved again, transposed digits | The powder is right but the record is wrong, so every later analysis of that run is wrong | Reconciliation in SQL, station log against database: 160 of 160 across 20 seeds, at upload time, with a likely cause. Charts caught about half. | Upload straight from the instrument with no manual entry; run the reconciliation on every upload and hold records that fail | Tested |
| Record missing from the database, or a record with no station entry behind it | A run looks incomplete, or has a dose that never happened | The same reconciliation (anti-joins), checked by a unit test | Alert when a run has fewer doses than its recipe | Built |
| Clocks differ between instruments and the database | Records join to the wrong run; chart points are out of order | Compare each instrument's timestamps with the database receive time | Synchronize instrument clocks to one time source | Proposed |

## Mixing

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| Mixing too short or incomplete | Uneven powder, so the reaction is less complete and product properties scatter more | Chart the mix time logged for each run, per mixer (the runs table records it; it is not charted here). Particle size and recovery residuals grouped by mixer (they are charted per furnace zone, not per mixer). | Mixer timer that will not release the jar early | Proposed |
| Carry-over from the previous batch | Contamination of the next run | Needs phase or composition data; check residuals against the previous recipe in the same jar | Cleaning step, logged per run | Proposed |
| More powder than usual left on jar walls or media | Low recovered mass | Recovery residuals grouped by mixer | Standard recovery procedure for the jar | Proposed |

## Pressing

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| Pressure off setpoint, or a cracked pellet | Different contact between particles, so the reaction and the product change | Chart the pressure logged for each pellet (the runs table records it; it is not charted here); particle size residuals grouped by press | Press pressure limits that stop the press; visual check before loading | Proposed |
| Powder sticking to the die | Low recovered mass | Recovery residuals | Die cleaning between pellets | Proposed |

## Reaction (furnace)

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| A zone's thermocouple reads low, so the zone runs hot while the log looks normal | Coarser particles (about 8% for 15 °C here) for every run in that zone | Particle size residuals charted per zone with EWMA or CUSUM: 20 of 20 seeds, median 3 working days. The Shewhart chart caught it in 13 of 20. The furnace log cannot show it. | Check each zone's thermocouple against a calibrated reference on a schedule | Tested |
| Controller or heating element fault that the log does show | Zone temperature off setpoint | Furnace log: control thermocouple minus setpoint, charted per zone | Furnace controller alarms | Built |
| Wrong firing program for a run | Whole run fired at the wrong temperature or dwell | A SQL join of each firing's program against the program each run's recipe needs | Program chosen from the recipe by software, not by hand | Proposed |
| Dwell too short, so carbonates do not fully decompose | Recovered mass above expectation | Recovery residuals per zone | Dwell time logged and checked per firing | Built |

## Recovery

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| More powder than usual left in the crucible, or a spill | Low recovered mass, and possibly a smaller sample for characterization | Recovery residuals per zone (Shewhart chart) | Standard scraping procedure | Built |
| Balance error at recovery | Wrong recovered mass | Recovery residuals; check weights | Daily check-weight test, charted | Built |

## Sample tracking (unloading and labelling)

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| Two samples from one firing swap labels | Each sample's results are filed under the wrong recipe | Swap check: each sample's recovered mass and particle size should fit its own recipe, and fit after swapping. Named the right pair in 55 of 60 injected swaps; caught 98% of all 19,746 possible swaps, but only 25% between near-identical recipes. | Scan labels at unloading; record the crucible position map at loading | Tested |

## Characterization (particle size)

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| Analyzer drift or a bad calibration | Every particle size shifts, whatever furnace the sample came from | The same shift appearing in every zone's particle size residuals at once; better, residuals charted per analyzer | Measure a reference material every day and chart it | Proposed |
| Inconsistent sample preparation, for example dispersion | More scatter in particle size | Repeat measurements of the same sample; moving range chart of the repeat difference | Written preparation procedure; repeats on a set fraction of samples | Proposed |

## Across all steps

| Failure mode | Effect | How it is detected | Control | Status |
|---|---|---|---|---|
| A recipe's expected values are wrong | That recipe's residuals sit off zero, which causes false alarms or hides real faults | Residuals grouped by recipe: a lasting offset on one recipe but not others | Update expectations as runs of that recipe accumulate | Proposed |
| A brand-new recipe with no expected values yet | Its runs cannot be normalized | Flag runs whose recipe has no expectations | Run new recipes in a short qualification set first | Proposed |

## What the map points to

The faults that statistics handles badly are the ones where the data still looks
right: a swap between similar recipes, a wrong powder in a station position, a
thermocouple that reads wrong. Each of those has a cheap physical control (label
scanning, container barcodes, reference thermocouple checks). The charts and checks in
this repository are the second line, for faults that get past those controls.
