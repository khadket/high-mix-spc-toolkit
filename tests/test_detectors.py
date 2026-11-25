"""Unit tests for the detectors. All data is SIMULATED or synthetic."""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import detectors
import monitor
import swaps
from reconcile import likely_cause

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Chart math
# ---------------------------------------------------------------------------


def test_mr_sigma_estimates_sigma():
    x = np.random.default_rng(0).normal(10, 2.0, 50_000)
    assert detectors.mr_sigma(x) == pytest.approx(2.0, rel=0.02)


def test_moving_range():
    assert np.allclose(detectors.moving_range([1, 4, 2])[1:], [3, 2])
    assert np.isnan(detectors.moving_range([1, 4, 2])[0])


def test_shewhart_flags_points_beyond_three_sigma():
    assert detectors.shewhart([0, 2.9, -3.1, 3.5]).tolist() == [False, False, True, True]


@pytest.mark.parametrize(
    "z, rule, at",
    [
        ([0, 0, 3.2], 1, 2),  # one point beyond 3 sigma
        ([0, 2.5, 0.1, 2.4], 2, 3),  # 2 of 3 beyond 2 sigma, same side
        ([0, 1.5, 1.2, -0.5, 1.1, 1.3], 3, 5),  # 4 of 5 beyond 1 sigma, same side
        ([0.5, 0.2, 0.9, 0.1, 0.4, 0.3, 0.6, 0.2], 4, 7),  # 8 in a row above center
    ],
)
def test_each_western_electric_rule(z, rule, at):
    signal, fired = detectors.western_electric(np.array(z))
    assert np.flatnonzero(signal).tolist() == [at]
    assert fired[at] == rule


def test_western_electric_needs_the_same_side():
    # Large swings, but never 2 of 3 beyond 2 sigma on one side, and no run.
    z = np.array([2.5, -2.5, -0.5, 2.5, -2.5, 0.5, -0.5, 0.5])
    assert not detectors.western_electric(z)[0].any()


def test_western_electric_restarts_after_a_signal():
    # Nine points above center: rule 4 fires at the 8th, and the 9th point
    # alone is not a new pattern because counting restarts after a signal.
    signal, _ = detectors.western_electric(np.full(9, 0.5))
    assert np.flatnonzero(signal).tolist() == [7]


def test_ewma_matches_hand_calculation():
    stat, limit, _ = detectors.ewma(np.array([1.0, 0.0, 2.0]), lam=0.5, L=10)
    assert np.allclose(stat, [0.5, 0.25, 1.125])
    # first limit: L * sqrt(lam / (2 - lam) * (1 - (1 - lam)^2))
    assert limit[0] == pytest.approx(10 * np.sqrt(0.5 / 1.5 * (1 - 0.25)))


def test_cusum_matches_hand_calculation_and_restarts():
    upper, lower, signal = detectors.cusum(np.array([1.0, 2.0, 3.0, -1.0]), k=0.5, h=4.0)
    assert np.allclose(upper[:3], [0.5, 2.0, 4.5])
    assert signal.tolist() == [False, False, True, False]
    assert upper[3] == 0.0 and lower[3] == pytest.approx(0.5)  # restarted after the signal


@pytest.mark.parametrize("method", ["shewhart", "ewma", "cusum"])
def test_in_control_false_alarm_rate_is_about_one_in_370(method):
    z = np.random.default_rng(1).normal(size=300_000)
    arl = len(z) / detectors.METHODS[method](z).sum()
    assert 300 < arl < 460


def test_western_electric_false_alarm_rate_matches_the_published_value():
    # All four rules together: in-control ARL about 92 points (Champ and Woodall).
    z = np.random.default_rng(2).normal(size=200_000)
    arl = len(z) / detectors.METHODS["western_electric"](z).sum()
    assert 80 < arl < 105


@pytest.mark.parametrize("method", ["ewma", "cusum"])
def test_ewma_and_cusum_beat_shewhart_on_a_one_sigma_shift(method):
    z = np.random.default_rng(3).normal(size=100_000) + 1.0
    arl = len(z) / detectors.METHODS[method](z).sum()
    arl_shewhart = len(z) / detectors.METHODS["shewhart"](z).sum()
    assert arl < arl_shewhart / 3


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


