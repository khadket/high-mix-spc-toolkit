# High-mix SPC and data-integrity toolkit

> **SIMULATED DATA.** Every number in this repository comes from a simulator with a
> fixed random seed. No real lab data is used.

This is how I would approach process monitoring in a high-mix powder synthesis lab.
It is not a report of hands-on powder work.

**Try it in a browser:** the [daily check](https://khadket.github.io/high-mix-spc-toolkit/)
lets you pick any simulated day, edit its records or break something on purpose, and see
which problems the checks raise and what I would do about each. A reveal button shows what
was really injected. (Locally: open `docs/index.html`.)

## The problem

In a high-mix lab almost every run is a different recipe, so measurements vary a lot
on purpose: different doses, different batch sizes, different firing temperatures,
different particle sizes. The lab still needs to catch what it did not intend:

- equipment that drifts or fails (a dispensing station over-dosing, a furnace zone running hot)
- samples that get mixed up
- data that is wrong in the database even though the equipment did its job

Standard control charts assume one product with one stable mean. Point them at raw
high-mix data and they fail both ways at once: the limits are too wide to see real
faults, and the charts still alarm on normal recipe-to-recipe differences.

## Results at a glance

Twenty simulated data sets (seeds), each with the same four injected faults. Delays are
in working days from the start of the fault, as a median over the seeds that caught it.

| Method | Dispense drift caught | Hot furnace zone caught | Upload errors caught | False alarms per week (median) |
|---|---|---|---|---|
| Naive charts on raw values (any of the four chart types) | 2 to 8 of 20 | 5 to 11 of 20 | 0 to 2 of 160 | 8.6 to 23.8 |
| Normalized: Shewhart I chart | 20 of 20, in 4 days | 13 of 20, in 5 days | 89 of 160 | 1.3 |
| Normalized: I chart + Western Electric rules | 20 of 20, in 1 day | 20 of 20, in 2 days | 86 of 160 | 4.8 |
| Normalized: EWMA | 20 of 20, in 3 days | 20 of 20, in 3 days | 82 of 160 | 1.9 |
| Normalized: CUSUM | 20 of 20, in 3 days | 20 of 20, in 3 days | 81 of 160 | 1.8 |
| Reconciliation, station log vs lab database (SQL) | | | **160 of 160** | 0 |

Sample swaps: the swap check named the right pair in **55 of 60** injected swaps. On
every possible swap between two runs that shared a firing (19,746 of them), it caught 98%.

What this shows:

1. **Normalizing by recipe is what makes SPC work in a high-mix lab.** Charting each
   measurement's deviation from what its own recipe predicts, per piece of equipment,
   catches both lasting faults on every seed. The chart type barely matters if you
   skip this step.
2. **Run EWMA or CUSUM alongside the Shewhart chart.** The Shewhart I chart missed the
   hot zone on 7 of 20 seeds. EWMA and CUSUM caught it on all 20, at a modestly higher
   false alarm rate (1.8 to 1.9 a week against 1.3). The Western Electric rules are
   fastest but raise about 2.5 times the false alarms of EWMA.
3. **Data integrity is a join, not a chart.** Charts caught about half the upload
   errors, mostly the large ones. Comparing the station's own log with the lab
   database caught all of them at upload time, with a likely cause for each.
4. **Swaps between near-identical recipes are invisible to statistics.** When two
   recipes' expected recovered masses are within 3% and particle sizes within 10%,
   the swap check catches only 25%. That gap needs a physical control, such as
   scanning labels at unloading.

![SIMULATED DATA. DISP-2 dispensing drift: raw chart vs normalized charts](figures/fig1_dispense_drift.png)

*Figure 1 (one seed). Top: a Shewhart chart of raw dispensed mass cannot see the drift,
and its signals are just large doses. Below: the same doses as recipe-normalized
residuals, where the drift shows up, and an EWMA that catches it.*

![SIMULATED DATA. Working days to detect each lasting fault, across 20 seeds](figures/fig4_seed_delays.png)

*Figure 4. Days to detect each lasting fault, one dot per seed. Normalized methods in
blue, naive in gray.*

[Figure 2](figures/fig2_hot_zone.png) shows the hot furnace zone: its log looks
normal because the thermocouple itself reads low, and only the product shows the
fault. [Figure 3](figures/fig3_swap_check.png) shows the swap check.

For the full pipeline step by step, with worked examples and intermediate tables, see
the [walkthrough](walkthrough.md). For every process step's failure modes, including
the ones not simulated here, see the [failure-mode map](failure_mode_map.md).

## Approach

### The simulated lab

- 8 weeks, 480 runs, 40 recipes built from 12 common carbonate and oxide powders.
  A few recipes run often and most run rarely.
- Six steps per run, with noise at each one: dispensing (two stations), mixing,
  pressing, firing (two furnaces with three zones each), recovery, and particle size
  measurement.
- Stored in SQLite: recipes, runs, the dispensing station's own log, the uploaded
  records, the furnace log, and characterization results.
- Four injected faults, recorded in ground-truth tables:

| Fault | What happens | Why it is hard |
|---|---|---|
| Dispense drift | DISP-2 over-doses by a growing amount, reaching 0.75% of target | too small to push any dose outside its 2% tolerance |
| Hot furnace zone | FURN-1 zone 3 runs 15 °C hot because its thermocouple reads low | the furnace log looks perfect |
| Sample swaps | two crucibles from one firing get each other's labels (3 times) | every record looks valid |
| Upload errors | the station dispensed correctly but the database got a wrong value (8 times, 4 kinds) | some errors are under 1 mg |

Every noise level and fault size is set in [src/config.py](src/config.py), with the
reason next to it. None comes from a datasheet: they are plausible values, sized so
that the choice of method matters.

### Detection

- **Recipe-normalized residuals, charted per equipment.** Each dose is compared with
  its target and divided by the noise expected for its size (a variance model fitted
  to baseline data by maximum likelihood). Recovered mass is compared with what the
  recipe's chemistry predicts. Particle size is compared with the recipe's expected
  value on a log scale. This is the short-run SPC idea of deviation from nominal and
  standardized charts.
- **Charts:** Shewhart I-MR, EWMA and CUSUM, plus the Western Electric rules. Limits
  come from a two-week baseline. EWMA and CUSUM are tuned to the same false alarm rate
  as the Shewhart chart (about one per 370 points on clean data, checked by
  simulation), so their speed can be compared fairly.
- **Reconciliation in SQL:** joins and anti-joins between the station log and the lab
  database find mismatched, missing and orphan records. A window function helps label
  the likely cause: decimal shift, target saved instead of the measured value, stale
  value, or transposed digits.
- **Swap check:** each sample's recovered mass and particle size should agree with its
  own recipe. A pair of runs from the same firing is flagged when it is very unlikely
  as labelled and looks normal once swapped (chi-square tests).

### Evaluation

- Detection code never reads the ground truth. A test fails if it tries.
- Every data set has a **fault-free twin** with identical noise. Every signal on the twin
  is a false alarm. A signal on the faulty data only counts as a detection if the twin
  doesn't raise the same signal. Without this rule, a chart that alarms constantly
  would look fast at "detecting" anything.
- The whole pipeline is repeated on 20 seeds, and the swap check is tested on every
  possible swap.

## Limitations

- **The data is simulated.** Results are only as realistic as the assumptions, which
  are written down in `src/config.py` and [LEARNING.md](LEARNING.md).
- **The noise is idealized.** It is normal and independent. Real labs have correlated
  noise (a humid day), heavier tails, instruments that drift, and missing records, so
  these results are a best case.
- **The faults are sized to be findable.** Smaller faults take longer for every method.
- **Recipe expectations are assumed to exist and be nearly right.** They are slightly
  off here, which already pushes false alarms above the textbook rate (1.3 to 1.9 a week
  against about 0.9). A real lab would update them as runs accumulate.
- **Not covered:** brand-new recipes with no expected values, and updating control
  limits over time.

To run this on a real lab I would need recipe expectations with some idea of their
uncertainty, equipment IDs and timestamps on every record, the instruments' own raw
logs alongside the database copy, and a baseline period the lab agrees was normal.

## Run it

```
pip install -r requirements-dev.txt
python src/evaluate.py --rebuild   # builds the database and its fault-free twin, scores every detector
python src/evaluate_seeds.py       # repeats everything on 20 seeds, tests every possible swap (about 4 min)
python src/figures.py              # writes figures/
python src/report.py               # writes walkthrough.md
python src/export_web.py           # writes docs/data.js for the interactive page
python -m pytest                   # runs the tests
```

Tested with Python 3.14, numpy 2.4, pandas 3.0, scipy 1.18, statsmodels 0.14 and
matplotlib 3.11. pytest is only needed for the tests.

## Layout

| Path | Contents |
|---|---|
| `src/config.py` | every simulation setting, each with its reason |
| `src/simulator.py` | the simulated lab: recipes, schedule, six process steps, injected faults |
| `src/database.py`, `sql/schema.sql` | SQLite schema and loader |
| `src/monitor.py`, `src/detectors.py` | chart points (raw and recipe-normalized) and the chart math |
| `src/reconcile.py`, `sql/checks/` | the reconciliation and other SQL checks |
| `src/swaps.py` | the sample swap check |
| `src/evaluate.py`, `src/evaluate_seeds.py` | scoring against the ground truth, on one seed and on 20 |
| `src/figures.py`, `src/report.py` | the figures and the walkthrough report |
| `docs/`, `src/export_web.py` | the interactive daily check (a static page for GitHub Pages) and its data export |
| `results/` | result tables (`detection_summary.md` for one seed, `robustness.md` for 20) |
| `tests/` | tests for the simulator, database, detectors and evaluation |
| `walkthrough.md` | the pipeline step by step on one data set (generated) |
| `failure_mode_map.md` | failure modes, effects, detection and controls for each process step |
| `LEARNING.md` | plain explanations of every method, with interview questions |
| `summary.md`, `video_outline.md` | a one-page summary and a short video script |
