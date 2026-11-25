"""Score every detector against the ground truth. SIMULATED data.

This is the only module that reads the truth_* tables.

Run from the repo root:
    python src/evaluate.py             # writes results/
    python src/evaluate.py --rebuild   # rebuild both databases first

Scoring rules
- The fault-free twin has exactly the same normal noise as the faulty data.
  A chart signal counts toward detecting a fault only if the same chart does
  not signal at the same point on the twin. Otherwise it would have happened
  anyway.
- Drift and hot zone (faults that last): detection delay is the number of
  working days from the fault's start to the first such signal on that
  equipment's charts while the fault is active. No signal in that window
  counts as missed.
- Sample swaps and upload errors (one-off faults): caught if a chart signals
  on an affected run's recovery or D50 point, if the swap check flags exactly
  the swapped pair, or if the reconciliation flags the bad record.
- False alarms: every signal on the fault-free twin after the baseline
  period, per week. Every signal on the twin is false by construction.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from config import SimConfig
from database import DEFAULT_DB_PATH, connect, write_database
from detect import detect_all
from simulator import simulate

ROOT = Path(__file__).resolve().parents[1]
CLEAN_DB_PATH = ROOT / "data" / "lab_clean.db"
RESULTS_DIR = ROOT / "results"

APPROACH_LABEL = {"naive": "Naive (raw values)", "normalized": "Normalized (recipe residuals)"}
METHOD_LABEL = {
    "shewhart": "Shewhart, 3 sigma",
    "western_electric": "Shewhart + Western Electric rules",
    "ewma": "EWMA",
    "cusum": "CUSUM",
}
CHART_ROWS = [(a, m) for a in APPROACH_LABEL for m in METHOD_LABEL]


def ensure_databases(rebuild: bool) -> None:
    cfg = SimConfig()
    for path, c in ((DEFAULT_DB_PATH, cfg), (CLEAN_DB_PATH, replace(cfg, faults_enabled=False))):
        if rebuild or not path.exists():
            write_database(simulate(c), path)


def load_truth(con):
    faults = pd.read_sql_query("SELECT * FROM truth_faults", con)
    for col in ("start_ts", "end_ts"):
        faults[col] = pd.to_datetime(faults[col])
    targets = pd.read_sql_query("SELECT * FROM truth_fault_targets", con)
    return faults, targets


def workdays_between(start: pd.Timestamp, end: pd.Timestamp) -> int:
    return int(np.busday_count(start.date(), end.date()))


def caused_by_fault(faulty_signals: pd.DataFrame, clean_signals: pd.DataFrame) -> pd.DataFrame:
    """Keep only the signals that the fault-free twin does not also raise.

    The twin has exactly the same normal noise. If the same chart signals at
    the same point on the twin, that signal would have happened without any
    fault, so it can't count as detecting one. Without this rule a chart that
    alarms all the time would look fast at "detecting" everything.
    """
    key = ["approach", "method", "stream", "ts"]
    merged = faulty_signals.merge(clean_signals[key].drop_duplicates(), on=key, how="left", indicator=True)
    return merged[merged["_merge"] == "left_only"].drop(columns="_merge")


CHECK_LABEL = {
    "reconciliation": "Reconciliation, station log vs lab database (SQL)",
    "swap_check": "Swap check, cross-step consistency",
}


def method_label(approach: str, method: str) -> str:
    if approach == "check":
        return CHECK_LABEL[method]
    return f"{APPROACH_LABEL[approach]}: {METHOD_LABEL[method]}"


ALL_ROWS = CHART_ROWS + [("check", "reconciliation"), ("check", "swap_check")]


def score(faulty: dict, clean: dict, faults: pd.DataFrame, targets: pd.DataFrame):
    """Return (summary table, per-fault detail table, false alarm table)."""
    sig = caused_by_fault(faulty["signals"], clean["signals"])
    detail = []

    def chart_rows():
        for approach, method in CHART_ROWS:
            yield approach, method, sig[(sig["approach"] == approach) & (sig["method"] == method)]

    # Faults that last: delay to first signal on that equipment.
    for f in faults[faults["fault_type"].isin(["dispense_drift", "furnace_zone_hot"])].itertuples():
        for approach, method, s in chart_rows():
            hit = s[(s["equipment"] == f.equipment_id) & (s["ts"] >= f.start_ts) & (s["ts"] < f.end_ts)].sort_values("ts")
            first = hit.iloc[0] if len(hit) else None
            detail.append(
                {
                    "fault_id": f.fault_id,
                    "fault_type": f.fault_type,
                    "approach": approach,
                    "method": method,
                    "detected": first is not None,
                    "first_signal_ts": None if first is None else first["ts"],
                    "first_signal_chart": None if first is None else first["stream"],
                    "delay_workdays": None if first is None else workdays_between(f.start_ts, first["ts"]),
                }
            )

    # One-off faults caught by charts: a signal on an affected run's point.
    one_off = {
        "sample_swap": {"recovery", "d50"},
        "upload_error": {"recovery"},  # the only chart that uses uploaded masses
    }
    for f in faults[faults["fault_type"].isin(one_off)].itertuples():
        runs = set(targets.loc[targets["fault_id"] == f.fault_id, "run_id"])
        for approach, method, s in chart_rows():
            hit = s[s["run_id"].isin(runs) & s["metric"].isin(one_off[f.fault_type])].sort_values("ts")
            detail.append(
                {
                    "fault_id": f.fault_id,
                    "fault_type": f.fault_type,
                    "approach": approach,
                    "method": method,
                    "detected": len(hit) > 0,
                    "first_signal_ts": hit["ts"].iat[0] if len(hit) else None,
                    "first_signal_chart": hit["stream"].iat[0] if len(hit) else None,
                    "delay_workdays": None,
                }
            )

    # Swaps caught by the swap check: exactly the right pair flagged.
    flagged_pairs = {frozenset((r.run_a, r.run_b)) for r in faulty["swaps"].itertuples()}
    for f in faults[faults["fault_type"] == "sample_swap"].itertuples():
        pair = frozenset(targets.loc[targets["fault_id"] == f.fault_id, "run_id"])
        detail.append({"fault_id": f.fault_id, "fault_type": f.fault_type, "approach": "check", "method": "swap_check",
                       "detected": pair in flagged_pairs, "first_signal_ts": None, "first_signal_chart": None, "delay_workdays": None})

    # Upload errors caught by the reconciliation: the bad record flagged.
    flagged_records = set(faulty["reconciliation"]["record_id"].dropna().astype(int))
    for f in faults[faults["fault_type"] == "upload_error"].itertuples():
        rec = set(targets.loc[targets["fault_id"] == f.fault_id, "record_id"].dropna().astype(int))
        detail.append({"fault_id": f.fault_id, "fault_type": f.fault_type, "approach": "check", "method": "reconciliation",
                       "detected": rec <= flagged_records, "first_signal_ts": None, "first_signal_chart": None, "delay_workdays": None})

    detail = pd.DataFrame(detail)

    # False alarms on the fault-free twin, after the baseline period.
    p1_end = clean["phase1_end"]
    last_day = clean["points"]["ts"].max()
    weeks = (workdays_between(p1_end, last_day) + 1) / 5
    clean_sig = clean["signals"][clean["signals"]["ts"] >= p1_end]
    far = clean_sig.groupby(["approach", "method"]).size() / weeks
    far_checks = {
        ("check", "reconciliation"): len(clean["reconciliation"]) / weeks,
        ("check", "swap_check"): len(clean["swaps"]) / weeks,
    }

    # Summary: one row per method, one column per fault.
    n_swaps = int((faults["fault_type"] == "sample_swap").sum())
    n_uploads = int((faults["fault_type"] == "upload_error").sum())

    def delay_cell(fault_type, approach, method):
        d = detail[(detail["fault_type"] == fault_type) & (detail["approach"] == approach) & (detail["method"] == method)]
        if d.empty:
            return "n/a"
        return "missed" if not d["detected"].iat[0] else str(int(d["delay_workdays"].iat[0]))

    def caught_cell(fault_type, total, approach, method):
        d = detail[(detail["fault_type"] == fault_type) & (detail["approach"] == approach) & (detail["method"] == method)]
        return "n/a" if d.empty else f"{int(d['detected'].sum())} of {total}"

    rows, far_rows = [], []
    for approach, method in ALL_ROWS:
        if approach == "check":
            rate = far_checks[(approach, method)]
        else:
            rate = float(far.get((approach, method), 0.0))
        far_rows.append({"approach": approach, "method": method, "false_alarms_per_week": rate})
        rows.append(
            {
                "method": method_label(approach, method),
                "drift_days_to_detect": delay_cell("dispense_drift", approach, method),
                "hot_zone_days_to_detect": delay_cell("furnace_zone_hot", approach, method),
                "swaps_caught": caught_cell("sample_swap", n_swaps, approach, method),
                "upload_errors_caught": caught_cell("upload_error", n_uploads, approach, method),
                "false_alarms_per_week": round(rate, 1),
            }
        )
    return pd.DataFrame(rows), detail, pd.DataFrame(far_rows)


SUMMARY_HEADERS = {
    "method": "Method",
    "drift_days_to_detect": "Dispense drift: working days to detect",
    "hot_zone_days_to_detect": "Hot zone: working days to detect",
    "swaps_caught": "Sample swaps caught",
    "upload_errors_caught": "Upload errors caught",
    "false_alarms_per_week": "False alarms per week (fault-free twin)",
}


def to_markdown(summary: pd.DataFrame) -> str:
    cols = list(SUMMARY_HEADERS)
    lines = [
        "| " + " | ".join(SUMMARY_HEADERS[c] for c in cols) + " |",
        "|" + "|".join("---" for _ in cols) + "|",
    ]
    for r in summary.itertuples(index=False):
        lines.append("| " + " | ".join(str(getattr(r, c)) for c in cols) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rebuild", action="store_true", help="rebuild both databases from the simulator")
    args = parser.parse_args()
    ensure_databases(args.rebuild)

    with connect(DEFAULT_DB_PATH) as con_f, connect(CLEAN_DB_PATH) as con_c:
        faulty, clean = detect_all(con_f), detect_all(con_c)
        faults, targets = load_truth(con_f)
    con_f.close()
    con_c.close()

    summary, detail, _ = score(faulty, clean, faults, targets)
    RESULTS_DIR.mkdir(exist_ok=True)
    summary.to_csv(RESULTS_DIR / "detection_summary.csv", index=False)
    detail.to_csv(RESULTS_DIR / "detection_detail.csv", index=False)
    faulty["reconciliation"].to_csv(RESULTS_DIR / "reconciliation_flags.csv", index=False)
    faulty["swaps"].to_csv(RESULTS_DIR / "swap_flags.csv", index=False)
    table = to_markdown(summary)
    (RESULTS_DIR / "detection_summary.md").write_text(
        "**SIMULATED DATA.** Detection results against the injected ground truth.\n\n" + table + "\n", encoding="utf-8"
    )
    print("SIMULATED DATA.\n")
    print(table)


if __name__ == "__main__":
    main()
