"""Write walkthrough.md: the whole pipeline, step by step, on one data set.

SIMULATED data. The walkthrough takes the place of a notebook. It runs the
pipeline on the headline data set (seed 20260302) and shows the intermediate
tables a notebook would print, next to the figures and a short note on each
step. Every number is computed when this script runs, so the report cannot
drift away from the code.

Run from the repo root, after evaluate_seeds.py and figures.py:
    python src/report.py

Like evaluate.py and figures.py, this reads the truth_* tables, to say when
each fault was active and to score the detectors. The detectors never do.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import detectors
import monitor
import swaps
from config import SimConfig
from database import DEFAULT_DB_PATH, connect
from detect import detect_all
from evaluate import CLEAN_DB_PATH, RESULTS_DIR, ROOT, ensure_databases, load_truth, method_label, score, to_markdown
from evaluate_seeds import POWER_HEADERS, SEED_HEADERS, markdown_table, summarize_power, summarize_seeds

REPORT_PATH = ROOT / "walkthrough.md"
FIG_DIR = ROOT / "figures"
DATE = "%a %b %d"  # for example "Mon Mar 23"

# table name: what one row is
TABLES = {
    "recipes": "recipe",
    "recipe_components": "powder in a recipe",
    "runs": "run (one sample)",
    "dispense_log": "dose, as the dispensing station logged it",
    "uploaded_records": "dose, as the lab database received it",
    "furnace_log": "furnace zone in one firing",
    "characterization": "particle size measurement",
}

FAULT_NAME = {
    "dispense_drift": "Dispense drift",
    "furnace_zone_hot": "Hot furnace zone",
    "sample_swap": "Sample swap",
    "upload_error": "Upload error",
}

UPLOAD_KIND = {
    "transposed_digits": "digits transposed",
    "decimal_shift": "decimal point shifted",
    "target_copied": "target saved instead of measured value",
    "stale_value": "previous dose saved again",
}

# metric: (chart name, what the residual is, number format)
METRICS = {
    "dispense": ("Dispensed mass", "dose error divided by the sd expected for that dose size", ".2f"),
    "recovery": ("Recovered mass", "recovered mass / expected recovered mass, minus 1", ".4f"),
    "d50": ("Particle size D50", "log(measured D50 / expected D50)", ".3f"),
    "furnace_temp": ("Furnace thermocouple", "reading minus setpoint, in C", ".2f"),
}


def md_table(df: pd.DataFrame) -> str:
    """A DataFrame as a markdown table. Column names become the headers."""
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def figure(name: str, alt: str) -> str:
    if (FIG_DIR / name).exists():
        return f"![{alt}](figures/{name})"
    return f"*({name} is missing: run `python src/figures.py`.)*"


def gather(db_path: Path = DEFAULT_DB_PATH, clean_path: Path = CLEAN_DB_PATH) -> dict:
    """Run the detectors on a data set and on its fault-free twin, and score them."""
    con, con_clean = connect(db_path), connect(clean_path)
    try:
        faulty, clean = detect_all(con), detect_all(con_clean)
        faults, targets = load_truth(con)
        tables = {name: pd.read_sql_query(f"SELECT * FROM {name}", con) for name in TABLES}
    finally:
        con.close()
        con_clean.close()
    summary, detail, _ = score(faulty, clean, faults, targets)
    return {"faulty": faulty, "faults": faults, "targets": targets, "tables": tables,
            "summary": summary.set_index("method"), "summary_table": to_markdown(summary), "detail": detail}


def example_run(d: dict) -> pd.Series:
    """The first baseline run whose recipe has three powders."""
    sheet = d["faulty"]["run_sheet"]
    n_powders = sheet["recipe_id"].map(d["tables"]["recipes"].set_index("recipe_id")["n_precursors"])
    baseline = pd.to_datetime(sheet["unload_ts"]) < d["faulty"]["phase1_end"]
    return sheet[baseline & (n_powders == 3)].iloc[0]


def normalized_limits(d: dict) -> pd.DataFrame:
    return monitor.phase1_limits(d["faulty"]["points"], "residual", pooled=True).set_index("stream")


def false_alarms(d: dict, approach: str, method: str) -> float:
    return float(d["summary"].loc[method_label(approach, method), "false_alarms_per_week"])


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def section_intro(cfg: SimConfig) -> str:
    return f"""# Walkthrough: SPC and data-integrity checks on a simulated high-mix lab

