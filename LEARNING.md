# LEARNING

> **All data in this project is SIMULATED.** Nothing here comes from a real lab.

This file explains every method in the project in plain terms. Each part ends with
likely interview questions and answers you can check yourself against. A new part is
added at each milestone.

- [Part 1. The simulated lab](#part-1-the-simulated-lab) (Milestone 1)
- [Part 2. The database](#part-2-the-database) (Milestone 1)
- [Part 3. Interview questions for Milestone 1](#part-3-interview-questions-for-milestone-1)
- [Part 4. Detection methods](#part-4-detection-methods) (Milestone 2)
- [Part 5. Results and how to read them](#part-5-results-and-how-to-read-them) (Milestone 2)
- [Part 6. Interview questions for Milestone 2](#part-6-interview-questions-for-milestone-2)
- [Part 7. The failure-mode map](#part-7-the-failure-mode-map) (Milestone 3)
- [Part 8. Interview questions for Milestone 3](#part-8-interview-questions-for-milestone-3)

To see every step run on one data set with real numbers, read
[walkthrough.md](walkthrough.md) alongside this file.

---

## Part 1. The simulated lab

### 1.1 Why simulate at all

You can't score a detector without knowing the truth. With real data you never know
for certain which runs were faulty, so you can't say how fast a method caught a
problem or how many of its alarms were false. A simulator lets you inject faults of a
known size at a known time and then measure both.

The cost is that results are only as realistic as the assumptions. That is why every
assumption is written down (section 1.6) with its reason.

### 1.2 One run, step by step

A run is one recipe made once, as one labelled sample.

| Step | Equipment | What gets recorded | Table | Normal noise |
|---|---|---|---|---|
| 1. Dispensing | DISP-1, DISP-2 | target and dispensed mass of each powder | `dispense_log`, `uploaded_records` | sd = 2 mg floor combined with 0.3% of target |
| 2. Mixing | MIX-1, MIX-2 | mixer, mix time | `runs` | mass loss mean 0.6%, sd 0.2% |
| 3. Pressing | PRESS-1 | press pressure | `runs` | mass loss mean 0.3%, sd 0.1%; pressure sd 2 MPa |
| 4. Reaction | FURN-1, FURN-2, 3 zones each | setpoint, thermocouple mean and max, dwell | `furnace_log` | thermocouple held within sd 0.7 C; crucible sd 2 C from the thermocouple; fired mass scatter sd 0.25% |
| 5. Recovery | balance | recovered mass | `runs` | handling loss 0.5% to 2.5% depending on recipe, sd 0.4% per run |
| 6. Characterization | PSA-1 (particle size analyzer) | D50 particle size | `characterization` | powder scatter 4% and analyzer repeatability 3% |

**The lab's day.** Twelve runs a day, five days a week, for eight weeks: 480 runs.
Each furnace fires once a day (overnight) with six crucibles, two per zone. All
crucibles in a firing share one temperature program, so each night's furnace load is
made up of recipes that use the same program. Samples are unloaded, weighed and
measured the next working day.

**The recipe mix.** 40 recipes, each with 2 to 4 powders from a list of 12 common
carbonates and oxides. Some recipes run often and most run rarely: in this data set
the busiest recipe runs 45 times, 10 recipes run fewer than 5 times, and 5 never run.
This is what "high-mix" means in practice. Most recipes never build up enough history
to have their own control chart.

### 1.3 The mass balance

Recovered mass follows from what went in:

```
recovered = m_in x (1 - mixing loss) x (1 - pressing loss) x Y_theo x (1 + firing scatter) x (1 - handling loss)
```

`Y_theo`, the theoretical yield, is the fraction of mass left after the carbonates
give off CO2:

```
Y_theo = sum(m_i x (1 - f_i)) / sum(m_i)
f_i    = 44.01 / (molar mass of precursor i)   for a carbonate that releases one CO2
f_i    = 0                                     for a stable oxide
```

Example: Li2CO3 -> Li2O + CO2. f = 44.01 / 73.89 = 0.596, so 1 g of Li2CO3 leaves
0.404 g after firing.

Divide the recovered mass by `m_in x Y_theo` and the recipe's chemistry and batch
size drop out. What's left is the **recovery fraction**, about 0.97 to 0.99 for every
recipe. This is the core idea of Milestone 2: compare each run with what its own
recipe predicts, not with the average of all runs.

Notice that the lab computes `m_in` from the *uploaded* masses, because those are
the masses it has on record. If an uploaded mass is wrong, the recovery fraction looks
wrong too. That cross-check is one reason upload errors are catchable.

### 1.4 Why particle size is handled on a log scale

D50 ranges from 1.5 to 15 um across recipes. Its scatter scales with its size: 5% of
a 2 um powder is 0.1 um, and 5% of a 12 um powder is 0.6 um. Taking logs turns "5% of
whatever the size is" into a constant 0.05, so one set of control limits works for
every recipe. The residual `log(measured / expected)` reads directly as a fractional
deviation: 0.08 means about 8% high.

### 1.5 The four injected faults

| Fault | Where and when | Size | What it looks like in the data | Why this size |
|---|---|---|---|---|
| a. Dispense drift | DISP-2, start of week 4 to start of week 7 (recalibrated) | over-dose grows 0.05% of target per working day, reaching 0.75% | DISP-2 doses creep high, by too little to push any dose outside the 2% operator check | stays inside the specification limit, so only a trend chart can see it |
| b. Hot zone | FURN-1 zone 3, start of week 5 to Thursday of week 7 | +15 C | furnace log looks normal; D50 in that zone about 8% high | about 1.4 sigma of D50 noise (0.075 on log scale against a total sd of about 0.055): slow for a Shewhart chart, quick for EWMA or CUSUM |
| c. Sample swap | 3 firings (weeks 3, 5 and 8) | two labels exchanged | each run's recovered mass and D50 belong to the other run's recipe | always between different recipes, since a same-recipe swap changes nothing |
| d. Upload error | 8 records, weeks 3 to 8 | 2 each: transposed digits, decimal shift, target saved instead of measured value, previous dose saved again | `uploaded_records` disagrees with `dispense_log` for that dose | from large (decimal shift, 10x) to tiny (target saved, 0.5 mg in one case) |

The hot zone fault deserves a closer look. The controller holds the *thermocouple
reading* at setpoint. If the thermocouple starts reading 15 C low, the controller adds
heat until the reading is back at setpoint, so the zone actually runs 15 C hot. The
furnace log shows only the reading, so it looks perfect. The only evidence is in the
product.

Fault sizes are set relative to the noise, so that the choice of method matters. Be
ready to say so: "I sized the faults to sit where the choice of method makes a
difference. In a real lab I'd size them from the lab's own incident history."

### 1.6 Modeling choices and reasons

None of these values come from a datasheet or a real lab. They are plausible orders of
magnitude, set so that each one can be defended. All of them live in `src/config.py`.

| Choice | Value | Reason |
|---|---|---|
| Calendar | 40 working days, 12 runs a day | 480 runs: a 2 week baseline plus several weeks with faults and recovery |
| Baseline (Phase I) | first 10 days fault free | control limits are set from data believed to be in control, then applied to new data |
| Furnaces | 2 furnaces x 3 zones x 2 crucibles, one firing a day | multi-hour dwells mean one overnight firing per furnace per day |
| Programs | 900, 1000, 1100, 1200 C with 6 to 12 h dwell | a firing can only run one program, so scheduling groups recipes by program |
| Recipe size | 2 to 4 powders, 2, 5 or 10 g batch, each powder at least 5% | gram-scale screening batches; smallest dose 0.1 g |
| Recipe popularity | flat Dirichlet weights | a few popular recipes and a long tail of rare ones |
| Dispense noise | sd = sqrt((2 mg)^2 + (0.3% of target)^2) | the 2 mg floor dominates small doses, the 0.3% term dominates large ones; 3 sigma is about 1% at gram scale |
| Dispense tolerance | 2% of target | a specification limit for each dose, separate from control limits |
| Mixing loss | mean 0.6%, sd 0.2% | powder left on jar walls and media |
| Pressing loss | mean 0.3%, sd 0.1% | powder sticking to the die |
| Firing scatter | sd 0.25% of fired mass | incomplete decomposition, moisture pick-up on cooling |
| Furnace control | sd 0.7 C on the thermocouple, sd 2 C crucible to thermocouple | controllers hold their sensor tightly; position within a zone varies more |
| Handling loss | 0.5% to 2.5% by recipe, sd 0.4% per run | fine or sticky powders leave more behind in the crucible |
| D50 temperature effect | log(D50) rises 0.005 per C | powders coarsen when fired hotter; about 0.5% per C |
| D50 noise | 4% powder scatter, 3% analyzer repeatability | analyzer repeatability is tighter than real batch-to-batch scatter |
| Expected values are estimates | recovery off by sd 0.2 points, log(D50) by sd 0.02 | stored expectations come from a few development runs, so they are never exact |
| Upload error minimum | at least 0.5 mg change | a "wrong" value smaller than the balance resolution is not an error |

### 1.7 Reproducibility: one seed, separate streams

The whole data set comes from one seed (`20260302`). Rerunning `src/build_data.py`
gives exactly the same table contents every time.

The seed feeds six separate random streams: recipes, schedule, dispensing, process,
measurement and faults. Turning faults off changes only the faults stream, so the
**fault-free twin** (`--no-faults`) has exactly the same normal noise as the faulty
data set. Any difference between the two is caused by a fault and nothing else. The
tests use this to check that each fault touches exactly the records the ground truth
says it does. Milestone 2 can use the twin to measure false alarm rates.

---

## Part 2. The database

### 2.1 Tables

| Table | One row per | In a real lab, written by |
|---|---|---|
| `precursors` | powder | lab setup |
| `recipes` | recipe, with expected outcomes | process development |
| `recipe_components` | powder in a recipe, with target mass | process development |
| `runs` | run (one labelled sample) | the lab's scheduling and sample tracking |
| `dispense_log` | dose, as the station measured it | the dispensing station |
| `uploaded_records` | dose, as the lab database holds it | the upload from station to lab database |
| `furnace_log` | firing per zone | the furnace controller |
| `characterization` | D50 measurement, keyed by sample label | the particle size analyzer |
| `truth_*` | ground truth | the simulator only |
| `sim_metadata` | setting | the simulator (data origin, seed, full config) |

### 2.2 Keys

- A **primary key** identifies a row uniquely: `run_id` in `runs`.
- A **composite key** uses more than one column: `furnace_log` is keyed by
  `(firing_id, zone)`, because one firing has three zone records.
- A **foreign key** says that a value must exist in another table: every
  `runs.recipe_id` must be a real recipe, and every `(firing_id, zone)` in `runs` must
  have a furnace log row. SQLite checks this on insert when foreign keys are on.
- A **unique constraint** blocks duplicates that aren't the key: `uploaded_records`
  can hold only one record per `(run_id, precursor)`.

**Why the furnace log is stored per zone, not per sample.** The thermocouple reading
belongs to the zone, and two crucibles share it. Storing it on every run would copy it,
and copies can drift apart. Storing each fact once and joining when you need it is
called **normalization**.

### 2.3 Two records of every dose

`dispense_log` is what the station itself measured. `uploaded_records` is what reached
the lab database. In a real lab these take different paths: an instrument export on
one side, an upload script or manual entry on the other. Usually they agree.
Keeping both is what makes a **reconciliation** possible: join them and flag every
dose where they disagree. That is the data-integrity half of this project.

The two tables have different keys (`dispense_id` versus `record_id`), as two separate
systems would. To match them you join on what the dose *is*, the pair
`(run_id, precursor)`. This kind of key is called a **natural key**.

### 2.4 Ground truth is kept apart

The `truth_*` tables record what the simulator injected. Detectors must never read
them. If a detector could see the answer key, its scores would mean nothing. This is
the same idea as keeping a test set apart in machine learning (avoiding **leakage**).
Only the evaluation step reads them.

### 2.5 STRICT tables and CHECK constraints

By default SQLite will store any value in any column: text in a number column, for
example. `STRICT` tables refuse values of the wrong type, and `CHECK` constraints refuse
impossible values, such as a negative mass or a yield above 1. Bad data is rejected
when it is written, not discovered later. One of the tests tries to write text into
`recovered_mass_g` and expects it to fail.

### 2.6 Queries to try

Open the database from Python:

```python
import sqlite3, pandas as pd
con = sqlite3.connect("data/lab.db")
pd.read_sql_query("SELECT * FROM runs LIMIT 5", con)
```

How unevenly are recipes used?

```sql
SELECT recipe_id, COUNT(*) AS n_runs
FROM runs
GROUP BY recipe_id
ORDER BY n_runs DESC;
```

Each run with its furnace zone reading (a join on a composite key):

```sql
SELECT r.run_id, r.recipe_id, f.furnace_id, r.zone, f.setpoint_c, f.tc_mean_c
FROM runs AS r
JOIN furnace_log AS f
  ON f.firing_id = r.firing_id AND f.zone = r.zone
LIMIT 10;
```

---

## Part 3. Interview questions for Milestone 1

**Q1. Why simulated data instead of a public data set?**
To score a detector I need to know exactly which runs were faulty and when each fault
started. Real data doesn't come with that. I'm also not aware of a public data set
for a high-mix powder lab with labelled faults. The limitation is that results depend
on my assumptions, so I wrote every assumption down and made each one easy to change.

**Q2. How did you choose the noise levels?**
Plausible orders of magnitude, not values from a datasheet. What matters more is how
they compare with each other and with the fault sizes. In a real lab I'd take them from
a measurement system study (gauge R&R) and from a baseline period of the lab's own
data.

**Q3. What does "high-mix" do to SPC?**
Classic SPC assumes one product with one stable mean, and charts that product over
time. In a high-mix lab every run can be a different recipe, so raw values jump around
by design. A chart of raw values puts intended recipe differences and unintended
faults into one spread, and its limits become too wide to see real problems. Charting
each recipe separately doesn't work either, because most recipes have only a few runs.
The fix is to chart each run's deviation from what its own recipe predicts, grouped by
equipment. Milestone 2 builds that.

**Q4. What is the difference between a specification limit and a control limit?**
A specification limit is a requirement for an individual item, for example "each dose
within 2% of target." A control limit comes from the process's own variation, usually
3 sigma from the mean, and tells you whether the process has *changed*. A process can be
inside spec but out of control, like the dispense drift here, which on its own never breaks
the 2% tolerance. It can also be in control but out of spec, when it is stable but too
variable for the requirement. This simulation has a case of that: the smallest doses
(0.12 g) are in control, yet about a quarter of them fail the 2% tolerance on ordinary
noise (14 of 45 on the headline seed). Their capability index, Cpk = distance from the
mean to the nearer tolerance limit / (3 sigma), is 0.38. The usual target is 1.33,
which a 2% tolerance reaches only for doses above about 0.54 g. The fix is a tolerance
suited to small doses, or batches that avoid them, not a control chart.

**Q5. How can a furnace zone run hot while its log says it's at setpoint?**
The controller controls the thermocouple reading, not the actual temperature. If the
thermocouple reads low, for example from ageing or a damaged junction, the controller
adds heat until the reading matches setpoint. The log shows only the reading. You catch
it from the product (here, particle size by zone), from an independent check
thermocouple, or from periodic temperature surveys.

**Q6. Why is the furnace log stored per zone and not per sample?**
Two crucibles share one zone thermocouple. Storing the reading once and joining on
`(firing_id, zone)` means it can't be copied inconsistently. That's normalization.

**Q7. Why keep the station's log separate from the uploaded record?**
Two independent records of the same event let you check one against the other. If you
keep only the uploaded value, a transcription error becomes the truth with nothing to
catch it. Data-integrity guidance often uses ALCOA: data should be Attributable,
Legible, Contemporaneous, Original and Accurate. The station log is the original
record. The uploaded record is a copy that has to match it.

**Q8. Every record of a sample swap looks valid. How can you detect it?**
Each sample carries several signatures that should agree with its recipe: recovered
mass compared with dispensed mass and chemistry, and D50 compared with the recipe's
expected D50. After a swap, both runs disagree with their recipes in opposite
directions, and swapping them back fixes both. The limit: a swap between two very
similar recipes leaves no signature.

**Q9. Why do faults only start after week 2?**
The first two weeks are Phase I, the baseline used to set control limits. If a fault
were in the baseline, it would widen the limits and hide itself. In a real lab you
would review the baseline period and remove known incidents before setting limits.

**Q10. You fixed the random seed. Isn't that cherry-picking?**
A fixed seed makes the results reproducible: anyone can rerun and get the same
numbers. Cherry-picking would mean trying seeds until the results look good. The
guard is to fix the seed before looking at results, and to check that conclusions
hold on other seeds. I did both: the seed was fixed in Milestone 1, before any
detector existed, and Part 5.3 reruns everything on 20 other seeds.

**Q11. What would make the simulator more realistic?**
Correlated noise (a humid day affecting every dose), dispense difficulty that depends
on the powder's flowability, slow drift in the analyzer itself, operator effects,
missing or late records, and heavier tails than the normal distribution. Each of these
would make detection harder, so the results here are a best case.

---

## Part 4. Detection methods

The code is in `src/`: `monitor.py` builds chart points, `detectors.py` holds the
chart math, `reconcile.py` and `swaps.py` are the two data checks, and
`evaluate.py` scores everything. `sql/checks/` holds the SQL.

### 4.1 Why raw charts fail in a high-mix lab

Take DISP-2. Its doses range from 0.1 g to 7.7 g, because different recipes call for
different amounts. A Shewhart chart of raw dispensed mass, with limits from the
baseline, has a center of 1.7 g and limits from -1.7 g to 5.2 g. The drift adds 0.75%
to a dose at its worst: about 13 mg on a typical dose, against limits 6.9 g apart. It
is invisible.

The same chart still alarms, because a 7.7 g dose is above 5.2 g. Those alarms are
intended recipe variation, not faults, and they happen whether or not anything is
wrong. So a raw chart in a high-mix lab fails in both directions at once: its limits
are too wide to see real faults, and it cries wolf on normal recipe differences. On
the fault-free twin, the four naive methods raise 5 to 23 false alarms a week.
People learn to ignore a chart like that.

### 4.2 Recipe-normalized residuals

The fix is to chart how far each measurement is from what its own recipe predicts,
not the measurement itself. This is the short-run SPC idea known as
**deviation from nominal** (chart x minus its target) and, when the noise also
differs between products, the **standardized** chart (divide by each product's
expected sd as well). Montgomery's *Introduction to Statistical Quality Control*
covers both under short production runs.

| Metric | Raw value (naive) | Residual (normalized) | Charted per |
|---|---|---|---|
| Dispensing | dispensed mass (g) | (dispensed - target) / sd(target) | station |
| Recovery | recovered mass (g) | recovered / expected recovered - 1 | furnace zone |
| Particle size | D50 (um) | log(D50 / recipe's expected D50) | furnace zone |
| Furnace | thermocouple mean (C) | thermocouple mean - setpoint | furnace zone |

**Why per equipment, not per recipe.** Faults live in equipment: a drifting station
or a hot zone affects every recipe that passes through it. Once each point is
expressed relative to its own recipe, all recipes through one station can share one
chart. That chart gets about 18 points a day instead of one point every few weeks.

**The dispense noise model.** Dose error grows with dose size, so a 10 mg error is
alarming on a 0.2 g dose and normal on an 8 g dose. The model is
`sd(target) = sqrt(a^2 + (b x target)^2)`, fitted to the baseline doses by
**maximum likelihood**: treat each dose error as normal with the sd the model gives
it, and choose the a and b that make the observed errors most likely. The fit gives
a = 2.1 mg and b = 0.32%. The simulator's true values are 2.0 mg and 0.30%, so the
method recovers them. (A first attempt with plain least squares on squared errors
gave 3.1 mg. Large doses dominate that fit and swamp the small-dose floor. Maximum
likelihood weights every dose properly.)

**What normalization assumes.** It only works as well as the recipe expectations. The
expected recovery and D50 in the recipes table are estimates from development runs,
so they carry small errors. Section 5.2 shows what that costs.

### 4.3 Phase I: setting the limits

Each chart's limits come from the first two weeks (the baseline):

- **center** = the baseline mean of the stream
- **sigma** = MR-bar / 1.128, where MR-bar is the average moving range, the average
  of |x_i - x_(i-1)|

Why use the moving range instead of the standard deviation? If the baseline contains a
slow shift, the standard deviation absorbs it and the limits widen. The moving range
only compares neighbours, so it mostly measures short-term noise. That is the
standard estimate for an individuals chart. The 1.128 (called d2) converts the average
range of two normal values into sigma.

For normalized residuals, the moving ranges of all streams of one metric are pooled
into one sigma. For example, all six furnace zones share one D50 sigma, from 120
baseline points instead of 20. Pooling is valid because normalized residuals are on
the same scale everywhere. It is not valid for raw values, so the naive charts use
each stream's own sigma.

Every chart then works in **z units**: z = (x - center) / sigma. Naive and normalized
charts use the same chart math, and differ only in what x is.

### 4.4 The charts

**I chart (Shewhart individuals).** Plot each z. Signal if |z| > 3. Simple and good at
large sudden changes, slow on small ones. On normal data a false alarm comes about
once every 370 points.

**MR chart.** Plot the moving range. The upper limit is 3.267 x MR-bar (3.267 is
called D4). It watches spread, not level. It appears in Figure 1 as the "MR" half of
I-MR, but it is not counted in the evaluation, for two reasons. None of the faults
change spread. And moving-range points overlap (each point shares a value with the
previous one), so the chart raises false alarms at about 0.9% per point, well above
the I chart's 0.27%.

**Western Electric rules.** Extra patterns on the same I chart:
1. one point beyond 3 sigma;
2. 2 of 3 points in a row beyond 2 sigma, on the same side;
3. 4 of 5 points in a row beyond 1 sigma, on the same side;
4. 8 points in a row on the same side of the center line.

Rules 2 to 4 catch small shifts that never cross 3 sigma. The price is false alarms:
with all four rules, a false alarm comes about once every 92 points instead of 370.

**EWMA (exponentially weighted moving average).**
`stat_i = lambda x z_i + (1 - lambda) x stat_(i-1)`. Each new point gets weight
lambda (0.2 here) and older points fade geometrically. Averaging cancels noise, so a
small steady shift builds up in the statistic. The limits are
`L x sqrt(lambda / (2 - lambda) x (1 - (1 - lambda)^(2i)))`. They start narrow and
settle at L x 0.333 for lambda = 0.2.

**CUSUM (cumulative sum).** Two running sums:
`upper_i = max(0, upper_(i-1) + z_i - k)` and
`lower_i = max(0, lower_(i-1) - z_i - k)`. Each point adds its excess over an
allowance k (0.5 sigma). Noise keeps knocking the sums back to zero; a real shift
makes one of them climb. Signal when a sum passes h (4.77). k = 0.5 tunes the chart
for a 1 sigma shift.

**Restart after a signal.** EWMA, CUSUM and the Western Electric rules restart after
every signal, as a lab would after investigating. One problem then counts as one
signal, not a long string of flagged points.

**A fair comparison.** L = 2.86 for EWMA and h = 4.77 for CUSUM are chosen so that all
three charts have about the same false alarm rate on clean data. Then speed can be
compared fairly. I checked this by simulation, using the exact code in
`detectors.py` on hundreds of thousands of normal points. The table gives the
**average run length (ARL)**: the average number of points until a signal.

| Shift in the mean | Shewhart I chart | + Western Electric rules | EWMA | CUSUM |
|---|---|---|---|---|
| none (false alarm) | 354 (theory 370) | 92 | 375 | 392 |
| 0.5 sigma | 156 | 27 | 35 | 35 |
| 1 sigma | 43 | 9.2 | 8.8 | 9.9 |
| 1.5 sigma | 15 | 4.9 | 4.3 | 5.5 |
| 2 sigma | 6.3 | 3.1 | 2.7 | 3.9 |

Read across the 1 sigma row: EWMA and CUSUM find a 1 sigma shift about 5 times
faster than the I chart, with no more false alarms. The Western Electric rules are as
fast, but they raise 4 times the false alarms. This table is the theory behind
the evaluation in Part 5.

### 4.5 Reconciliation (SQL)

`sql/checks/reconcile.sql` compares every dose in the station's log with the lab
database:

- an **inner join** on `(run_id, precursor)` finds doses where both records exist
  and the masses disagree by more than half the balance resolution (0.05 mg);
- a **left join keeping only unmatched rows** (an anti-join) finds doses never
  uploaded, and the reverse finds uploads with no dose behind them;
- `UNION ALL` stacks the three lists into one.

It also uses a **window function**: `LAG(dispensed_mass_g) OVER (PARTITION BY
station_id ORDER BY dispensed_ts)` reads the previous dose on the same station
without a self-join. Python then labels each mismatch with a likely cause, which
points at the fix:

| Likely cause | Test | Points to |
|---|---|---|
| target saved instead of measured value | recorded = target | upload reads the wrong field |
| decimal point shifted | recorded = 10x or 0.1x dispensed | units or number formatting |
| previous dose saved again | recorded = previous dose on the station | stale buffer or caching |
| digits transposed | same digits, different order | manual entry |

A chart can only see an upload error if it distorts a downstream number. A join sees
every one.

### 4.6 Sample swap check

Each run has two signatures that should agree with its own recipe: the recovery
residual and the D50 residual. Square their z scores and add them. If nothing is
wrong, this sum follows a **chi-square distribution** with 2 degrees of freedom per
run, so a pair of runs has 4.

For every pair of runs from the same firing (the only place a crucible swap can
happen), with different recipes:

1. **As labelled**, is the pair's score above 18.5 (the 99.9th percentile of
   chi-square with 4 degrees of freedom)? That means the pair is very unlikely as it
   stands.
2. **With the labels swapped**, is the score below 13.3 (the 99th percentile)? That
   means both runs look normal once swapped.

Flag the pair only if both answers are yes. The second test is what separates a swap
from one bad run. An upload error makes one run look wrong, but swapping it with a
neighbour only moves the problem, so the score stays high. Figure 3 shows this: the
three swaps sit alone in the top left, and pairs with one bad run sit top right.

The two signatures complement each other. Of the three injected swaps, one was a 2 g
batch swapped with a 10 g batch of almost the same D50, so mass gave it away. The
other two were both 10 g batches but with D50 of 3.4 um against 13 um, so D50 gave
them away. A swap between two recipes with similar batch size, yield and D50 leaves
no signature at all, and no check of this kind can catch it. Section 5.4 puts numbers
on this.

### 4.7 How detection is scored

**The fault-free twin.** The simulator can produce the same lab with faults switched
off and exactly the same normal noise (Part 1.7). Every signal on the twin is a false
alarm by construction.

**Attributing signals.** A signal on the faulty data counts as a detection only if the
same chart does not also signal at the same point on the twin. Otherwise it would have
happened anyway. This rule matters. Without it, the naive raw charts appeared to
detect the drift in 2 days, only because they alarm so often that one of their
alarms was bound to land soon after the fault started.

**Delay** (drift and hot zone): working days from the fault's start to the first
attributed signal on that equipment's charts while the fault is active. For the hot
zone, the earliest possible is 1 day, because powder fired on day 0 is measured on
day 1.

**Caught** (swaps and upload errors): a chart signals on an affected run's recovery or
D50 point, the swap check flags exactly the swapped pair, or the reconciliation flags
the bad record.

**False alarms per week**: all signals on the twin after the baseline, divided by the
6 weeks monitored. About 333 points a week pass through the 20 charts of each method.

---

## Part 5. Results and how to read them

`python src/evaluate.py` writes this table to `results/detection_summary.md`.

| Method | Dispense drift: working days to detect | Hot zone: working days to detect | Sample swaps caught | Upload errors caught | False alarms per week (fault-free twin) |
|---|---|---|---|---|---|
| Naive (raw values): Shewhart, 3 sigma | missed | missed | 0 of 3 | 0 of 8 | 5.0 |
| Naive (raw values): Shewhart + Western Electric rules | missed | 9 | 0 of 3 | 0 of 8 | 23.1 |
| Naive (raw values): EWMA | missed | missed | 0 of 3 | 0 of 8 | 9.5 |
| Naive (raw values): CUSUM | missed | missed | 0 of 3 | 0 of 8 | 10.3 |
| Normalized (recipe residuals): Shewhart, 3 sigma | 9 | 4 | 3 of 3 | 5 of 8 | 1.1 |
| Normalized (recipe residuals): Shewhart + Western Electric rules | 1 | 2 | 3 of 3 | 5 of 8 | 4.5 |
| Normalized (recipe residuals): EWMA | 5 | 2 | 3 of 3 | 5 of 8 | 1.9 |
| Normalized (recipe residuals): CUSUM | 5 | 2 | 3 of 3 | 5 of 8 | 1.9 |
| Reconciliation, station log vs lab database (SQL) | n/a | n/a | n/a | 8 of 8 | 0.0 |
| Swap check, cross-step consistency | n/a | n/a | 3 of 3 | n/a | 0.0 |

### 5.1 What the table says

1. **Normalization is what matters, not the chart type.** Every naive method misses the
   drift, and three of four miss the hot zone, whatever the chart. Every normalized
   method catches both. The naive methods also raise about 5 times more false alarms
   than the same chart on normalized data.
2. **Among normalized charts, EWMA and CUSUM fit slow and small faults best.** They
   find the drift in 5 working days against 9 for the I chart, and the hot zone in 2
   days against 4. Their false alarm rate is 1.9 a week against 1.1. That matches the
   ARL table in 4.4. Across 20 seeds the gap is wider than this one seed suggests: the
   I chart misses the hot zone on 7 of 20 seeds (5.3).
3. **The Western Electric rules are fastest but noisiest.** 1 and 2 days, at 4.5 false
   alarms a week. Catching the drift on day 1, when it was only 0.1% of target (about
   0.3 sigma), looked like luck. Across 20 seeds, though, the rules are consistently
   the fastest (5.3). With about 18 doses a day on one station, the pattern rules
   (4 of 5 beyond 1 sigma, 8 in a row on one side) fill up quickly once every dose is
   nudged the same way.
4. **Upload errors need a join, not a chart.** The normalized recovery charts caught the
   5 large errors (decimal shifts, stale values, one transposition). They missed both
   "target saved" errors and an 18 mg transposition, because those barely move the
   recovered mass. The reconciliation caught all 8, at upload time, named the right
   cause for each, and raised nothing on the twin.
5. **Swaps: charts see an outlier, the swap check names the pair.** The normalized
   charts signalled on all three swaps but can't say what happened. The swap check
   flagged exactly the three swapped pairs and nothing else, on both data sets.

### 5.2 Honest caveats

- **False alarms are above the textbook rate.** At 333 points a week and an ARL of
  about 370, the normalized I chart should give about 0.9 false alarms a week. It
  gives 1.1, and EWMA and CUSUM give 1.9. Most of the excess is on the D50 charts:
  the recipes' expected D50 values are estimates that are slightly off, and a
  popular recipe that runs several times in one zone looks like a small shift. EWMA
  and CUSUM are built to find small shifts, so they pick it up. A real lab would
  update recipe expectations as runs accumulate.
- **One seed.** Every number in the table above comes from one simulated data set.
  Section 5.3 repeats everything on 20 more seeds.
- **The faults are sized to be findable.** Part 1.5 explains the sizes. Smaller
  faults would take longer for every method.
- **3 of 3 swaps is a small sample.** All three were between recipes with clearly
  different signatures. Section 5.4 tests every possible swap.

### 5.3 Across 20 seeds

`python src/evaluate_seeds.py` repeats simulate, detect and score on seeds 1 to 20.
Each seed has the same lab and fault settings, but new recipes, schedule, noise, swap
pairs and upload errors. It writes `results/robustness.md`, and Figure 4 shows the
delays one dot per seed.

| Method | Drift caught | Drift: working days, median (range) | Hot zone caught | Hot zone: working days, median (range) | Swaps caught | Upload errors caught | False alarms per week, median (range) |
|---|---|---|---|---|---|---|---|
| Naive (raw values): Shewhart, 3 sigma | 2 of 20 | 4 (3 to 5) | 5 of 20 | 3 (1 to 6) | 6 of 60 | 0 of 160 | 10.3 (0.3 to 21.9) |
| Naive (raw values): Shewhart + Western Electric rules | 5 of 20 | 5 (3 to 12) | 11 of 20 | 5 (1 to 12) | 12 of 60 | 0 of 160 | 23.8 (12.7 to 34.7) |
| Naive (raw values): EWMA | 6 of 20 | 8 (4 to 14) | 9 of 20 | 7 (2 to 12) | 5 of 60 | 2 of 160 | 9.1 (4.7 to 18.5) |
| Naive (raw values): CUSUM | 8 of 20 | 12 (5 to 14) | 9 of 20 | 7 (1 to 12) | 5 of 60 | 0 of 160 | 8.6 (5.3 to 18.1) |
| Normalized (recipe residuals): Shewhart, 3 sigma | 20 of 20 | 4 (1 to 10) | 13 of 20 | 5 (1 to 12) | 60 of 60 | 89 of 160 | 1.3 (0.5 to 2.7) |
| Normalized (recipe residuals): Shewhart + Western Electric rules | 20 of 20 | 1 (0 to 5) | 20 of 20 | 2 (1 to 6) | 60 of 60 | 86 of 160 | 4.8 (3.4 to 7.4) |
| Normalized (recipe residuals): EWMA | 20 of 20 | 3 (1 to 5) | 20 of 20 | 3 (1 to 9) | 59 of 60 | 82 of 160 | 1.9 (1.0 to 4.8) |
| Normalized (recipe residuals): CUSUM | 20 of 20 | 3 (1 to 5) | 20 of 20 | 3 (1 to 7) | 59 of 60 | 81 of 160 | 1.8 (1.0 to 4.0) |
| Reconciliation, station log vs lab database (SQL) | n/a | n/a | n/a | n/a | n/a | 160 of 160 | 0.0 (0.0 to 0.0) |
| Swap check, cross-step consistency | n/a | n/a | n/a | n/a | 55 of 60 | n/a | 0.0 (0.0 to 0.0) |

Delays are counted over the seeds where the fault was caught.

What the extra seeds show:

1. **The main conclusion holds on every seed.** All four normalized methods catch the
   drift on 20 of 20 seeds. The naive methods catch it on 2 to 8, while raising a
   typical 9 to 24 false alarms a week.
2. **The plain I chart is not reliable for the hot zone.** It misses on 7 of 20 seeds
   within the 13 days the fault lasts (about 26 points in that zone). That is
   consistent with the ARL table: a shift this size takes 15 to 20 points on average,
   and run lengths are very spread out. EWMA and CUSUM catch it on all 20 seeds,
   median 3 days. The single seed made the I chart look better than it is.
3. **The Western Electric rules really are the fastest**: median 1 day for the drift
   and 2 for the hot zone. They also raise the most false alarms of the normalized
   methods, a median of 4.8 a week against 1.3 to 1.9.
4. **Naive false alarm rates swing with the recipe mix**: 0.3 to 21.9 a week for the
   naive I chart, depending on things like how many large doses fell in the baseline.
   Normalized rates stay in a narrow band (0.5 to 2.7 for the I chart). A chart whose
   false alarm rate depends on which recipes happened to run is not one a lab can
   rely on.
5. **Upload errors**: the normalized charts catch about half (81 to 89 of 160). The
   reconciliation catches 160 of 160, with no false flags.
6. **Swaps**: the swap check named the right pair in 55 of 60 injected swaps. The
   normalized charts signalled on an affected run in all 60. But a signal only says
   "this run looks wrong". It doesn't say "these two runs were swapped", and it
   doesn't say which run to swap back.

### 5.4 How often would a swap be caught?

On each seed's fault-free twin, every pair of different-recipe runs that shared a
firing was swapped, one pair at a time, and the swap check was run on each: 19,746
swaps over the 20 seeds. Overall 98% were caught (95% to 100% per seed). In 4 of the
19,746 the check flagged some other pair instead.

| Expected D50, larger / smaller | Expected recovered mass within 3% | Expected recovered mass differs by 3% or more |
|---|---|---|
| under 1.1x | 25% of 119 | 99% of 1316 |
| 1.1x to 1.25x | 75% of 114 | 98% of 1700 |
| 1.25x to 1.5x | 100% of 180 | 99% of 2384 |
| 1.5x to 2x | 99% of 366 | 99% of 3383 |
| 2x or more | 99% of 808 | 99% of 9376 |
| all pairs | 92% of 1587 | 99% of 18159 |

How to read it: if the two recipes' expected recovered masses differ by 3% or more,
mass alone gives the swap away (99%), because recovery is measured to about 0.6%.
When the masses are within 3%, it comes down to particle size: 99% caught when D50
differs by 1.25x or more, 75% at 1.1x to 1.25x, and 25% under 1.1x.

The 371 misses come in two kinds:

- **130 between near-identical recipes.** These leave no signature. A swap between
  recipes that similar is the least harmful kind, because the two powders are nearly
  alike, but it is still a traceability failure. Statistics can't close that gap. A
  physical control can: scanning labels at unloading, or a third signature such as a
  quick phase check.
- **241 between clearly different recipes** (median mass ratio 2.1). These are the
  price of the second test. "Normal once swapped back" uses the 99th percentile, so
  about 1 in 100 real swaps still looks slightly odd after swapping back, and is not
  flagged. The rate here is 1.3%, a little above 1%, because the recipe expectations
  are slightly off. Loosening that test (say to the 99.9th percentile) would catch
  more of these, at some risk of flagging pairs that weren't swapped.

---

## Part 6. Interview questions for Milestone 2

**Q1. Why not keep a separate control chart for each recipe?**
Most recipes don't run often enough. Here 10 of 35 recipes ran fewer than 5 times in 8
weeks, and a chart needs 20 or more baseline points before its limits mean anything.
Charting each run's deviation from its own recipe, per equipment, lets every recipe
share one chart.

**Q2. What does normalization assume?**
That the recipe's expected value is right and that you know how noisy each
measurement should be. If the expectations are off, you get extra false alarms
(Part 5.2). If the noise model is wrong, small and large doses get unfair limits,
which is why the dispense model is fitted to data.

**Q3. Why estimate sigma from the moving range?**
It measures short-term, point-to-point noise. A slow shift hidden in the baseline
inflates the standard deviation and widens the limits, but it barely changes the
moving range. MR-bar / 1.128 is the standard estimate for an individuals chart.

**Q4. When do you use an I chart, EWMA or CUSUM?**
I chart: large, sudden changes, such as a wrong powder or a broken heater. It is the
easiest to explain on the floor. EWMA or CUSUM: small, persistent shifts, such as
drift, calibration creep or a slightly hot zone. In practice run an I chart for big
events alongside an EWMA or CUSUM for small ones.

**Q5. What is ARL, and what does 370 mean?**
Average run length: the average number of points before the chart signals. In
control, ARL 370 means one false alarm per 370 points on average. That is the
I chart's rate, from 2 x 0.00135 beyond 3 sigma. After a real shift you want the ARL
as short as possible.

**Q6. Why not switch on all the Western Electric rules everywhere?**
They cut the in-control ARL from 370 to about 92, so four times the false alarms.
With 20 charts, that's 4.5 false alarms a week here. EWMA gets the same speed on
small shifts without the extra false alarms.

**Q7. Why compare methods at the same false alarm rate?**
Any chart can be made faster by narrowing its limits. Speed only means something at a
fixed false alarm rate. That's why EWMA's L and CUSUM's h are set to give an ARL of
about 370, like the I chart.

**Q8. How did you count false alarms?**
On a fault-free twin of the data with identical noise, so every signal is false by
construction. The same twin decides whether a signal on the faulty data was caused by
the fault: if the twin signals at the same point, it wasn't.

**Q9. The furnace log never showed the hot zone. How would you catch it in a real lab?**
From the product, as here: particle size residuals by zone. Directly, from a second,
independent thermocouple, or from periodic temperature surveys and thermocouple
replacement on a schedule. Cross-zone comparison helps too: one zone out of line with
the others on the same recipes is suspicious.

**Q10. Why is the reconciliation in SQL and not a chart?**
It's an exact comparison of two records of the same event, which is a join, not a
statistical question. It catches errors too small for any chart (a 0.5 mg
"target saved" error) at the moment of upload, with no false alarms.

**Q11. How does the swap check work, and when does it fail?**
Each run's recovery and D50 should match its own recipe. A pair from the same firing
is flagged if it is very unlikely as labelled and normal once swapped. It fails when
the two recipes have similar batch size, yield and particle size, because then
nothing distinguishes them.

**Q12. What happens after a signal?**
Follow an out-of-control action plan: check the obvious causes for that equipment
(calibration, consumables, a recent change), hold or retest affected samples if
needed, record the cause, fix it, and restart the chart. If a cause is found, exclude
those points when limits are next recalculated.

**Q13. When would you recalculate control limits?**
After a deliberate process change (new equipment, a new calibration procedure), or
once enough new in-control data has accumulated to improve a short baseline. Never
just because points are out of limits. That is the chart doing its job.

**Q14. What would you need from a real lab to run this?**
Recipe expectations with some idea of their uncertainty, equipment IDs and timestamps
on every record, the instruments' own raw logs (not only the database copy), and a
baseline period the lab agrees was normal.

**Q15. Is your result one lucky seed?**
I checked: the whole pipeline was rerun on 20 more seeds. The normalized charts caught
the drift on all 20, and the naive charts on 2 to 8. One conclusion did change. The
plain I chart missed the hot zone on 7 of 20 seeds, which the single seed hid. That's
why I'd run EWMA or CUSUM alongside the I chart, not instead of it.

**Q16. How often does your swap check miss a swap?**
I tested it on every possible same-firing swap, about 20,000 of them, and it catches
98%. The misses come in two kinds. About a third are between near-identical
recipes: when expected recovered masses are within 3% and particle sizes within 10%,
it catches only 25%. A physical control, such as scanning labels at unloading,
covers that gap. The other two thirds are a deliberate trade-off. The check only
flags a pair if swapping it back looks normal, judged at the 99th percentile, so about
1% of real swaps between clearly different recipes slip through. That threshold can
be loosened if missing a swap costs more than an occasional false flag.

---

## Part 7. The failure-mode map

### 7.1 What it is

A failure-mode map goes through the process one step at a time and asks four
questions about each step:

1. **Failure mode:** what can go wrong here?
2. **Effect:** what does it do to the sample, the data or the next step?
3. **Detection:** how would anyone find out, and how soon?
4. **Control:** what prevents it, or contains it once it happens?

The map is [failure_mode_map.md](failure_mode_map.md). It has a status column for each
row: **tested** (the fault is simulated and the detection scored), **built** (the
detection exists but that fault is not simulated) or **proposed** (how I would detect
it, not built). The status column keeps the map honest about what this project
actually shows.

### 7.2 Why it is not an FMEA

An FMEA (failure mode and effects analysis) uses the same four questions, then
scores each failure mode from 1 to 10 for severity, occurrence and detection. The
classic version multiplies them into a risk priority number (RPN) to rank what to fix
first. Newer guidance (the 2019 AIAG and VDA handbook) replaces the RPN with an action
priority table, because very different risks can multiply to the same number.

Those scores need things this project doesn't have: how often each failure really
happens, and what each one costs the lab. Scores invented for a simulated lab would
look precise and mean nothing, and calling the result an FMEA would overclaim. So the
map stops at the four questions, and the scoring is left for a real team with real
history.

### 7.3 How it was built

- **Steps:** the six process steps from the simulator, plus data upload, sample
  tracking and characterization, because those are where records go wrong.
- **Failure modes:** the four injected faults, then the failure modes the simulator's
  noise model already implies (balance noise, powder lost on jar walls, crucible
  position in a zone), then common generic ones: a wrong powder in a station, moisture
  pick-up, clock mismatch, analyzer drift.
- **Detection:** for each one, the check in this project that would see it, or the data
  a check would need. Several "proposed" rows need only a regrouping of residuals that
  already exist, for example by mixer instead of by furnace zone.
- **Control:** prevention first (make the failure impossible or unlikely), detection
  second.

### 7.4 Prevention and detection

A **prevention control** stops the failure happening or makes it impossible: a barcode
scan when loading a powder, an interlock, an automatic upload with no typing. A
**detection control** finds the failure after it happened: a chart, the
reconciliation, the swap check.

Prevention is usually cheaper per failure, because nothing is made wrong. Detection
is still needed, because it also catches causes nobody listed. The map's last section
draws the main lesson: the failures statistics handles worst are the ones where the
data still looks right (a swap between similar recipes, a wrong powder, a
thermocouple that reads wrong), and each of those has a cheap physical control.

### 7.5 How I would run it in a real lab

1. Walk each step with the people who run it. Ask what has gone wrong before and how
   they found out.
2. Read the records that already exist: maintenance logs, deviations, reruns.
3. For each step, list what is recorded, by which instrument, and how it reaches the
   database. Many failure modes live in that path.
4. Fill in effect, detection and control for each failure mode, then rank them with the
   team. Silent failures that affect many runs come first.
5. Revisit the map when the process changes or a new failure happens.

---

## Part 8. Interview questions for Milestone 3

**Q1. What is a failure-mode map, and why didn't you call it an FMEA?**
It goes step by step through the process and lists, for each step, what can fail, what
that does, how it is detected and how it is controlled. An FMEA adds severity,
occurrence and detection scores. I didn't have real failure history to score from, and
scores invented for a simulation would look precise and mean nothing.

**Q2. Without scores, how would you decide what to fix first?**
Three questions. Is the failure silent, meaning the data still looks right? How many
runs does it touch before anyone notices? Does anything detect it today? A silent
failure that touches every run on a station, like a wrong powder in a station
position, comes before a loud one that ruins one sample, like a spilled dose.

**Q3. What is the difference between a prevention control and a detection control?**
Prevention stops the failure: a barcode scan, an interlock, an upload with no manual
typing. Detection finds it afterwards: a control chart, a reconciliation. I'd use
prevention where it is cheap and keep detection as the backstop, because detection
also catches causes nobody thought of.

**Q4. You say charts are the second line. Why?**
A chart only signals after affected samples exist, and for small shifts it takes days.
Here EWMA needed a median of 3 working days for the drift, which is about 50 doses
on that station. A physical control like label scanning stops a swap before any data is
wrong. Charts matter most for slow causes nobody anticipated.

**Q5. What does the hot zone fault teach about equipment logs?**
That a log is only as good as its sensor. The thermocouple read low, so the furnace log
looked perfect while the zone ran 15 °C hot. The product measurement was the
independent check that caught it. In a real lab I'd want a periodic check of each
thermocouple against a calibrated reference, and I'd treat product data as a check on
equipment data.

**Q6. Which failure modes in your map are not simulated, and which would you add first?**
Most of the mixing, pressing and characterization rows are proposed, not built. I'd add
a wrong powder in a station position first: it is silent, it affects every run that
uses that position, and a container barcode scan prevents it. Next, analyzer drift,
which a daily reference material measurement catches.

**Q7. Walk me through the project in two minutes.**
A high-mix lab changes recipe almost every run, so standard control charts fail: their
limits are too wide to see real faults and they still alarm on normal recipe
differences. I simulated a lab with four injected faults and a ground-truth log. Then I
charted each measurement's deviation from its own recipe's prediction, per piece of
equipment. That caught the drift and the hot zone on all 20 seeds, where raw charts
caught them on at most 11. For data integrity, a SQL reconciliation of each station's
log against the database caught all 160 upload errors; charts caught about half. A
swap check caught 98% of possible swaps, and the misses point to a physical control.
All of it is simulated, so it shows how I would approach the problem, not results from
a real lab.

**Q8. What would you do in your first month in a lab like this?**
Learn the process from the people who run it and build the failure-mode map with them.
Trace how each record gets from instrument to database. Set up the reconciliation
first, because it is cheap and has no false alarms. Then agree on a baseline period and
put recipe-normalized EWMA or CUSUM charts on the few streams that matter most, with a
written plan for what to do when one alarms.

**Q9. What is the walkthrough, and why not a notebook?**
It is a report generated by a plain Python script (`src/report.py`). It runs the
pipeline on one data set and prints the intermediate tables a notebook would show,
with worked examples. Because it is regenerated from the code, its numbers can't go
stale, and a test checks that its tables are well formed.

**Q10. Your web page reimplements the checks in JavaScript. How do you know it matches?**
A test exports a simulated data set, runs the page's detection code in a headless
browser, and compares the result with the Python pipeline on the same data: every chart
signal for both approaches and all four rules, every reconciliation flag with its likely
cause, and every swap flag. They must match exactly. The page also reuses the limits and
noise model computed in Python rather than estimating its own, so there is one source of
truth for the statistics.

**Q11. On the page, one swap shows up as a single problem, not five. Why?**
A swap makes both samples miss their recipe on recovered mass and particle size, so up to
four chart signals fire. Listing them separately sends someone to check four things. The
page folds chart signals into the swap or upload error that explains them, so the list
points at the root cause. The same logic stops one extreme point from being reported as
a trend: if EWMA fires only because of a point already beyond 3 sigma, it is treated as a
single-point problem, with "the start of a lasting shift" as one possible cause.
