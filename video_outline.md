# Video outline: 3 to 5 minutes

> **SIMULATED DATA.** Everything shown in the video comes from the simulator in this
> repository. Say so at the start, and keep the figure titles visible: they all start
> with "SIMULATED DATA".

About 700 spoken words: 4 minutes 40 seconds at 150 words a minute. Each section gives
what is on screen and a script to say. Adapt the wording so it sounds like you; the
numbers are the ones to keep exact.

## 0:00 to 0:40 The problem

**On screen:** the top of the README, with the SIMULATED DATA banner.

"Hi, I'm [name]. This is a short walkthrough of how I would approach process monitoring
in a high-mix powder synthesis lab. Everything here runs on simulated data: I built a
simulated lab so I could inject faults and know exactly when they started.

In a high-mix lab almost every run is a different recipe. Doses, batch sizes, firing
temperatures and particle sizes all change on purpose. The job is to absorb that
intended variation and still catch what nobody intended: a dispensing station drifting,
a furnace zone running hot, two samples swapped, or a wrong number in the database."

## 0:40 to 1:20 Why standard control charts fail here

**On screen:** Figure 1, top panel (Shewhart chart of raw dispensed mass).

"Standard control charts assume one product with one stable mean. This is a Shewhart
chart of every dose from one dispensing station. Doses range from a tenth of a gram to
several grams, so the control limits are enormous. In weeks 4 to 6 this station
over-doses by up to 0.75 percent, and the chart cannot see it. The red marks it does
raise are just large doses.

Across 20 simulated data sets, charts on raw values caught this drift at most 8 times
out of 20, and raised 9 to 24 false alarms a week. They fail both ways at once."

## 1:20 to 2:45 What the normalized method catches

**On screen:** Figure 1, lower panels. Then Figure 2. Then Figure 4.

"The fix is to chart each measurement's deviation from what its recipe predicts,
separately for each piece of equipment. For a dose, that is the error against the
target, divided by the noise expected for a dose that size. For particle size, it is
the measured value against the recipe's expected value, on a log scale. This is the
short-run SPC idea of deviation from nominal.

On the normalized chart the drift is visible, and an EWMA, which averages recent
points, catches it in a few days.

The furnace fault is harder. One zone's thermocouple starts reading 15 degrees low, so
the controller runs that zone 15 degrees hot while the furnace log looks perfect. The
only evidence is in the product: particles about 8 percent coarser, a shift of about
1.4 sigma. A Shewhart chart caught it in 13 of 20 data sets. EWMA and CUSUM, which add
up small excesses over time, caught it in all 20, in a median of 3 working days, at
about 2 false alarms a week across all charts.

To score this fairly, every simulated data set has a fault-free twin with identical
noise. A signal only counts as a detection if the twin does not raise it too."

## 2:45 to 3:55 The data-integrity checks

**On screen:** `results/reconciliation_flags.csv`, then Figure 3.

"Some errors are not process faults at all. The station dispensed the right amount, but
the wrong number reached the database: a shifted decimal point, the target saved
instead of the measurement, a stale value saved again, transposed digits. Here the
station dispensed 0.3393 grams of lanthanum oxide, but the database recorded the
target, 0.3398. That is half a milligram.

Charts caught about half of these errors, mostly the large ones. A SQL join between the
station's own log and the database caught all 160, at upload time, with a likely cause
for each. Data integrity is a join, not a chart.

Sample swaps are the other integrity problem. If two samples from the same firing swap
labels, each one's recovered mass and particle size stop matching its recipe, and
swapping the labels back makes both look normal again. That check named the right pair
in 55 of 60 injected swaps. When two recipes have nearly the same expected mass and
particle size, though, no statistic can tell them apart. That gap needs a physical
control, like scanning labels at unloading."

## 3:55 to 4:40 Limits, and what I would ask about your lab

**On screen:** the questions below, as a simple slide or the README "Limits" section.

"The simulated noise is clean and the faults are sized to be findable, so these results
are a best case. To apply this to a real lab, I would start by asking:

- How are expected outcomes for a recipe set, and how far are they trusted?
- Do the dispensing stations and other instruments keep their own raw logs, separate
  from the database?
- Which recent period would you call normal, to set control limits from?
- How are samples labelled and tracked between the furnace and characterization?
- When a chart alarms today, who looks at it, and what do they do?

The code, tests and full write-up are in the repository. Thanks for watching."

## Recording notes

- Show figures full screen and pause on each one long enough to read the title.
- Keep the framing as an approach on simulated data. Do not describe it as hands-on
  powder work.
- Stay under 5 minutes. If you run long, cut the twin paragraph first (about 40 words); it is in the
  README.
- Likely follow-up questions, with answers, are in LEARNING.md (Part 6).