> **SIMULATED DATA.** Every number here comes from a simulator with a fixed random seed
> ({cfg.seed}). No real lab data is used.

This report steps through the pipeline in order on one simulated data set, and shows
the intermediate results a notebook would print. It is generated by
`python src/report.py`; rerun the script rather than editing this file. Plain
explanations of each method, with interview questions, are in
[LEARNING.md](LEARNING.md). The failure-mode map is in
[failure_mode_map.md](failure_mode_map.md).

This is how I would approach the problem, built on simulated data. It is not a report
of hands-on powder work.
"""


def section_data(d: dict, cfg: SimConfig) -> str:
    t = d["tables"]
    counts = pd.DataFrame({"Table": list(TABLES), "Rows": [len(t[n]) for n in TABLES],
                           "One row per": list(TABLES.values())})
    per_recipe = t["runs"]["recipe_id"].value_counts()
    per_firing = t["runs"].groupby("firing_id")["recipe_id"].nunique()

    run = example_run(d)
    rid = run["run_id"]
    doses = t["dispense_log"][t["dispense_log"]["run_id"] == rid].merge(
        t["uploaded_records"][["run_id", "precursor", "recorded_mass_g"]], on=["run_id", "precursor"], how="left")
    dose_table = pd.DataFrame({
        "Powder": doses["precursor"],
        "Station": doses["station_id"],
        "Target (g)": doses["target_mass_g"].map("{:.4f}".format),
        "Dispensed, station log (g)": doses["dispensed_mass_g"].map("{:.4f}".format),
        "Recorded, lab database (g)": doses["recorded_mass_g"].map("{:.4f}".format),
    })
    r = t["runs"].set_index("run_id").loc[rid]
    recipe = t["recipes"].set_index("recipe_id").loc[run["recipe_id"]]
    steps = pd.DataFrame({
        "Step": ["Mixing", "Pressing", "Firing", "Recovery", "Particle size"],
        "Record": [
            f"{r['mixer_id']}, {r['mix_min']:.1f} min",
            f"{r['press_id']}, {r['press_mpa']:.1f} MPa",
            f"{run['firing_id']}, zone {run['zone']}, program {recipe['program_id']} "
            f"({recipe['setpoint_c']:.0f} C, {recipe['dwell_min']} min)",
            f"{run['recovered_mass_g']:.4f} g (recipe predicts {run['expected_recovered_g']:.4f} g)",
            f"D50 {run['d50_um']:.2f} um (recipe expects {run['expected_d50_um']:.2f} um)",
        ],
    })
    return f"""## 1. The data

The simulated lab runs for {cfg.n_days} working days. Each day two furnaces are fired
once, each holding 6 crucibles, so the lab makes 12 samples a day. Everything is
stored in SQLite:

{md_table(counts)}

The ground truth (`truth_*` tables) sits in the same file, but only the scoring step
reads it.

**It is high-mix.** {len(per_recipe)} recipes ran at least once. The most common ran
{per_recipe.max()} times, the median recipe {per_recipe.median():.0f} times, and
{int((per_recipe < 5).sum())} recipes ran fewer than 5 times. A typical firing holds
{per_firing.mean():.1f} different recipes in its 6 crucibles.

**One run, end to end.** {rid} makes recipe {run['recipe_id']}, which has three
powders. Every dose has two records: the station's own log and the copy that reached
the lab database. Here they agree, as they should.

{md_table(dose_table)}

{md_table(steps)}
"""


def section_raw(d: dict, cfg: SimConfig) -> str:
    points = d["faulty"]["points"]
    raw = monitor.phase1_limits(points, "raw", pooled=False).set_index("stream").loc["DISP-2 | dispense"]
    log = d["tables"]["dispense_log"]
    disp2 = log[log["station_id"] == "DISP-2"]["target_mass_g"]
    worst = cfg.drift_rate_per_day * (cfg.drift_end_day - cfg.drift_start_day)
    shift_g = worst * disp2.median()
    lcl = raw["center"] - 3 * raw["sigma"]
    lcl_text = "below zero" if lcl < 0 else f"{lcl:.3f} g"
    naive = {m: false_alarms(d, "naive", m) for m in ("shewhart", "western_electric", "ewma", "cusum")}
    return f"""## 2. Why charts on raw values fail

