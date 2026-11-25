"""Build the SIMULATED lab database.

Run from the repo root:
    python src/build_data.py                                    # writes data/lab.db
    python src/build_data.py --no-faults --out data/lab_clean.db  # fault-free twin
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from config import SimConfig
from database import DEFAULT_DB_PATH, write_database
from simulator import simulate


def summarize(tables, cfg: SimConfig, path: Path) -> str:
    runs = tables["runs"]
    per_recipe = runs["recipe_id"].value_counts()
    lines = [
        "SIMULATED DATA. No real lab data is used.",
        f"Wrote {path}",
        "",
        "Rows per table:",
        *(f"  {name:<20} {len(df):>5}" for name, df in tables.items()),
        "",
        f"Dates: {runs['run_date'].min()} to {runs['run_date'].max()} ({cfg.n_days} working days, "
        f"first {cfg.phase1_days} fault free)",
        f"Recipes run: {per_recipe.size} of {len(tables['recipes'])}. Runs per recipe: "
        f"min {per_recipe.min()}, median {per_recipe.median():.0f}, max {per_recipe.max()}. "
        f"Recipes with fewer than 5 runs: {(per_recipe < 5).sum()}",
        "",
        "Injected faults (ground truth):",
    ]
    faults = tables["truth_faults"]
    if faults.empty:
        lines.append("  none (fault-free twin)")
    counts = tables["truth_fault_targets"]["fault_id"].value_counts()
    for f in faults.itertuples():
        lines.append(f"  {f.fault_id}  {f.fault_type:<17} {f.start_ts[:10]}  items hit: {counts.get(f.fault_id, 0):>4}  {f.description}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=DEFAULT_DB_PATH, help="database file to write")
    parser.add_argument("--no-faults", action="store_true", help="build the fault-free twin")
    parser.add_argument("--seed", type=int, default=None, help="override the random seed")
    args = parser.parse_args()

    cfg = SimConfig()
    if args.no_faults:
        cfg = replace(cfg, faults_enabled=False)
    if args.seed is not None:
        cfg = replace(cfg, seed=args.seed)

    tables = simulate(cfg)
    path = write_database(tables, args.out)
    print(summarize(tables, cfg, path))


if __name__ == "__main__":
    main()
