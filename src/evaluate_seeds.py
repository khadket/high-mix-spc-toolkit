"""Robustness checks: many seeds, and every possible swap. SIMULATED data.

Run from the repo root:
    python src/evaluate_seeds.py          # 20 seeds; writes results/robustness.md and CSVs
    python src/evaluate_seeds.py --n 5    # quicker

The headline table (src/evaluate.py) comes from one simulated data set. This
script answers two questions it can't:

1. Is it luck? The whole pipeline (simulate, detect, score) is repeated on
   other seeds: same lab and same fault settings, but different recipes,
   schedule, noise, swap pairs and upload errors.
2. How often would a swap be caught? Three injected swaps is a small sample.
   On each fault-free twin, every pair of different-recipe runs that shared a
   firing is swapped in turn, and the swap check is run on each one.
"""

from __future__ import annotations

import argparse
import tempfile
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

import swaps
from config import SimConfig
from database import connect, write_database
from detect import detect_all
from evaluate import ALL_ROWS, RESULTS_DIR, load_truth, method_label, score
from simulator import simulate

# Seeds 1 to N. The headline table uses the config seed (20260302), which is
# not in this set, so these are 20 fresh data sets.
DEFAULT_N_SEEDS = 20

# Bins for how different two recipes are, used to break down swap detection.
D50_RATIO_BINS = [1.0, 1.1, 1.25, 1.5, 2.0, np.inf]
D50_RATIO_LABELS = ["under 1.1x", "1.1x to 1.25x", "1.25x to 1.5x", "1.5x to 2x", "2x or more"]
SIMILAR_MASS = 1.03  # expected recovered masses within 3% of each other


def swap_power(run_sheet: pd.DataFrame, stats: tuple) -> pd.DataFrame:
    """Swap every eligible pair in turn and record whether the check catches it.

    Exchanging the two runs' measured recovered mass and D50 is the same as
    swapping their labels at unloading: the noise on each measurement is
    independent of which label it ends up under.
    """
    rows = []
    for firing_id, g in run_sheet.groupby("firing_id", sort=False):
        g = g.reset_index(drop=True)
        for i, j in combinations(range(len(g)), 2):
            a, b = g.iloc[i], g.iloc[j]
            if a["recipe_id"] == b["recipe_id"]:
                continue
            swapped = g.copy()
            cols = ["recovered_mass_g", "d50_um"]
            swapped.loc[[i, j], cols] = g.loc[[j, i], cols].to_numpy()
            found = swaps.find_swaps(swapped, *stats)
            pairs = {frozenset((r.run_a, r.run_b)) for r in found.itertuples()}
            target = frozenset((a["run_id"], b["run_id"]))
            mass = sorted([a["expected_recovered_g"], b["expected_recovered_g"]])
            d50 = sorted([a["expected_d50_um"], b["expected_d50_um"]])
            rows.append(
                {
                    "firing_id": firing_id,
                    "run_a": a["run_id"],
                    "run_b": b["run_id"],
                    "caught": target in pairs,
                    "other_pairs_flagged": len(pairs - {target}),
                    "mass_ratio": mass[1] / mass[0],
                    "d50_ratio": d50[1] / d50[0],
                }
            )
    return pd.DataFrame(rows)


def run_seed(seed: int, workdir: Path):
    """Simulate, detect and score one seed. Returns (detail, false alarms, swap power)."""
    cfg = replace(SimConfig(), seed=seed)
    faulty_path = write_database(simulate(cfg), workdir / f"lab_{seed}.db")
    clean_path = write_database(simulate(replace(cfg, faults_enabled=False)), workdir / f"clean_{seed}.db")
    con_f, con_c = connect(faulty_path), connect(clean_path)
    try:
        faulty, clean = detect_all(con_f), detect_all(con_c)
        faults, targets = load_truth(con_f)
    finally:
        con_f.close()
        con_c.close()
    _, detail, far = score(faulty, clean, faults, targets)
    power = swap_power(clean["run_sheet"], clean["swap_stats"])
    for df in (detail, far, power):
        df.insert(0, "seed", seed)
    return detail, far, power


def _median_range(values: pd.Series, fmt: str) -> str:
    if values.empty:
        return "n/a"
    return f"{values.median():{fmt}} ({values.min():{fmt}} to {values.max():{fmt}})"


