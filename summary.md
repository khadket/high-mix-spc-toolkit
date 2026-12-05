# Process monitoring for a high-mix powder synthesis lab

> **SIMULATED DATA.** Every result here comes from a simulated lab with a fixed random
> seed. No real lab data is used.

This is how I would approach process monitoring in a high-mix powder synthesis lab: a
work sample on simulated data, not a report of hands-on powder work.
Code, tests and full write-up: https://github.com/khadket/high-mix-spc-toolkit

## The problem

In a high-mix lab nearly every run is a different recipe, so doses, firing temperatures
and particle sizes vary on purpose. The lab still has to catch what it did not intend:
equipment drift and faults, sample mix-ups, and wrong values in the database. Standard
control charts assume one product with one stable mean, so on raw high-mix data they
miss real faults and still alarm on normal recipe differences.

## What I built

- **A simulated lab:** 8 weeks, 480 runs, 40 recipes, six steps from dispensing to
  particle size measurement, stored in SQLite.
- **Four injected faults, logged as ground truth:** a dispensing station that slowly
  over-doses by too little to fail its 2% dose tolerance; a furnace zone running 15 °C hot
  because its thermocouple reads low, so its log looks normal; sample label swaps; and
  upload errors.
- **Detection:** Shewhart, Western Electric, EWMA and CUSUM charts, on raw values and on
  recipe-normalized residuals; a SQL reconciliation of each station's own log against
  the database; and a swap check that tests whether each sample's mass and particle size
  fit its recipe.
- **Evaluation on 20 simulated data sets,** each with a fault-free twin. A signal counts
  as a detection only if the twin does not raise it.

## What I found

1. **Normalize by recipe before charting.** Charts of each measurement's deviation from
   its recipe's prediction, per piece of equipment, caught the drift and the hot zone in
   all 20 data sets. Charts on raw values caught them in at most 11 of 20, with a median
   of 9 to 24 false alarms a week.
2. **Run EWMA or CUSUM alongside the Shewhart chart.** The Shewhart chart caught the hot
   zone (a 1.4 sigma shift in particle size) in 13 of 20 data sets. EWMA and CUSUM caught
   it in all 20, in a median of 3 working days, at about 2 false alarms a week across
   all charts.
3. **Check data integrity with a join, not a chart.** Charts caught about half of the 160
   upload errors. Matching the station log to the database caught all 160 at upload
   time, with a likely cause for each.
4. **Some swaps need a physical control.** The swap check named the right pair in 55 of
   60 injected swaps and caught 98% of all 19,746 possible swaps, but only 25% between
   recipes with near-identical mass and particle size. Those need a control such as
   scanning labels at unloading.

**Limits:** the noise is normal and independent, the faults are sized to be findable,
and recipe expectations are assumed to be nearly right, so these results are a best
case. Every noise level and fault size is written down with its reason in the repository.

## What I would ask about a real lab

- How are a recipe's expected outcomes set, and how far are they trusted?
- Do instruments keep raw logs alongside the database copy?
- Which recent period would the lab call normal, for setting control limits?
- How are samples tracked between the furnace and characterization?