Take the Shewhart chart of every dose from station DISP-2, with limits from the first
{cfg.phase1_days} working days (Phase I). Its center is {raw['center']:.3f} g and its
sigma, from the average moving range, is {raw['sigma']:.3f} g. The upper limit is
{raw['center'] + 3 * raw['sigma']:.3f} g and the lower limit is {lcl_text}. The limits
are that wide because the doses come from different recipes (DISP-2 targets range from
{disp2.min():.2f} to {disp2.max():.2f} g), not because the station is noisy.

At its worst the injected drift over-doses by {worst:.2%} of target. On the median
DISP-2 dose of {disp2.median():.3f} g that is {shift_g * 1000:.1f} mg, or
{shift_g / raw['sigma']:.1%} of the raw chart's sigma. A shift that small is lost in
that much spread.

The raw charts still alarm, because a large dose from a large recipe looks like an
outlier. On the fault-free twin (section 6) they raised {naive['shewhart']:.1f}
(Shewhart), {naive['western_electric']:.1f} (Western Electric rules),
{naive['ewma']:.1f} (EWMA) and {naive['cusum']:.1f} (CUSUM) false alarms a week across
all charts.
"""


def section_normalize(d: dict, cfg: SimConfig) -> str:
    model = d["faulty"]["dispense_model"]
    a, b = model["dispense_sd_floor_g"], model["dispense_sd_rel"]
    lim = normalized_limits(d)
    run = example_run(d)
    log = d["tables"]["dispense_log"]
    dose = log[log["run_id"] == run["run_id"]].iloc[0]

    sd = np.sqrt(a**2 + (b * dose["target_mass_g"]) ** 2)
    r_dose = (dose["dispensed_mass_g"] - dose["target_mass_g"]) / sd
    l_dose = lim.loc[f"{dose['station_id']} | dispense"]
    zone = f"{run['furnace_id']} zone {run['zone']}"
    r_rec = run["recovered_mass_g"] / run["expected_recovered_g"] - 1
    l_rec = lim.loc[f"{zone} | recovery"]
    r_d50 = np.log(run["d50_um"] / run["expected_d50_um"])
    l_d50 = lim.loc[f"{zone} | d50"]

    base = d["faulty"]["points"][d["faulty"]["points"]["phase1"]]
    rows = []
    for metric, (name, what, fmt) in METRICS.items():
        m = lim[lim["metric"] == metric]
        rows.append({
            "Chart": name,
            "Residual": what,
            "Streams": len(m),
            "Baseline points": int((base["metric"] == metric).sum()),
            "Stream centers": f"{m['center'].min():{fmt}} to {m['center'].max():{fmt}}",
            "Pooled sigma": f"{m['sigma'].iat[0]:{fmt}}",
        })

    return f"""## 3. Normalizing by recipe

The fix is to chart each measurement's deviation from what its own recipe predicts,
per piece of equipment. Then a point from a 0.1 g dose and a point from a 5 g dose are
on the same scale, and one chart per station or furnace zone can hold every recipe.
This is the short-run SPC idea of deviation from nominal and standardized charts.

**Dose residuals.** A dose's error grows with its size. The model is
sd = sqrt(a^2 + (b x target)^2), fitted by maximum likelihood to the baseline doses:
a = {a * 1000:.2f} mg and b = {b:.3%}. (The simulator used {cfg.dispense_abs_sd_g * 1000:.1f} mg
and {cfg.dispense_rel_sd:.1%}; a real lab would only have the fitted values.)

Worked example, the first dose of {run['run_id']}: {dose['precursor']} on
{dose['station_id']}, target {dose['target_mass_g']:.4f} g, dispensed
{dose['dispensed_mass_g']:.4f} g. The error is
{(dose['dispensed_mass_g'] - dose['target_mass_g']) * 1000:+.1f} mg and the sd expected for
this size is {sd * 1000:.2f} mg, so the residual is {r_dose:+.2f}. Charted against the
station's baseline center ({l_dose['center']:+.2f}) and pooled sigma
({l_dose['sigma']:.2f}), that is z = {(r_dose - l_dose['center']) / l_dose['sigma']:+.2f}.

