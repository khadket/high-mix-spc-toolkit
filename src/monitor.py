"""Turn database records into control chart points. All data is SIMULATED.

A stream is one equipment item and one metric, for example DISP-2 doses or
particle size from FURN-1 zone 3. Each point in a stream carries two values:

  raw       the measurement as recorded. A naive chart plots this.
  residual  the measurement compared with what its own recipe predicts.
            The normalized method plots this.

Phase I statistics turn either value into z units for detectors.py.
This module never reads the truth_* tables.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

import detectors

SQL_DIR = Path(__file__).resolve().parents[1] / "sql" / "checks"

METRICS = ("dispense", "recovery", "d50", "furnace_temp")


def read_sql(con: sqlite3.Connection, name: str, params: dict | None = None) -> pd.DataFrame:
    """Run sql/checks/<name>.sql and return the result."""
    query = (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
    return pd.read_sql_query(query, con, params=params)


def phase1_end(con: sqlite3.Connection) -> pd.Timestamp:
    """End of the baseline period. Only this one setting is read from sim_metadata."""
    (value,) = con.execute("SELECT value FROM sim_metadata WHERE key = 'phase1_end_ts'").fetchone()
    return pd.Timestamp(value)


# ---------------------------------------------------------------------------
# Dispense variance model
# ---------------------------------------------------------------------------


def fit_dispense_variance(target: np.ndarray, error: np.ndarray) -> tuple[float, float]:
    """Fit sd(target)^2 = a^2 + (b * target)^2 to baseline dispense errors.

    Maximum likelihood: treat each dose error as normal with mean 0 and the sd
    the model gives for its target, and pick the a and b that make the
    observed errors most likely. A plain least-squares line of error^2 against
    target^2 is the starting guess, but on its own it is dominated by the
    large doses and estimates the small-dose floor poorly. Returns (a, b).
    """
    t2, e2 = np.asarray(target, float) ** 2, np.asarray(error, float) ** 2
    X = np.column_stack([np.ones_like(t2), t2])
    (a2, b2), *_ = np.linalg.lstsq(X, e2, rcond=None)
    start = np.log([max(a2, 1e-10), max(b2, 1e-10)])

    def negative_log_likelihood(log_params):
        var = np.exp(log_params[0]) + np.exp(log_params[1]) * t2
        return float(np.sum(np.log(var) + e2 / var))

    fit = minimize(negative_log_likelihood, start, method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-9})
    a2, b2 = np.exp(fit.x)
    return float(np.sqrt(a2)), float(np.sqrt(b2))


# ---------------------------------------------------------------------------
# Points
# ---------------------------------------------------------------------------


def build_points(con: sqlite3.Connection) -> tuple[pd.DataFrame, dict]:
    """All chart points from one database, plus the fitted dispense model.

    Columns: stream, equipment, metric, ts, run_id, dispense_id, raw,
    residual, phase1.
    """
    p1_end = phase1_end(con)
    frames = []

    # Dispensing: one stream per station, from the station's own log.
    d = read_sql(con, "dispense_points")
    d_ts = pd.to_datetime(d["dispensed_ts"])
    error = d["dispensed_mass_g"] - d["target_mass_g"]
    base = (d_ts < p1_end).to_numpy()
    a, b = fit_dispense_variance(d["target_mass_g"].to_numpy()[base], error.to_numpy()[base])
    sd = np.sqrt(a**2 + (b * d["target_mass_g"]) ** 2)
    frames.append(
        pd.DataFrame(
            {
                "equipment": d["station_id"],
                "metric": "dispense",
                "ts": d_ts,
                "run_id": d["run_id"],
                "dispense_id": d["dispense_id"].astype("Int64"),
                "raw": d["dispensed_mass_g"],
                "residual": error / sd,  # dose error in units of its own expected sd
            }
        )
    )

    # Recovery and particle size: one stream per furnace zone.
    runs = read_sql(con, "run_sheet")
    zone_name = runs["furnace_id"] + " zone " + runs["zone"].astype(str)
    frames.append(
        pd.DataFrame(
            {
                "equipment": zone_name,
                "metric": "recovery",
                "ts": pd.to_datetime(runs["unload_ts"]),
                "run_id": runs["run_id"],
                "dispense_id": pd.array([pd.NA] * len(runs), dtype="Int64"),
                "raw": runs["recovered_mass_g"],
                # fractional deviation from the recovered mass the recipe predicts
                "residual": runs["recovered_mass_g"] / runs["expected_recovered_g"] - 1,
            }
        )
    )
    frames.append(
        pd.DataFrame(
            {
                "equipment": zone_name,
                "metric": "d50",
                "ts": pd.to_datetime(runs["measured_ts"]),
                "run_id": runs["run_id"],
                "dispense_id": pd.array([pd.NA] * len(runs), dtype="Int64"),
                "raw": runs["d50_um"],
                # log ratio: about the fractional deviation from the recipe's D50
                "residual": np.log(runs["d50_um"] / runs["expected_d50_um"]),
            }
        )
    )

    # Furnace thermocouple: one stream per zone, one point per firing.
    f = read_sql(con, "furnace_points")
    frames.append(
        pd.DataFrame(
            {
                "equipment": f["furnace_id"] + " zone " + f["zone"].astype(str),
                "metric": "furnace_temp",
                "ts": pd.to_datetime(f["start_ts"]),
                "run_id": pd.array([None] * len(f), dtype="object"),
                "dispense_id": pd.array([pd.NA] * len(f), dtype="Int64"),
                "raw": f["tc_mean_c"],
                "residual": f["tc_dev_c"],  # reading minus setpoint
            }
        )
    )

    points = pd.concat(frames, ignore_index=True)
    points.insert(0, "stream", points["equipment"] + " | " + points["metric"])
    points["phase1"] = points["ts"] < p1_end
    points = points.sort_values(["stream", "ts"], kind="stable").reset_index(drop=True)
    return points, {"dispense_sd_floor_g": a, "dispense_sd_rel": b}


# ---------------------------------------------------------------------------
# Phase I limits and z values
# ---------------------------------------------------------------------------


def phase1_limits(points: pd.DataFrame, column: str, pooled: bool) -> pd.DataFrame:
    """Center and sigma for every stream, from Phase I points only.

    center: the Phase I mean of the stream.
    sigma:  MR-bar / 1.128 from Phase I. With pooled=True, the moving ranges of
            all streams of the same metric are pooled into one sigma per metric.
            That is valid for normalized residuals, which are on the same scale
            for every recipe and every zone, and it uses 6 times more baseline
            data than one zone alone. It is not valid for raw values.
    """
    base = points[points["phase1"]]
    rows = []
    for stream, g in base.groupby("stream", sort=True):
        x = g[column].to_numpy()
        rows.append(
            {
                "stream": stream,
                "metric": g["metric"].iat[0],
                "center": float(np.mean(x)),
                "mr_sum": float(np.sum(np.abs(np.diff(x)))),
                "mr_n": len(x) - 1,
            }
        )
    lim = pd.DataFrame(rows)
    if pooled:
        per_metric = lim.groupby("metric")[["mr_sum", "mr_n"]].transform("sum")
        lim["sigma"] = per_metric["mr_sum"] / per_metric["mr_n"] / detectors.D2_N2
    else:
        lim["sigma"] = lim["mr_sum"] / lim["mr_n"] / detectors.D2_N2
    return lim[["stream", "metric", "center", "sigma"]]


def add_z(points: pd.DataFrame, column: str, pooled: bool) -> pd.DataFrame:
    """Return a copy of points with center, sigma and z for the given column."""
    lim = phase1_limits(points, column, pooled)
    out = points.merge(lim[["stream", "center", "sigma"]], on="stream", how="left")
    out["z"] = (out[column] - out["center"]) / out["sigma"]
    return out


APPROACHES = {
    # name: (column charted, pool sigma across equipment)
    "naive": ("raw", False),
    "normalized": ("residual", True),
}


def run_charts(points: pd.DataFrame) -> pd.DataFrame:
    """Run every approach and method on every stream.

    Returns one row per signal: approach, method, stream, equipment, metric,
    ts, run_id, dispense_id, z.
    """
    signals = []
    for approach, (column, pooled) in APPROACHES.items():
        zp = add_z(points, column, pooled)
        for stream, g in zp.groupby("stream", sort=True):
            z = g["z"].to_numpy()
            for method, fn in detectors.METHODS.items():
                hit = fn(z)
                if hit.any():
                    s = g.loc[hit, ["stream", "equipment", "metric", "ts", "run_id", "dispense_id", "z"]].copy()
                    s.insert(0, "method", method)
                    s.insert(0, "approach", approach)
                    signals.append(s)
    cols = ["approach", "method", "stream", "equipment", "metric", "ts", "run_id", "dispense_id", "z"]
    return pd.concat(signals, ignore_index=True)[cols] if signals else pd.DataFrame(columns=cols)
