"""Reconciliation of the station log against the lab database. SIMULATED data.

The SQL in sql/checks/reconcile.sql finds every disagreement. This module adds
a likely cause to each one, because knowing the kind of error points to the
fix: a decimal shift suggests a units or formatting bug in the upload, a saved
target suggests the upload read the wrong field, and so on.
This module never reads the truth_* tables.
"""

from __future__ import annotations

import sqlite3

import pandas as pd

from monitor import read_sql

# Balances read to 0.1 mg, so two copies of one reading can differ by at most
# rounding. Half the last digit is the largest gap rounding can explain.
TOLERANCE_G = 0.00005


def _same(a: float, b: float) -> bool:
    return pd.notna(a) and pd.notna(b) and abs(a - b) <= TOLERANCE_G


def _digits(value: float) -> str:
    return f"{value:.4f}".replace(".", "")


def likely_cause(row: pd.Series) -> str:
    """Best guess at what went wrong, checked in order from most to least specific."""
    if row["issue"] != "value_mismatch":
        return row["issue"].replace("_", " ")
    recorded, actual = row["recorded_mass_g"], row["dispensed_mass_g"]
    if _same(recorded, row["target_mass_g"]):
        return "target saved instead of measured value"
    # Shifted one place either way, allowing for rounding to 4 decimals.
    if abs(recorded - actual * 10) <= 10 * TOLERANCE_G or abs(recorded - actual / 10) <= TOLERANCE_G:
        return "decimal point shifted"
    if _same(recorded, row["prev_on_station_g"]):
        return "previous dose on the station saved again"
    if sorted(_digits(recorded)) == sorted(_digits(actual)):
        return "digits transposed"
    return "unexplained"


def reconcile(con: sqlite3.Connection) -> pd.DataFrame:
    """Every dose where the two records disagree or one is missing."""
    flags = read_sql(con, "reconcile", {"tolerance_g": TOLERANCE_G})
    flags["likely_cause"] = flags.apply(likely_cause, axis=1) if len(flags) else pd.Series(dtype=str)
    flags["record_id"] = flags["record_id"].astype("Int64")
    flags["dispense_id"] = flags["dispense_id"].astype("Int64")
    return flags