**Recovered mass.** The recipe's chemistry predicts how much powder comes out: the mass
put in ({run['m_in_g']:.4f} g), minus the CO2 the carbonates lose
(leaving {run['m_stable_g']:.4f} g), times the recipe's expected recovery fraction
({run['expected_recovery_frac']:.4f}). That gives {run['expected_recovered_g']:.4f} g.
{run['run_id']} recovered {run['recovered_mass_g']:.4f} g, a residual of {r_rec:+.4f}
and z = {(r_rec - l_rec['center']) / l_rec['sigma']:+.2f} on the {zone} chart.

**Particle size.** D50 is compared on a log scale, because a 10% error should count the
same for a 2 um powder and a 12 um powder. log({run['d50_um']:.2f} /
{run['expected_d50_um']:.2f}) = {r_d50:+.3f}, which is
z = {(r_d50 - l_d50['center']) / l_d50['sigma']:+.2f}.

**Phase I limits.** Each stream (one piece of equipment, one measurement) gets its own
center from the baseline. Sigma is pooled across streams of the same measurement,
which is fair once the residuals are on a common scale, and it uses several times
more baseline data than one stream alone.

{md_table(pd.DataFrame(rows))}

The furnace thermocouple has no recipe effect to remove: its residual is just the
reading minus the setpoint.
"""


def section_charts(d: dict) -> str:
    charts = pd.DataFrame({
        "Chart": ["Shewhart I chart", "Western Electric rules", "EWMA", "CUSUM (two-sided)"],
        "Signals when": [
            "one point is beyond 3 sigma",
            "rule 1; or 2 of 3 points beyond 2 sigma on one side; or 4 of 5 beyond 1 sigma on one side; "
            "or 8 in a row on one side",
            "a weighted average of recent points crosses its limit",
            "the running sum of excesses beyond k crosses h",
        ],
        "Settings": [
            f"L = {detectors.SHEWHART_L:g}",
            "the standard rules",
            f"lambda = {detectors.EWMA_LAMBDA:g}, L = {detectors.EWMA_L:g}",
            f"k = {detectors.CUSUM_K:g}, h = {detectors.CUSUM_H:g}",
        ],
    })
    return f"""## 4. The charts

Every stream is charted four ways, all in z units, and every chart restarts after a
signal:

{md_table(charts)}

EWMA and CUSUM are tuned so that on in-control data they signal about once in 370
points, the same as the Shewhart chart, so their speeds can be compared fairly
([LEARNING.md](LEARNING.md), section 4.4). The Western Electric rules give up some of
that for speed and alarm more often. The same four charts run on the raw values
(naive) and on the residuals (normalized).
"""


def delay_table(d: dict, fault_id: str) -> str:
    rows = []
    for r in d["detail"][d["detail"]["fault_id"] == fault_id].itertuples():
        hit = bool(r.detected)
        rows.append({
            "Method": method_label(r.approach, r.method),
            "First signal the fault caused": pd.Timestamp(r.first_signal_ts).strftime(DATE) if hit else "missed",
            "Working days after the start": int(r.delay_workdays) if hit else "",
            "Chart": r.first_signal_chart.replace(" | ", ", ") if hit else "",  # a pipe would split the cell
        })
    return md_table(pd.DataFrame(rows))


def d50_noise_sd(cfg: SimConfig) -> float:
    """Run-to-run sd of the D50 residual implied by the simulator's settings.

    Batch scatter, analyzer repeatability, crucible position in the zone, and
    the error in the recipe's expected D50, all on log(D50).
    """
    position = cfg.zone_position_sd_c * cfg.d50_temp_sensitivity
    return float(np.sqrt(cfg.d50_process_log_sd**2 + cfg.d50_measure_log_sd**2 + position**2
                         + cfg.dev_log_d50_sd**2))


def section_faults(d: dict, cfg: SimConfig) -> str:
    f = d["faults"]
    hot_shift = cfg.hot_offset_c * cfg.d50_temp_sensitivity  # on log(D50)
    d50_sigma = float(normalized_limits(d).query("metric == 'd50'")["sigma"].iat[0])
    table = pd.DataFrame({
        "ID": f["fault_id"],
        "Fault": f["fault_type"].map(FAULT_NAME),
        "Equipment": f["equipment_id"],
        "Start": f["start_ts"].dt.strftime(DATE),
        "End": [e.strftime(DATE) if e > s else "one-off" for s, e in zip(f["start_ts"], f["end_ts"])],
        "What happened": f["description"],
    })
    drift = f[f["fault_type"] == "dispense_drift"].iloc[0]
    hot = f[f["fault_type"] == "furnace_zone_hot"].iloc[0]
    return f"""## 5. The faults on this data set

