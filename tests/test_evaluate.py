"""End-to-end tests: detection on the SIMULATED databases, scored against truth.

These lock in the headline results, so a change that breaks them is noticed.
"""

import sqlite3
from dataclasses import replace

import pandas as pd
import pytest

from config import SimConfig
from database import connect, write_database
from detect import detect_all
from evaluate import caused_by_fault, load_truth, score
from simulator import simulate


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("eval")
    cfg = SimConfig()
    faulty_path = write_database(simulate(cfg), tmp / "lab.db")
    clean_path = write_database(simulate(replace(cfg, faults_enabled=False)), tmp / "lab_clean.db")
    con_f, con_c = connect(faulty_path), connect(clean_path)
    try:
        faulty, clean = detect_all(con_f), detect_all(con_c)
        faults, targets = load_truth(con_f)
    finally:
        con_f.close()
        con_c.close()
    summary, detail, _ = score(faulty, clean, faults, targets)
    return {"faulty": faulty, "clean": clean, "summary": summary.set_index("method"), "detail": detail,
            "faulty_path": faulty_path}


def row(results, label):
    return results["summary"].loc[label]


def test_naive_charts_miss_the_drift_and_the_hot_zone(results):
    for method in ("Shewhart, 3 sigma", "EWMA", "CUSUM"):
        r = row(results, f"Naive (raw values): {method}")
        assert r["drift_days_to_detect"] == "missed"
        assert r["hot_zone_days_to_detect"] == "missed"


def test_normalized_ewma_and_cusum_catch_both_lasting_faults(results):
    for method in ("EWMA", "CUSUM"):
        r = row(results, f"Normalized (recipe residuals): {method}")
        assert r["drift_days_to_detect"] != "missed"
        assert r["hot_zone_days_to_detect"] != "missed"


def test_normalized_charts_alarm_less_than_naive_on_clean_data(results):
    for method in ("Shewhart, 3 sigma", "Shewhart + Western Electric rules", "EWMA", "CUSUM"):
        naive = row(results, f"Naive (raw values): {method}")["false_alarms_per_week"]
        normalized = row(results, f"Normalized (recipe residuals): {method}")["false_alarms_per_week"]
        assert normalized < naive


def test_reconciliation_catches_every_upload_error_and_nothing_else(results):
    assert row(results, "Reconciliation, station log vs lab database (SQL)")["upload_errors_caught"] == "8 of 8"
    assert results["clean"]["reconciliation"].empty
    assert (results["faulty"]["reconciliation"]["likely_cause"] != "unexplained").all()


def test_swap_check_catches_every_swap_with_no_false_flags(results):
    assert row(results, "Swap check, cross-step consistency")["swaps_caught"] == "3 of 3"
    assert len(results["faulty"]["swaps"]) == 3
    assert results["clean"]["swaps"].empty


def test_reconciliation_finds_missing_records(results, tmp_path):
    # Copy the database, drop one uploaded record and add one with no dose.
    path = tmp_path / "broken.db"
    src = sqlite3.connect(results["faulty_path"])
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    first = dst.execute("SELECT run_id, precursor FROM uploaded_records ORDER BY record_id LIMIT 1").fetchone()
    dst.execute("DELETE FROM uploaded_records WHERE run_id = ? AND precursor = ?", first)
    dst.execute(
        "INSERT INTO uploaded_records VALUES (999999, 'RUN-0001', 'Nb2O5', 1.0, 1.0, '2026-03-02 09:00:00')"
    )
    dst.commit()
    dst.close()

    from reconcile import reconcile

    con = connect(path)
    try:
        issues = set(reconcile(con)["issue"])
    finally:
        con.close()
    assert {"not_uploaded", "no_station_record", "value_mismatch"} <= issues


def test_signals_shared_with_the_twin_do_not_count():
    ts = pd.Timestamp("2026-03-02 08:00")
    a = pd.DataFrame({"approach": ["naive"] * 2, "method": ["ewma"] * 2, "stream": ["S"] * 2, "ts": [ts, ts + pd.Timedelta("1h")]})
    b = a.iloc[[0]]
    kept = caused_by_fault(a, b)
    assert kept["ts"].tolist() == [ts + pd.Timedelta("1h")]
