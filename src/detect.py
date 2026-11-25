"""Run every detector on one database. SIMULATED data.

This is everything a lab could run on its own records. It never reads the
truth_* tables; evaluate.py compares its output with the ground truth.
"""

from __future__ import annotations

import sqlite3

import monitor
import reconcile
import swaps


def detect_all(con: sqlite3.Connection) -> dict:
    points, dispense_model = monitor.build_points(con)
    signals = monitor.run_charts(points)

    # Phase I statistics of the normalized residuals, reused by the swap check.
    limits = monitor.phase1_limits(points, "residual", pooled=True)
    base = points[points["phase1"]]

    def center_sigma(metric):
        center = float(base.loc[base["metric"] == metric, "residual"].mean())
        sigma = float(limits.loc[limits["metric"] == metric, "sigma"].iat[0])
        return center, sigma

    rec_c, rec_s = center_sigma("recovery")
    d50_c, d50_s = center_sigma("d50")
    run_sheet = monitor.read_sql(con, "run_sheet")
    swap_stats = (rec_c, rec_s, d50_c, d50_s)

    return {
        "phase1_end": monitor.phase1_end(con),
        "points": points,
        "signals": signals,
        "dispense_model": dispense_model,
        "residual_sigma": limits.groupby("metric")["sigma"].first().to_dict(),
        "run_sheet": run_sheet,
        "swap_stats": swap_stats,  # (recovery center, sigma, D50 center, sigma)
        "swap_pairs": swaps.score_pairs(run_sheet, *swap_stats),
        "swaps": swaps.find_swaps(run_sheet, *swap_stats),
        "reconciliation": reconcile.reconcile(con),
    }