{md_table(table)}

### 5.1 Dispense drift ({drift['fault_id']})

The normalized charts see the drift because each dose is compared with its own target.
The moving range chart does not react: the drift moves the mean, not the spread.

{delay_table(d, drift['fault_id'])}

{figure("fig1_dispense_drift.png", "SIMULATED DATA. DISP-2 dispensing drift: raw chart vs normalized charts")}

### 5.2 Hot furnace zone ({hot['fault_id']})

The thermocouple reads low, so the controller holds the reading at setpoint while the
zone runs hot. The furnace log stays normal. The only evidence is in the product:
D50 from that zone about {np.expm1(hot_shift):.0%} high. The simulator's D50 noise
makes that a shift of about {hot_shift / d50_noise_sd(cfg):.1f} sigma; against this data
set's baseline estimate of sigma ({d50_sigma:.3f}) it is {hot_shift / d50_sigma:.1f} sigma.
Either way it is slow for a Shewhart chart and quick for EWMA and CUSUM, which add up
small, steady excesses.

{delay_table(d, hot['fault_id'])}

{figure("fig2_hot_zone.png", "SIMULATED DATA. FURN-1 zone 3 running hot: the furnace log looks normal, the product does not")}

{section_uploads(d).strip()}

{section_swaps(d).strip()}
"""


def section_uploads(d: dict) -> str:
    f, targets, detail = d["faults"], d["targets"], d["detail"]
    rec = d["faulty"]["reconciliation"].dropna(subset=["record_id"]).copy()
    rec["record_id"] = rec["record_id"].astype(int)
    rec = rec.set_index("record_id")
    rows = []
    for u in f[f["fault_type"] == "upload_error"].itertuples():
        t = targets[targets["fault_id"] == u.fault_id].iloc[0]
        record = int(t["record_id"])
        charts = detail[(detail["fault_id"] == u.fault_id) & (detail["approach"] == "normalized")]
        rows.append({
            "Run": t["run_id"],
            "Injected error": UPLOAD_KIND[u.description.split(":")[0]],
            "Recorded minus dispensed (g)": u.magnitude,
            "Normalized charts that caught it": f"{int(charts['detected'].sum())} of {len(charts)}",
            "Reconciliation's likely cause": rec.loc[record, "likely_cause"] if record in rec.index else "missed",
        })
    table = pd.DataFrame(rows)
    table = table.reindex(table["Recorded minus dispensed (g)"].abs().sort_values(ascending=False).index)
    table["Recorded minus dispensed (g)"] = table["Recorded minus dispensed (g)"].map("{:+.4f}".format)
    return f"""### 5.3 Upload errors

In these errors the station dispensed the right amount and logged it correctly, but
the value in the lab database is wrong. Charts can only see them through the recovered
mass chart, which uses the uploaded masses to predict the yield, so they catch the big
errors and miss the small ones. The reconciliation compares the two records of every
dose in SQL (`sql/checks/reconcile.sql`) and labels the likely cause from the pattern
of the difference. Sorted by size:

{md_table(table)}

The reconciliation flagged {len(d['faulty']['reconciliation'])} records on this data set,
and none on the fault-free twin.
"""


def section_swaps(d: dict) -> str:
    f, targets = d["faults"], d["targets"]
    sheet = d["faulty"]["run_sheet"].set_index("run_id")
    injected = {frozenset(targets.loc[targets["fault_id"] == i, "run_id"])
                for i in f.loc[f["fault_type"] == "sample_swap", "fault_id"]}
    flagged = d["faulty"]["swaps"]
    rows = [{
        "Firing": s.firing_id,
        "Runs": f"{s.run_a} / {s.run_b}",
        "Recipes": f"{sheet.loc[s.run_a, 'recipe_id']} / {sheet.loc[s.run_b, 'recipe_id']}",
        "Score as labelled": f"{s.score_as_labelled:,.0f}",
        "Score if swapped": f"{s.score_if_swapped:.1f}",
        "Injected swap?": "yes" if frozenset((s.run_a, s.run_b)) in injected else "no",
    } for s in flagged.itertuples()]
    caught = sum(frozenset((s.run_a, s.run_b)) in injected for s in flagged.itertuples())
    return f"""### 5.4 Sample swaps