def summarize_seeds(detail: pd.DataFrame, far: pd.DataFrame) -> pd.DataFrame:
    """One row per method: detection rates, delays and false alarms across seeds."""
    n = detail["seed"].nunique()
    rows = []
    for approach, method in ALL_ROWS:
        d = detail[(detail["approach"] == approach) & (detail["method"] == method)]
        row = {"method": method_label(approach, method)}
        for fault, name in (("dispense_drift", "drift"), ("furnace_zone_hot", "hot_zone")):
            f = d[d["fault_type"] == fault]
            if f.empty:
                row[f"{name}_caught"] = row[f"{name}_days"] = "n/a"
            else:
                row[f"{name}_caught"] = f"{int(f['detected'].sum())} of {n}"
                row[f"{name}_days"] = _median_range(f.loc[f["detected"], "delay_workdays"].astype(float), ".0f")
        for fault, name in (("sample_swap", "swaps"), ("upload_error", "uploads")):
            f = d[d["fault_type"] == fault]
            row[f"{name}_caught"] = "n/a" if f.empty else f"{int(f['detected'].sum())} of {len(f)}"
        r = far[(far["approach"] == approach) & (far["method"] == method)]["false_alarms_per_week"]
        row["false_alarms_per_week"] = _median_range(r, ".1f")
        rows.append(row)
    return pd.DataFrame(rows)


SEED_HEADERS = {
    "method": "Method",
    "drift_caught": "Drift caught",
    "drift_days": "Drift: working days, median (range)",
    "hot_zone_caught": "Hot zone caught",
    "hot_zone_days": "Hot zone: working days, median (range)",
    "swaps_caught": "Swaps caught",
    "uploads_caught": "Upload errors caught",
    "false_alarms_per_week": "False alarms per week, median (range)",
}


def summarize_power(power: pd.DataFrame) -> pd.DataFrame:
    """Swap detection rate by how different the two recipes are."""
    p = power.assign(
        d50_bin=pd.cut(power["d50_ratio"], D50_RATIO_BINS, labels=D50_RATIO_LABELS, right=False),
        similar_mass=power["mass_ratio"] < SIMILAR_MASS,
    )
    rows = []
    for label in D50_RATIO_LABELS:
        b = p[p["d50_bin"] == label]
        row = {"d50_ratio": label}
        for similar, col in ((True, "similar_mass"), (False, "different_mass")):
            s = b[b["similar_mass"] == similar]
            row[col] = "none" if s.empty else f"{s['caught'].mean():.0%} of {len(s)}"
        rows.append(row)
    total = {"d50_ratio": "all pairs"}
    for similar, col in ((True, "similar_mass"), (False, "different_mass")):
        s = p[p["similar_mass"] == similar]
        total[col] = f"{s['caught'].mean():.0%} of {len(s)}"
    rows.append(total)
    return pd.DataFrame(rows)


POWER_HEADERS = {
    "d50_ratio": "Expected D50, larger / smaller",
    "similar_mass": f"Expected recovered mass within {SIMILAR_MASS - 1:.0%}",
    "different_mass": f"Expected recovered mass differs by {SIMILAR_MASS - 1:.0%} or more",
}


def markdown_table(df: pd.DataFrame, headers: dict) -> str:
    cols = list(headers)
    lines = ["| " + " | ".join(headers[c] for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(str(v) for v in r) + " |" for r in df[cols].itertuples(index=False)]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=DEFAULT_N_SEEDS, help="number of seeds (1 to N)")
    args = parser.parse_args()

    details, fars, powers = [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(1, args.n + 1):
            d, f, p = run_seed(seed, Path(tmp))
            details.append(d)
            fars.append(f)
            powers.append(p)
            print(f"seed {seed:>2}: done")
    detail, far, power = pd.concat(details), pd.concat(fars), pd.concat(powers)

    RESULTS_DIR.mkdir(exist_ok=True)
    detail.to_csv(RESULTS_DIR / "seeds_detail.csv", index=False)
    far.to_csv(RESULTS_DIR / "seeds_false_alarms.csv", index=False)
    power.to_csv(RESULTS_DIR / "swap_power.csv", index=False)

    seeds_table = markdown_table(summarize_seeds(detail, far), SEED_HEADERS)
    power_table = markdown_table(summarize_power(power), POWER_HEADERS)
    per_seed = power.groupby("seed")["caught"].mean()
    text = (
        "**SIMULATED DATA.** Robustness checks for the detection results.\n\n"
        f"## Across {args.n} seeds\n\n"
        "Each seed is a fresh simulated data set with the same lab and fault settings. "
        "Delays are counted over the seeds where the fault was caught.\n\n"
        f"{seeds_table}\n\n"
        "## Swap detection rate over every possible swap\n\n"
        f"Every pair of different-recipe runs that shared a firing, swapped one at a time on the "
        f"fault-free twins of the same {args.n} seeds: {len(power)} swaps. "
        f"Caught overall: {power['caught'].mean():.0%} (per seed {per_seed.min():.0%} to {per_seed.max():.0%}). "
        f"Swaps where the check flagged some other pair instead: {int((power['other_pairs_flagged'] > 0).sum())}.\n\n"
        f"{power_table}\n"
    )
    (RESULTS_DIR / "robustness.md").write_text(text, encoding="utf-8")
    print()
    print(text)


if __name__ == "__main__":
    main()
