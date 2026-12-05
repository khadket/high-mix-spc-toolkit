"""Tests for the simulator. All data is SIMULATED.

These check that the simulator does what src/config.py says it does: it is
reproducible, the fault-free twin shares the same normal noise, and each
injected fault changes exactly the records the ground truth says it changes.
"""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from config import SimConfig
from simulator import simulate


@pytest.fixture(scope="module")
def cfg():
    return SimConfig()


@pytest.fixture(scope="module")
def faulty(cfg):
    return simulate(cfg)


@pytest.fixture(scope="module")
def clean(cfg):
    return simulate(replace(cfg, faults_enabled=False))


def targets_of(tables, fault_type):
    faults = tables["truth_faults"]
    ids = faults.loc[faults["fault_type"] == fault_type, "fault_id"]
    t = tables["truth_fault_targets"]
    return t[t["fault_id"].isin(ids)]


def test_same_seed_gives_identical_data(cfg, faulty):
    again = simulate(cfg)
    for name, df in faulty.items():
        pd.testing.assert_frame_equal(df, again[name], obj=name)


def test_different_seed_gives_different_data(cfg, faulty):
    other = simulate(replace(cfg, seed=cfg.seed + 1))
    assert not faulty["dispense_log"]["dispensed_mass_g"].equals(other["dispense_log"]["dispensed_mass_g"])


def test_size_matches_the_lab_layout(cfg, faulty):
    runs_per_day = len(cfg.furnaces) * cfg.zones_per_furnace * cfg.crucibles_per_zone
    assert len(faulty["runs"]) == cfg.n_days * runs_per_day
    assert len(faulty["recipes"]) == cfg.n_recipes
    assert len(faulty["furnace_log"]) == cfg.n_days * len(cfg.furnaces) * cfg.zones_per_furnace


def test_firings_hold_one_program(faulty):
    runs = faulty["runs"].merge(faulty["recipes"][["recipe_id", "program_id"]], on="recipe_id")
    assert (runs.groupby("firing_id")["program_id"].nunique() == 1).all()


def test_clean_twin_has_no_faults(clean):
    assert clean["truth_faults"].empty
    assert clean["truth_fault_targets"].empty
    merged = clean["uploaded_records"].merge(clean["dispense_log"], on=["run_id", "precursor"])
    assert (merged["recorded_mass_g"] == merged["dispensed_mass_g"]).all()


def test_baseline_period_is_fault_free(cfg, faulty):
    first_fault = faulty["truth_faults"]["start_ts"].min()
    phase1_end = pd.Timestamp(cfg.start_date) + pd.offsets.BDay(cfg.phase1_days)
    assert pd.Timestamp(first_fault) >= phase1_end


def test_upload_mismatches_are_exactly_the_injected_errors(cfg, faulty):
    merged = faulty["uploaded_records"].merge(faulty["dispense_log"], on=["run_id", "precursor"])
    mismatched = set(merged.loc[merged["recorded_mass_g"] != merged["dispensed_mass_g"], "record_id"])
    injected = set(targets_of(faulty, "upload_error")["record_id"].astype(int))
    assert mismatched == injected
    assert len(injected) == len(cfg.upload_error_types)


def test_drift_moves_only_the_drifting_station(cfg, faulty, clean):
    a, b = faulty["dispense_log"], clean["dispense_log"]
    changed = set(a.loc[a["dispensed_mass_g"] != b["dispensed_mass_g"], "dispense_id"])
    hit = set(targets_of(faulty, "dispense_drift")["dispense_id"].astype(int))
    assert changed <= hit
    assert (a.loc[a["dispense_id"].isin(hit), "station_id"] == cfg.drift_station).all()
    # On the last drift day the over-dose is drift_rate * 15 days, up to rounding.
    rel = (a["dispensed_mass_g"] - b["dispensed_mass_g"]) / a["target_mass_g"]
    last_day = rel[a["dispense_id"].isin(hit)].max()
    expected = cfg.drift_rate_per_day * (cfg.drift_end_day - cfg.drift_start_day)
    assert last_day == pytest.approx(expected, abs=0.0005)


def test_hot_zone_is_invisible_in_the_furnace_log(faulty, clean):
    pd.testing.assert_frame_equal(faulty["furnace_log"], clean["furnace_log"])


def test_hot_zone_shifts_d50_by_the_configured_amount(cfg, faulty, clean):
    hot_runs = set(targets_of(faulty, "furnace_zone_hot")["run_id"])
    swapped = set(targets_of(faulty, "sample_swap")["run_id"])
    runs = faulty["runs"][["run_id", "sample_id"]]
    a = runs.merge(faulty["characterization"], on="sample_id").set_index("run_id")["d50_um"]
    b = runs.merge(clean["characterization"], on="sample_id").set_index("run_id")["d50_um"]
    only_hot = sorted(hot_runs - swapped)
    shift = np.log(a[only_hot] / b[only_hot])
    assert shift.to_numpy() == pytest.approx(cfg.d50_temp_sensitivity * cfg.hot_offset_c, abs=0.002)


def test_only_hot_zone_and_swapped_runs_change_d50(faulty, clean):
    a, b = faulty["characterization"], clean["characterization"]
    changed = set(a.loc[a["d50_um"] != b["d50_um"], "sample_id"])
    runs = faulty["runs"].set_index("run_id")["sample_id"]
    expected = set(runs[list(set(targets_of(faulty, "furnace_zone_hot")["run_id"]) | set(targets_of(faulty, "sample_swap")["run_id"]))])
    assert changed <= expected


def test_swaps_pair_different_recipes_in_one_firing(cfg, faulty):
    swaps = targets_of(faulty, "sample_swap")
    runs = faulty["runs"].set_index("run_id")
    assert swaps["fault_id"].nunique() == len(cfg.swap_days)
    for _, pair in swaps.groupby("fault_id"):
        two = runs.loc[pair["run_id"]]
        assert len(two) == 2
        assert two["firing_id"].nunique() == 1
        assert two["recipe_id"].nunique() == 2


def test_expected_recovery_matches_clean_data(clean):
    """Stored expectations are estimates, but they should be close on average."""
    up = clean["uploaded_records"].merge(clean["precursors"], on="precursor")
    up["stable"] = up["recorded_mass_g"] * (1 - up["volatile_loss_frac"])
    stable = up.groupby("run_id")["stable"].sum()
    runs = clean["runs"].merge(clean["recipes"], on="recipe_id").set_index("run_id")
    recovery = runs["recovered_mass_g"] / stable[runs.index]
    residual = recovery - runs["expected_recovery_frac"]
    assert abs(residual.mean()) < 0.002
    assert 0.003 < residual.std() < 0.008