A swap leaves every record valid on its own. What breaks is consistency across steps:
each sample's recovered mass and particle size should fit its own recipe. For every
pair of runs from the same firing ({len(d['faulty']['swap_pairs'])} pairs on this
data set), the check adds up four squared z scores (two runs, two measurements) as
labelled and again with the labels swapped. Each sum is a chi-square with 4 degrees of
freedom. A pair is flagged when it is very unlikely as labelled (above
{swaps.FLAG_AT:.2f}, the 99.9th percentile) and looks normal once swapped (below
{swaps.ACCEPT_AT:.2f}, the 99th percentile).

{md_table(pd.DataFrame(rows))}

{caught} of {len(injected)} injected swaps were named exactly, with
{len(flagged) - caught} other pairs flagged.

{figure("fig3_swap_check.png", "SIMULATED DATA. Sample swap check: every pair of runs that shared a firing")}
"""


def section_scoring(d: dict) -> str:
    return f"""## 6. Scoring on this data set

Scoring is the only step that reads the ground truth. Two rules keep it honest:

- **The fault-free twin.** The same simulation is run with the faults switched off, so
  it has exactly the same normal noise. Every signal on the twin is a false alarm. A
  signal on the faulty data counts as a detection only if the twin does not raise the
  same signal at the same point; otherwise it would have happened anyway, and a chart
  that alarms constantly would look fast at "detecting" everything.
- **Delays in working days**, from the start of a lasting fault to the first signal it
  caused on that equipment's charts. False alarms are counted per week after the
  baseline, across all of the lab's charts combined.

{d['summary_table']}

One data set is one draw of the noise. Section 7 repeats everything on 20 seeds.
"""


def section_seeds(results_dir: Path) -> str:
    paths = [results_dir / n for n in ("seeds_detail.csv", "seeds_false_alarms.csv", "swap_power.csv")]
    if not all(p.exists() for p in paths):
        return """## 7. Across 20 seeds

*Not available: run `python src/evaluate_seeds.py` (about 4 minutes), then rerun this
script.*
"""
    detail, far, power = (pd.read_csv(p) for p in paths)
    n_seeds = detail["seed"].nunique()
    per_seed = power.groupby("seed")["caught"].mean()
    return f"""## 7. Across {n_seeds} seeds

Seeds 1 to {n_seeds} each give a fresh data set with the same lab and the same fault
settings. The headline seed is not among them. Delays are medians over the seeds that
caught the fault, with the range in brackets.

{markdown_table(summarize_seeds(detail, far), SEED_HEADERS)}

{figure("fig4_seed_delays.png", "SIMULATED DATA. Working days to detect each lasting fault, across 20 seeds")}

**How often would a swap be caught?** Three injected swaps per seed is a small sample,
so every possible swap was tried: each pair of different-recipe runs that shared a
firing, swapped one at a time on the fault-free twins. That is {len(power):,} swaps.
The check caught {power['caught'].mean():.0%} (per seed {per_seed.min():.0%} to
{per_seed.max():.0%}). Misses concentrate where the two recipes expect nearly the same
recovered mass and particle size:

{markdown_table(summarize_power(power), POWER_HEADERS)}
"""


def section_next() -> str:
    return """## 8. What this does not cover

- The noise is normal and independent; real labs have correlated noise, heavier tails
  and missing records, so these results are a best case.
- Recipe expectations are assumed to exist and to be nearly right. New recipes with no
  expectations, and updating expectations and limits over time, are not covered.
- The failure-mode map lists the failure modes this project does not simulate, and how
  I would detect each one: [failure_mode_map.md](failure_mode_map.md).
"""


def build_report(d: dict, results_dir: Path = RESULTS_DIR, cfg: SimConfig | None = None) -> str:
    cfg = cfg or SimConfig()
    parts = [
        section_intro(cfg),
        section_data(d, cfg),
        section_raw(d, cfg),
        section_normalize(d, cfg),
        section_charts(d),
        section_faults(d, cfg),
        section_scoring(d),
        section_seeds(results_dir),
        section_next(),
    ]
    return "\n".join(p.strip() + "\n" for p in parts)


def main() -> None:
    ensure_databases(rebuild=False)
    text = build_report(gather())
    REPORT_PATH.write_text(text, encoding="utf-8")
    print(f"wrote {REPORT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