def test_dispense_variance_fit_recovers_known_parameters():
    rng = np.random.default_rng(4)
    target = rng.uniform(0.1, 8.0, 5000)
    error = rng.normal(0, np.sqrt(0.002**2 + (0.003 * target) ** 2))
    a, b = monitor.fit_dispense_variance(target, error)
    assert a == pytest.approx(0.002, rel=0.1)
    assert b == pytest.approx(0.003, rel=0.05)


def test_pooled_sigma_is_shared_across_streams_of_a_metric():
    rng = np.random.default_rng(5)
    rows = []
    for stream in ("A | m", "B | m"):
        for i in range(200):
            rows.append({"stream": stream, "metric": "m", "residual": rng.normal(), "phase1": i < 100})
    pts = pd.DataFrame(rows)
    pooled = monitor.phase1_limits(pts, "residual", pooled=True)
    separate = monitor.phase1_limits(pts, "residual", pooled=False)
    assert pooled["sigma"].nunique() == 1
    assert separate["sigma"].nunique() == 2


# ---------------------------------------------------------------------------
# Reconciliation causes
# ---------------------------------------------------------------------------


def _row(dispensed, recorded, target=1.0, prev=None, issue="value_mismatch"):
    return pd.Series(
        {"issue": issue, "dispensed_mass_g": dispensed, "recorded_mass_g": recorded, "target_mass_g": target, "prev_on_station_g": prev}
    )


@pytest.mark.parametrize(
    "row, cause",
    [
        (_row(0.4416, 4.4160), "decimal point shifted"),
        (_row(0.1234, 0.0123), "decimal point shifted"),
        (_row(0.3393, 0.3398, target=0.3398), "target saved instead of measured value"),
        (_row(0.4437, 3.7739, prev=3.7739), "previous dose on the station saved again"),
        (_row(0.8793, 0.8973), "digits transposed"),
        (_row(0.5000, 0.6120), "unexplained"),
        (_row(0.5, None, issue="not_uploaded"), "not uploaded"),
    ],
)
def test_likely_cause(row, cause):
    assert likely_cause(row) == cause


# ---------------------------------------------------------------------------
# Swap check
# ---------------------------------------------------------------------------


def _run_sheet():
    """One firing, three runs of different recipes with distinct signatures."""
    return pd.DataFrame(
        {
            "run_id": ["A", "B", "C"],
            "recipe_id": ["R1", "R2", "R3"],
            "firing_id": ["F1"] * 3,
            "measured_ts": ["2026-01-02 11:00:00"] * 3,
            "expected_recovered_g": [2.0, 5.0, 9.0],
            "recovered_mass_g": [2.0, 5.0, 9.0],
            "expected_d50_um": [2.0, 6.0, 12.0],
            "d50_um": [2.0, 6.0, 12.0],
        }
    )


STATS = dict(rec_center=0.0, rec_sigma=0.006, d50_center=0.0, d50_sigma=0.05)


def test_swap_check_finds_a_swapped_pair():
    rs = _run_sheet()
    rs.loc[[0, 1], ["recovered_mass_g", "d50_um"]] = rs.loc[[1, 0], ["recovered_mass_g", "d50_um"]].to_numpy()
    found = swaps.find_swaps(rs, **STATS)
    assert len(found) == 1
    assert {found["run_a"].iat[0], found["run_b"].iat[0]} == {"A", "B"}


def test_swap_check_ignores_a_single_bad_run():
    rs = _run_sheet()
    rs.loc[0, "recovered_mass_g"] = 2.6  # one run wrong, as an upload error would make it
    assert swaps.find_swaps(rs, **STATS).empty


def test_swap_check_ignores_clean_data():
    assert swaps.find_swaps(_run_sheet(), **STATS).empty


# ---------------------------------------------------------------------------
# Guard: detectors never read the answer key
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [*(ROOT / "src" / f"{m}.py" for m in ("detectors", "monitor", "reconcile", "swaps", "detect")),
     *(ROOT / "sql" / "checks").glob("*.sql")],
    ids=lambda p: p.name,
)
def test_detection_code_never_reads_ground_truth(path):
    # Docstrings may mention "the truth_* tables"; code must never name one.
    assert re.search(r"truth_[a-z]", path.read_text(encoding="utf-8")) is None
