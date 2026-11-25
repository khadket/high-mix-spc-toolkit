"""Simulator for a high-mix powder synthesis lab. All output is SIMULATED.

simulate() returns every database table as a pandas DataFrame, keyed by table
name, ready for database.write_database().

Each run goes through six steps:
  1. dispensing        precursor powders weighed out on a dispensing station
  2. mixing            powders mixed; a little mass stays in the jar
  3. pressing          mixture pressed into a pellet; a little sticks to the die
  4. reaction          pellet fired in one furnace zone; carbonates lose CO2
  5. recovery          fired powder scraped out and weighed
  6. characterization  particle size (D50) measured on the recovered powder

Normal noise is added at every step. Four kinds of fault are injected on top,
and each one is written to the truth_* tables so that detection can be scored.
Detectors must never read the truth_* tables.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from itertools import combinations

import numpy as np
import pandas as pd

from config import PRECURSORS, PROGRAMS, SimConfig

CO2_G_MOL = 44.01
MASS_DECIMALS = 4  # balances read to 0.1 mg
MIN_ERROR_G = 0.0005  # an injected upload error must change the value by at least 0.5 mg
TS_FMT = "%Y-%m-%d %H:%M:%S"

# One random stream per part of the simulation. Each stream is seeded from the
# master seed, so the whole data set is reproducible, and changing how one part
# draws numbers (for example the fault settings) leaves the other parts'
# numbers unchanged. That is what makes the fault-free twin an exact twin.
STREAMS = ("recipes", "schedule", "dispense", "process", "measure", "faults")


def make_streams(seed: int) -> dict[str, np.random.Generator]:
    children = np.random.SeedSequence(seed).spawn(len(STREAMS))
    return {name: np.random.default_rng(child) for name, child in zip(STREAMS, children)}


def working_days(cfg: SimConfig) -> pd.DatetimeIndex:
    return pd.bdate_range(cfg.start_date, periods=cfg.n_days)


def _day_ts(days: pd.DatetimeIndex, day_index: int) -> str:
    """Midnight at the start of a working day, or the next one after the last."""
    if day_index < len(days):
        return days[day_index].strftime(TS_FMT)
    return (days[-1] + pd.offsets.BDay(day_index - len(days) + 1)).strftime(TS_FMT)


# ---------------------------------------------------------------------------
# Reference tables
# ---------------------------------------------------------------------------


def build_precursors() -> pd.DataFrame:
    rows = [
        {
            "precursor": name,
            "molar_mass_g_mol": molar_mass,
            # Fraction of the powder's mass that leaves as CO2 when fired.
            "volatile_loss_frac": round(n_co2 * CO2_G_MOL / molar_mass, 4),
            "dispense_station": station,
        }
        for name, (molar_mass, n_co2, station) in PRECURSORS.items()
    ]
    return pd.DataFrame(rows)


def build_recipes(cfg: SimConfig, rng: np.random.Generator, precursors: pd.DataFrame):
    """Return (recipes, recipe_components, truth_recipe_params)."""
    names = list(precursors["precursor"])
    loss = dict(zip(precursors["precursor"], precursors["volatile_loss_frac"]))
    stable = [n for n in names if loss[n] == 0.0]
    program_ids = list(PROGRAMS)

    recipe_rows, component_rows, truth_rows = [], [], []
    for i in range(cfg.n_recipes):
        recipe_id = f"R{i + 1:02d}"
        k = int(rng.choice(cfg.precursor_count_choices, p=cfg.precursor_count_probs))
        # Every recipe has at least one stable oxide, as most solid-state
        # recipes do; the other powders can be anything.
        first = str(rng.choice(stable))
        others = [n for n in names if n != first]
        chosen = [first, *(str(x) for x in rng.choice(others, size=k - 1, replace=False))]
        fracs = cfg.min_component_frac + (1 - k * cfg.min_component_frac) * rng.dirichlet(np.full(k, 2.0))
        batch = float(rng.choice(cfg.batch_masses_g, p=cfg.batch_mass_probs))
        targets = np.round(batch * fracs, MASS_DECIMALS)
        theoretical_yield = float(sum(t * (1 - loss[p]) for p, t in zip(chosen, targets)) / targets.sum())
        program = str(rng.choice(program_ids))
        setpoint, dwell = PROGRAMS[program]

        handling_true = rng.uniform(*cfg.handling_loss_range)
        handling_estimate = handling_true + rng.normal(0.0, cfg.dev_recovery_sd)
        expected_recovery = (1 - cfg.mix_loss_mean) * (1 - cfg.press_loss_mean) * (1 - handling_estimate)
        log_d50_expected = rng.uniform(np.log(cfg.d50_range_um[0]), np.log(cfg.d50_range_um[1]))
        log_d50_true = log_d50_expected + rng.normal(0.0, cfg.dev_log_d50_sd)

        recipe_rows.append(
            {
                "recipe_id": recipe_id,
                "program_id": program,
                "setpoint_c": setpoint,
                "dwell_min": dwell,
                "n_precursors": k,
                "batch_mass_g": round(float(targets.sum()), MASS_DECIMALS),
                "theoretical_yield": round(theoretical_yield, 4),
                "expected_recovery_frac": round(expected_recovery, 4),
                "expected_d50_um": round(float(np.exp(log_d50_expected)), 3),
            }
        )
        for order, (precursor, target) in enumerate(zip(chosen, targets), start=1):
            component_rows.append(
                {"recipe_id": recipe_id, "precursor": precursor, "addition_order": order, "target_mass_g": float(target)}
            )
        truth_rows.append(
            {
                "recipe_id": recipe_id,
                "handling_loss_true": round(handling_true, 5),
                "true_recovery_frac": round((1 - cfg.mix_loss_mean) * (1 - cfg.press_loss_mean) * (1 - handling_true), 5),
                "true_d50_um": round(float(np.exp(log_d50_true)), 4),
            }
        )

    # How often each recipe gets run. A flat Dirichlet gives a few popular
    # recipes and a long tail of rare ones, which is the high-mix condition:
    # most recipes have too few runs to set their own control limits.
    weights = rng.dirichlet(np.ones(cfg.n_recipes))
    truth = pd.DataFrame(truth_rows)
    truth.insert(1, "popularity_weight", np.round(weights, 5))
    return pd.DataFrame(recipe_rows), pd.DataFrame(component_rows), truth


# ---------------------------------------------------------------------------
# Schedule
# ---------------------------------------------------------------------------


def schedule_runs(cfg: SimConfig, rng: np.random.Generator, recipes: pd.DataFrame, weights: np.ndarray):
    """Assign recipes to firings. Return (runs, firings) skeletons."""
    days = working_days(cfg)
    program_ids = list(PROGRAMS)
    recipe_program = recipes["program_id"].to_numpy()
    recipe_ids = recipes["recipe_id"].to_numpy()
    program_weight = np.array([weights[recipe_program == p].sum() for p in program_ids])
    program_p = program_weight / program_weight.sum()
    per_firing = cfg.zones_per_furnace * cfg.crucibles_per_zone

    run_rows, firing_rows = [], []
    n = 0
    for d, day in enumerate(days):
        seq = 0
        for furnace in cfg.furnaces:
            # Pick tonight's program in proportion to demand, then fill the
            # furnace with runs of recipes that use that program.
            program = str(rng.choice(program_ids, p=program_p))
            mask = recipe_program == program
            picks = rng.choice(recipe_ids[mask], size=per_firing, p=weights[mask] / weights[mask].sum())
            firing_id = f"{furnace}-{day:%Y%m%d}"
            setpoint, dwell = PROGRAMS[program]
            firing_rows.append(
                {
                    "firing_id": firing_id,
                    "furnace_id": furnace,
                    "program_id": program,
                    "setpoint_c": setpoint,
                    "program_dwell_min": dwell,
                    "day_index": d,
                    "start_ts": (day + pd.Timedelta(hours=17)).strftime(TS_FMT),
                }
            )
            for position, recipe_id in enumerate(picks, start=1):
                n += 1
                run_rows.append(
                    {
                        "run_id": f"RUN-{n:04d}",
                        "sample_id": f"S{10000 + n}",
                        "recipe_id": str(recipe_id),
                        "day_index": d,
                        "seq_in_day": seq,
                        "run_date": day,
                        "mixer_id": str(rng.choice(cfg.mixers)),
                        "firing_id": firing_id,
                        "furnace_id": furnace,
                        "zone": (position - 1) // cfg.crucibles_per_zone + 1,
                        "position": position,
                    }
                )
                seq += 1
    return pd.DataFrame(run_rows), pd.DataFrame(firing_rows)


# ---------------------------------------------------------------------------
# Step 1: dispensing
# ---------------------------------------------------------------------------


def drift_bias(cfg: SimConfig, station: np.ndarray, day: np.ndarray) -> np.ndarray:
    """Fractional over-dose from the dispense drift fault (0 when inactive)."""
    if not cfg.faults_enabled:
        return np.zeros(len(day))
    active = (station == cfg.drift_station) & (day >= cfg.drift_start_day) & (day < cfg.drift_end_day)
    return np.where(active, cfg.drift_rate_per_day * (day - cfg.drift_start_day + 1), 0.0)


def simulate_dispensing(cfg, rng, runs, components, precursors) -> pd.DataFrame:
    d = runs[["run_id", "recipe_id", "day_index", "seq_in_day", "run_date"]].merge(
        components, on="recipe_id", how="left"
    )
    d = d.merge(precursors[["precursor", "dispense_station"]], on="precursor", how="left")
    d = d.sort_values(["run_id", "addition_order"], kind="stable").reset_index(drop=True)

    target = d["target_mass_g"].to_numpy()
    sd = np.sqrt(cfg.dispense_abs_sd_g**2 + (cfg.dispense_rel_sd * target) ** 2)
    noise = rng.normal(0.0, 1.0, len(d)) * sd
    bias = drift_bias(cfg, d["dispense_station"].to_numpy(), d["day_index"].to_numpy())
    d["dispensed_mass_g"] = np.round(target * (1 + bias) + noise, MASS_DECIMALS)
    d["drift_bias"] = bias

    # Runs are dispensed one after another from 08:00, 15 min per run,
    # 4 min per powder.
    offset_min = d["seq_in_day"] * 15 + (d["addition_order"] - 1) * 4
    d["dispensed_ts"] = (d["run_date"] + pd.Timedelta(hours=8) + pd.to_timedelta(offset_min, unit="min")).dt.strftime(TS_FMT)
    d.insert(0, "dispense_id", np.arange(1, len(d) + 1))
    return d


# ---------------------------------------------------------------------------
# Step 4 (furnace side): one log row per firing per zone
# ---------------------------------------------------------------------------


def simulate_furnace(cfg, rng, firings) -> pd.DataFrame:
    zones = np.arange(1, cfg.zones_per_furnace + 1)
    fl = firings.loc[firings.index.repeat(len(zones))].reset_index(drop=True)
    fl["zone"] = np.tile(zones, len(firings))
    n = len(fl)
    fl["tc_mean_c"] = np.round(fl["setpoint_c"] + rng.normal(0.0, cfg.tc_control_sd_c, n), 1)
    fl["tc_max_c"] = np.round(fl["tc_mean_c"] + np.abs(rng.normal(cfg.overshoot_mean_c, cfg.overshoot_sd_c, n)), 1)
    fl["dwell_min"] = np.round(fl["program_dwell_min"] + rng.normal(0.0, cfg.dwell_sd_min, n), 1)
    # Thermocouple error = actual zone temperature minus what the control
    # thermocouple reports. Hidden from the log; used only to simulate product.
    hot = (
        (fl["furnace_id"] == cfg.hot_furnace)
        & (fl["zone"] == cfg.hot_zone)
        & (fl["day_index"] >= cfg.hot_start_day)
        & (fl["day_index"] < cfg.hot_end_day)
    ).to_numpy()
    fl["tc_error_c"] = np.where(hot & cfg.faults_enabled, cfg.hot_offset_c, 0.0)
    return fl


# ---------------------------------------------------------------------------
# Steps 2 to 6 for each run
# ---------------------------------------------------------------------------


def simulate_downstream(cfg, streams, runs, recipe_truth, dispense, precursors, furnace_log):
    """Mixing, pressing, reaction, recovery and characterization.

    Returns (runs with step values, characterization table, swap list).
    """
    proc, meas, faults = streams["process"], streams["measure"], streams["faults"]
    n = len(runs)

    # What actually went into each crucible (true dispensed masses).
    loss = dispense["precursor"].map(dict(zip(precursors["precursor"], precursors["volatile_loss_frac"])))
    per_run = (
        dispense.assign(stable_mass=dispense["dispensed_mass_g"] * (1 - loss))
        .groupby("run_id", sort=False)
        .agg(m_in=("dispensed_mass_g", "sum"), m_stable=("stable_mass", "sum"))
        .reindex(runs["run_id"])
    )
    m_in = per_run["m_in"].to_numpy()
    y_theo = (per_run["m_stable"] / per_run["m_in"]).to_numpy()

    # Step 2: mixing
    mix_min = np.round(cfg.mix_min + proc.normal(0.0, cfg.mix_timer_sd_min, n), 1)
    mix_loss = np.clip(proc.normal(cfg.mix_loss_mean, cfg.mix_loss_sd, n), 0.0, None)

    # Step 3: pressing
    press_mpa = np.round(proc.normal(cfg.press_setpoint_mpa, cfg.press_sd_mpa, n), 1)
    press_loss = np.clip(proc.normal(cfg.press_loss_mean, cfg.press_loss_sd, n), 0.0, None)

    # Step 4: reaction. Actual crucible temperature = thermocouple reading
    # + thermocouple error (the hot zone fault) + position in the zone.
    zone = runs[["firing_id", "zone"]].merge(
        furnace_log[["firing_id", "zone", "setpoint_c", "tc_mean_c", "tc_error_c"]], on=["firing_id", "zone"], how="left"
    )
    actual_temp = zone["tc_mean_c"].to_numpy() + zone["tc_error_c"].to_numpy() + proc.normal(0.0, cfg.zone_position_sd_c, n)
    temp_dev = actual_temp - zone["setpoint_c"].to_numpy()
    yield_dev = proc.normal(0.0, cfg.yield_rel_sd, n)

    # Step 5: recovery
    truth = recipe_truth.set_index("recipe_id").loc[runs["recipe_id"]]
    handling = np.clip(truth["handling_loss_true"].to_numpy() + proc.normal(0.0, cfg.handling_loss_sd, n), 0.0, None)
    recovered_true = m_in * (1 - mix_loss) * (1 - press_loss) * y_theo * (1 + yield_dev) * (1 - handling)

    # Step 6: the powder's true particle size.
    log_d50_true = (
        np.log(truth["true_d50_um"].to_numpy())
        + cfg.d50_temp_sensitivity * temp_dev
        + proc.normal(0.0, cfg.d50_process_log_sd, n)
    )

    # Fault (c): label swaps at unloading. physical[i] is the run whose powder
    # ends up under run i's label.
    physical = np.arange(n)
    swaps = []
    if cfg.faults_enabled:
        for day in cfg.swap_days:
            if day >= cfg.n_days:
                continue
            furnace = str(faults.choice(cfg.furnaces))
            idx = np.flatnonzero((runs["day_index"] == day).to_numpy() & (runs["furnace_id"] == furnace).to_numpy())
            # Swaps between runs of the same recipe are harmless and invisible,
            # so the injected ones are always between different recipes.
            pairs = [(a, b) for a, b in combinations(idx, 2) if runs["recipe_id"].iat[a] != runs["recipe_id"].iat[b]]
            a, b = pairs[int(faults.integers(len(pairs)))]
            physical[a], physical[b] = b, a
            swaps.append((int(a), int(b)))

    # Weighing and measuring happen after the swap, on whatever powder carries
    # each label.
    recovered = np.round(recovered_true[physical] + meas.normal(0.0, cfg.recovery_balance_sd_g, n), MASS_DECIMALS)
    d50 = np.round(np.exp(log_d50_true[physical] + meas.normal(0.0, cfg.d50_measure_log_sd, n)), 3)

    # Timestamps: unload the next working day from 08:30, measure from 11:00.
    unload_day = runs["run_date"] + pd.offsets.BDay(1)
    unload_ts = unload_day + pd.Timedelta(hours=8, minutes=30) + pd.to_timedelta(runs["seq_in_day"] * 3, unit="min")
    measured_ts = unload_day + pd.Timedelta(hours=11) + pd.to_timedelta(runs["seq_in_day"] * 8, unit="min")

    out = runs.copy()
    out["mix_min"] = mix_min
    out["press_id"] = cfg.press_id
    out["press_mpa"] = press_mpa
    out["unload_ts"] = unload_ts.dt.strftime(TS_FMT)
    out["recovered_mass_g"] = recovered
    out["temp_dev_c"] = temp_dev  # hidden

    characterization = pd.DataFrame(
        {
            "char_id": np.arange(1, n + 1),
            "sample_id": runs["sample_id"].to_numpy(),
            "instrument_id": cfg.psa_id,
            "measured_ts": measured_ts.dt.strftime(TS_FMT).to_numpy(),
            "d50_um": d50,
        }
    )
    return out, characterization, swaps


# ---------------------------------------------------------------------------
# Upload to the lab database, with fault (d)
# ---------------------------------------------------------------------------


def _transposed_digits(value: float, rng: np.random.Generator) -> float | None:
    s = f"{value:.{MASS_DECIMALS}f}"
    spots = [i for i in range(len(s) - 1) if s[i].isdigit() and s[i + 1].isdigit() and s[i] != s[i + 1]]
    if not spots:
        return None
    i = int(rng.choice(spots))
    return float(s[:i] + s[i + 1] + s[i] + s[i + 2 :])


def _corrupt(kind: str, up: pd.DataFrame, i: int, rng: np.random.Generator) -> float | None:
    """Return the wrong value that gets uploaded for row i, or None if not possible."""
    actual = up.at[i, "dispensed_mass_g"]
    if kind == "transposed_digits":  # two adjacent digits typed in the wrong order
        return _transposed_digits(actual, rng)
    if kind == "decimal_shift":  # decimal point in the wrong place
        return round(actual * 10 if rng.random() < 0.5 else actual / 10, MASS_DECIMALS)
    if kind == "target_copied":  # the target was saved instead of the measured value
        return float(up.at[i, "target_mass_g"])
    if kind == "stale_value":  # the previous dose on the same station was saved again
        prev = up[(up["dispense_station"] == up.at[i, "dispense_station"]) & (up["dispensed_ts"] < up.at[i, "dispensed_ts"])]
        return None if prev.empty else float(prev["dispensed_mass_g"].iloc[-1])
    raise ValueError(f"unknown upload error type: {kind}")


def simulate_upload(cfg, rng, dispense):
    """Copy the station log to the lab database, then corrupt a few values.

    Returns (uploaded_records with helper columns, list of upload error dicts).
    """
    up = dispense[
        ["dispense_id", "run_id", "precursor", "target_mass_g", "dispensed_mass_g", "dispensed_ts", "dispense_station", "day_index"]
    ].copy()
    up["recorded_mass_g"] = up["dispensed_mass_g"]
    # Each run's records are uploaded one minute after its last dose.
    last = pd.to_datetime(up.groupby("run_id")["dispensed_ts"].transform("max"))
    up["uploaded_ts"] = (last + pd.Timedelta(minutes=1)).dt.strftime(TS_FMT)
    # The lab database has its own key. It is not the station's dispense_id,
    # so a reconciliation has to join on (run_id, precursor).
    up["record_id"] = up["dispense_id"] + 50000

    errors = []
    if cfg.faults_enabled:
        lo, hi = cfg.upload_error_day_range
        hi = min(hi, cfg.n_days - 1)
        used: set[int] = set()
        for kind in cfg.upload_error_types:
            for _ in range(200):
                day = int(rng.integers(lo, hi + 1))
                candidates = up.index[(up["day_index"] == day).to_numpy() & ~up.index.isin(list(used))]
                if len(candidates) == 0:
                    continue
                i = int(rng.choice(candidates))
                wrong = _corrupt(kind, up, i, rng)
                if wrong is not None and abs(wrong - up.at[i, "dispensed_mass_g"]) >= MIN_ERROR_G:
                    break
            else:
                raise RuntimeError(f"could not place upload error of type {kind}")
            used.add(i)
            up.at[i, "recorded_mass_g"] = round(wrong, MASS_DECIMALS)
            errors.append({"kind": kind, "index": i})
    return up, errors


# ---------------------------------------------------------------------------
# Ground truth
# ---------------------------------------------------------------------------


def build_truth(cfg, days, runs, dispense, furnace_log, uploaded, swaps, upload_errors):
    faults, targets = [], []

    def add_fault(fault_type, equipment_id, start_ts, end_ts, magnitude, unit, description):
        fault_id = f"F{len(faults) + 1:02d}"
        faults.append(
            {
                "fault_id": fault_id,
                "fault_type": fault_type,
                "equipment_id": equipment_id,
                "start_ts": start_ts,
                "end_ts": end_ts,
                "magnitude": magnitude,
                "magnitude_unit": unit,
                "description": description,
            }
        )
        return fault_id

    if cfg.faults_enabled:
        # (a) dispense drift
        affected = dispense[dispense["drift_bias"] > 0]
        if not affected.empty:
            final_bias = affected["drift_bias"].max()
            fid = add_fault(
                "dispense_drift",
                cfg.drift_station,
                _day_ts(days, cfg.drift_start_day),
                _day_ts(days, cfg.drift_end_day),
                cfg.drift_rate_per_day,
                "fraction of target per working day",
                f"{cfg.drift_station} over-doses by a growing fraction of target "
                f"({cfg.drift_rate_per_day:.2%} per working day, {final_bias:.2%} at the end). "
                "Fixed by recalibration at end_ts.",
            )
            targets += [{"fault_id": fid, "run_id": r, "dispense_id": int(d), "record_id": None}
                        for r, d in zip(affected["run_id"], affected["dispense_id"])]

        # (b) hot furnace zone
        hot = furnace_log[furnace_log["tc_error_c"] > 0]
        if not hot.empty:
            fid = add_fault(
                "furnace_zone_hot",
                f"{cfg.hot_furnace} zone {cfg.hot_zone}",
                hot["start_ts"].min(),
                _day_ts(days, cfg.hot_end_day),
                cfg.hot_offset_c,
                "C above setpoint",
                f"Control thermocouple reads {cfg.hot_offset_c:.0f} C low, so the zone runs "
                f"{cfg.hot_offset_c:.0f} C hot while the furnace log looks normal. "
                "Thermocouple replaced at end_ts.",
            )
            hot_keys = set(zip(hot["firing_id"], hot["zone"]))
            hit = runs[[k in hot_keys for k in zip(runs["firing_id"], runs["zone"])]]
            targets += [{"fault_id": fid, "run_id": r, "dispense_id": None, "record_id": None} for r in hit["run_id"]]

        # (c) sample swaps
        for a, b in swaps:
            ra, rb = runs.iloc[a], runs.iloc[b]
            fid = add_fault(
                "sample_swap",
                ra["furnace_id"],
                ra["unload_ts"],
                ra["unload_ts"],
                None,
                None,
                f"{ra['run_id']} ({ra['recipe_id']}) and {rb['run_id']} ({rb['recipe_id']}) "
                f"swapped labels when unloading firing {ra['firing_id']}.",
            )
            targets += [{"fault_id": fid, "run_id": r, "dispense_id": None, "record_id": None}
                        for r in (ra["run_id"], rb["run_id"])]

        # (d) upload errors
        for err in upload_errors:
            row = uploaded.loc[err["index"]]
            delta = row["recorded_mass_g"] - row["dispensed_mass_g"]
            fid = add_fault(
                "upload_error",
                row["dispense_station"],
                row["uploaded_ts"],
                row["uploaded_ts"],
                round(float(delta), MASS_DECIMALS),
                "g (recorded minus dispensed)",
                f"{err['kind']}: {row['precursor']} for {row['run_id']} dispensed "
                f"{row['dispensed_mass_g']:.4f} g, uploaded as {row['recorded_mass_g']:.4f} g.",
            )
            targets.append(
                {"fault_id": fid, "run_id": row["run_id"], "dispense_id": int(row["dispense_id"]), "record_id": int(row["record_id"])}
            )

    fault_cols = ["fault_id", "fault_type", "equipment_id", "start_ts", "end_ts", "magnitude", "magnitude_unit", "description"]
    target_cols = ["fault_id", "run_id", "dispense_id", "record_id"]
    truth_faults = pd.DataFrame(faults, columns=fault_cols)
    truth_targets = pd.DataFrame(targets, columns=target_cols)
    truth_faults["magnitude"] = truth_faults["magnitude"].astype("float64")
    for col in ("dispense_id", "record_id"):
        truth_targets[col] = truth_targets[col].astype("Int64")
    return truth_faults, truth_targets


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def simulate(cfg: SimConfig | None = None) -> dict[str, pd.DataFrame]:
    """Run the whole simulation. Returns {table name: DataFrame}."""
    cfg = cfg or SimConfig()
    streams = make_streams(cfg.seed)
    days = working_days(cfg)

    precursors = build_precursors()
    recipes, components, recipe_truth = build_recipes(cfg, streams["recipes"], precursors)
    runs, firings = schedule_runs(cfg, streams["schedule"], recipes, recipe_truth["popularity_weight"].to_numpy())
    furnace_log = simulate_furnace(cfg, streams["process"], firings)
    dispense = simulate_dispensing(cfg, streams["dispense"], runs, components, precursors)
    runs, characterization, swaps = simulate_downstream(cfg, streams, runs, recipe_truth, dispense, precursors, furnace_log)
    uploaded, upload_errors = simulate_upload(cfg, streams["faults"], dispense)
    truth_faults, truth_targets = build_truth(cfg, days, runs, dispense, furnace_log, uploaded, swaps, upload_errors)

    metadata = pd.DataFrame(
        [
            ("data_origin", "SIMULATED. Generated by src/simulator.py. No real lab data."),
            ("seed", str(cfg.seed)),
            ("faults_enabled", str(cfg.faults_enabled)),
            ("phase1_end_ts", _day_ts(days, cfg.phase1_days)),
            ("config_json", json.dumps(asdict(cfg))),
        ],
        columns=["key", "value"],
    )

    runs_out = runs.assign(run_date=runs["run_date"].dt.strftime("%Y-%m-%d"))
    return {
        "sim_metadata": metadata,
        "precursors": precursors,
        "recipes": recipes,
        "recipe_components": components,
        "furnace_log": furnace_log[
            ["firing_id", "furnace_id", "zone", "program_id", "setpoint_c", "start_ts", "dwell_min", "tc_mean_c", "tc_max_c"]
        ],
        "runs": runs_out[
            [
                "run_id", "sample_id", "recipe_id", "run_date", "mixer_id", "mix_min", "press_id", "press_mpa",
                "firing_id", "zone", "position", "unload_ts", "recovered_mass_g",
            ]
        ],
        "dispense_log": dispense.rename(columns={"dispense_station": "station_id"})[
            ["dispense_id", "run_id", "station_id", "precursor", "target_mass_g", "dispensed_mass_g", "dispensed_ts"]
        ],
        "uploaded_records": uploaded[["record_id", "run_id", "precursor", "target_mass_g", "recorded_mass_g", "uploaded_ts"]],
        "characterization": characterization,
        "truth_faults": truth_faults,
        "truth_fault_targets": truth_targets,
        "truth_recipe_params": recipe_truth,
    }
