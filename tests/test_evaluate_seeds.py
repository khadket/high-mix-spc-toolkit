"""Tests for the robustness checks. Synthetic data only, so they run fast."""

import pandas as pd

from evaluate_seeds import summarize_power, summarize_seeds, swap_power

STATS = (0.0, 0.006, 0.0, 0.05)  # recovery center, sigma, D50 center, sigma


def _firing(extra=None):
    rows = [
        ("A", "R1", 2.0, 2.0),
        ("B", "R2", 5.0, 6.0),
        ("C", "R3", 9.0, 12.0),
    ]
    if extra:
        rows.append(extra)
    return pd.DataFrame(
        {
            "run_id": [r[0] for r in rows],
            "recipe_id": [r[1] for r in rows],
            "firing_id": "F1",
            "measured_ts": "2026-01-02 11:00:00",
            "expected_recovered_g": [r[2] for r in rows],
            "recovered_mass_g": [r[2] for r in rows],
            "expected_d50_um": [r[3] for r in rows],
            "d50_um": [r[3] for r in rows],
        }
    )


def test_swaps_between_distinct_recipes_are_all_caught():
    power = swap_power(_firing(), STATS)
    assert len(power) == 3
    assert power["caught"].all()


def test_a_swap_between_near_identical_recipes_is_missed():
    # D is a different recipe with almost the same mass and D50 as A.
    power = swap_power(_firing(extra=("D", "R4", 2.002, 2.02)), STATS)
    pair = power[(power["run_a"] == "A") & (power["run_b"] == "D")]
    assert len(pair) == 1 and not pair["caught"].iat[0]
    assert pair["mass_ratio"].iat[0] < 1.01 and pair["d50_ratio"].iat[0] < 1.02


def test_summarize_seeds_counts_and_delays():
    detail = pd.DataFrame(
        {
            "seed": [1, 2, 3],
            "fault_type": ["dispense_drift"] * 3,
            "approach": ["normalized"] * 3,
            "method": ["ewma"] * 3,
            "detected": [True, True, False],
            "delay_workdays": [3.0, 5.0, None],
        }
    )
    far = pd.DataFrame({"seed": [1, 2, 3], "approach": "normalized", "method": "ewma", "false_alarms_per_week": [1.0, 2.0, 3.0]})
    row = summarize_seeds(detail, far).set_index("method").loc["Normalized (recipe residuals): EWMA"]
    assert row["drift_caught"] == "2 of 3"
    assert row["drift_days"] == "4 (3 to 5)"
    assert row["false_alarms_per_week"] == "2.0 (1.0 to 3.0)"


def test_summarize_power_bins_by_how_similar_the_recipes_are():
    power = pd.DataFrame({"caught": [False, True, True], "mass_ratio": [1.01, 1.01, 1.5], "d50_ratio": [1.05, 3.0, 1.05]})
    table = summarize_power(power).set_index("d50_ratio")
    assert table.loc["under 1.1x", "similar_mass"] == "0% of 1"
    assert table.loc["under 1.1x", "different_mass"] == "100% of 1"
    assert table.loc["2x or more", "similar_mass"] == "100% of 1"
