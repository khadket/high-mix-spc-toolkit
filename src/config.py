"""Settings for the simulated high-mix powder synthesis lab.

All data produced from these settings is SIMULATED. Every value below is a
modeling choice. The comment next to it gives the reason, so the choice can be
defended or changed. LEARNING.md collects the same choices in one table.

None of the noise levels come from a datasheet or a real lab. They are set to
plausible orders of magnitude. A real lab would replace them with its own
measurement-system and process data.
"""

from __future__ import annotations

from dataclasses import dataclass

# Precursor powders: molar mass (g/mol), CO2 released per formula unit when
# fired, and the dispensing station that holds the powder.
# Carbonates lose CO2 on calcination (for example Li2CO3 -> Li2O + CO2).
# The oxides are treated as stable.
PRECURSORS: dict[str, tuple[float, int, str]] = {
    "Li2CO3": (73.89, 1, "DISP-1"),
    "Na2CO3": (105.99, 1, "DISP-1"),
    "CaCO3": (100.09, 1, "DISP-1"),
    "SrCO3": (147.63, 1, "DISP-1"),
    "BaCO3": (197.34, 1, "DISP-1"),
    "MgO": (40.30, 0, "DISP-1"),
    "TiO2": (79.87, 0, "DISP-2"),
    "ZrO2": (123.22, 0, "DISP-2"),
    "Fe2O3": (159.69, 0, "DISP-2"),
    "NiO": (74.69, 0, "DISP-2"),
    "Nb2O5": (265.81, 0, "DISP-2"),
    "La2O3": (325.81, 0, "DISP-2"),
}

# Firing programs: setpoint (C) and dwell at setpoint (min).
# All crucibles in one firing share one program, so the lab has to group each
# day's runs by program. That is how a real furnace schedule works.
PROGRAMS: dict[str, tuple[float, int]] = {
    "P900": (900.0, 360),
    "P1000": (1000.0, 480),
    "P1100": (1100.0, 600),
    "P1200": (1200.0, 720),
}

UPLOAD_ERROR_TYPES = ("transposed_digits", "decimal_shift", "target_copied", "stale_value")


@dataclass(frozen=True)
class SimConfig:
    # ---- Calendar -------------------------------------------------------
    seed: int = 20260302
    start_date: str = "2026-03-02"  # a Monday. The calendar is simulated.
    # 8 weeks of working days. With 12 runs a day that gives 480 runs: enough
    # for a two week baseline plus several weeks with faults and recovery.
    n_days: int = 40
    # The first two weeks have no faults. Milestone 2 sets control limits from
    # this period, which is how Phase I works in SPC: estimate limits from data
    # believed to be in control, then monitor new data against them.
    phase1_days: int = 10

    # ---- Lab layout -----------------------------------------------------
    # Two furnaces, each fired once per working day (overnight, because dwells
    # are 6 to 12 h). Each furnace has 3 heating zones with 2 crucibles each,
    # so one firing holds 6 runs and the lab does 12 runs a day.
    furnaces: tuple[str, ...] = ("FURN-1", "FURN-2")
    zones_per_furnace: int = 3
    crucibles_per_zone: int = 2
    mixers: tuple[str, ...] = ("MIX-1", "MIX-2")
    press_id: str = "PRESS-1"
    psa_id: str = "PSA-1"  # particle size analyzer (laser diffraction)

    # ---- Recipes --------------------------------------------------------
    n_recipes: int = 40
    # Most recipes combine 2 or 3 powders; a few use 4.
    precursor_count_choices: tuple[int, ...] = (2, 3, 4)
    precursor_count_probs: tuple[float, ...] = (0.4, 0.4, 0.2)
    # Total batch mass in grams. Gram scale is typical for screening work.
    batch_masses_g: tuple[float, ...] = (2.0, 5.0, 10.0)
    batch_mass_probs: tuple[float, ...] = (0.3, 0.5, 0.2)
    # Each powder is at least 5% of the batch, so the smallest dose is 0.1 g.
    min_component_frac: float = 0.05
    # Expected particle size (D50) per recipe, drawn log-uniform over this range.
    d50_range_um: tuple[float, float] = (1.5, 15.0)
    # Mass lost when scraping fired powder out of the crucible. It differs by
    # recipe because fine or sticky powders leave more behind.
    handling_loss_range: tuple[float, float] = (0.005, 0.025)
    # The expected values stored in the recipes table come from a few
    # development runs, so they are estimates. These are the errors in those
    # estimates (true value minus stored value). They are about 0.4 sigma of
    # run-to-run noise: small, but enough that "expected" is not exact.
    dev_recovery_sd: float = 0.002  # absolute, on the recovery fraction
    dev_log_d50_sd: float = 0.02  # on log(D50)

    # ---- Dispensing -----------------------------------------------------
    # Dispense error sd = sqrt(abs^2 + (rel * target)^2).
    # The 2 mg floor covers balance noise and the last few particles at small
    # doses. The 0.3% part covers overshoot that scales with dose size.
    # Result: 3 sigma is about 1% of target at gram scale and larger in
    # relative terms for 0.1 g doses.
    dispense_abs_sd_g: float = 0.002
    dispense_rel_sd: float = 0.003
    # Pass/fail tolerance an operator checks on each dose (a specification
    # limit, not a control limit). The injected drift stays inside it.
    dispense_tolerance_rel: float = 0.02

    # ---- Mixing ---------------------------------------------------------
    mix_min: float = 30.0
    mix_timer_sd_min: float = 0.3
    # Powder left on jar walls and mixing media.
    mix_loss_mean: float = 0.006
    mix_loss_sd: float = 0.002

    # ---- Pressing -------------------------------------------------------
    press_setpoint_mpa: float = 150.0
    press_sd_mpa: float = 2.0
    # Powder sticking to the die.
    press_loss_mean: float = 0.003
    press_loss_sd: float = 0.001

    # ---- Reaction (firing) ----------------------------------------------
    # Relative scatter in the fired mass beyond the theoretical CO2 loss:
    # incomplete decomposition, moisture pick-up on cooling.
    yield_rel_sd: float = 0.0025
    # How closely the controller holds the control thermocouple at setpoint.
    tc_control_sd_c: float = 0.7
    # Difference between the thermocouple and a crucible's actual temperature
    # (zone non-uniformity), drawn per crucible.
    zone_position_sd_c: float = 2.0
    overshoot_mean_c: float = 4.0
    overshoot_sd_c: float = 1.5
    dwell_sd_min: float = 2.0

    # ---- Recovery -------------------------------------------------------
    handling_loss_sd: float = 0.004
    recovery_balance_sd_g: float = 0.0005

    # ---- Characterization (particle size D50) ---------------------------
    # Fired powders coarsen with temperature. Assumed: log(D50) rises by 0.005
    # per C above setpoint (about 0.5% per C).
    d50_temp_sensitivity: float = 0.005
    # Batch-to-batch scatter in the powder itself, on log(D50).
    d50_process_log_sd: float = 0.04
    # Repeatability of the analyzer, on log(D50).
    d50_measure_log_sd: float = 0.03

    # ---- Faults ---------------------------------------------------------
    # Set False to produce a fault-free twin with exactly the same normal noise.
    faults_enabled: bool = True

    # (a) Dispense drift: DISP-2 over-doses by a growing fraction of target,
    # for example as powder builds up at the dosing head outlet. 0.05% of
    # target per working day for 15 days reaches 0.75% before recalibration.
    # That is too small to push any dose outside the 2% operator tolerance, so
    # the tolerance check cannot see it. (The smallest doses, 0.1 to 0.2 g,
    # sometimes fail that check on noise alone, fault or not.) Only a chart of
    # the trend can see the drift.
    drift_station: str = "DISP-2"
    drift_start_day: int = 15  # Monday of week 4
    drift_end_day: int = 30  # recalibrated Monday of week 7
    drift_rate_per_day: float = 0.0005

    # (b) Hot zone: the control thermocouple in FURN-1 zone 3 starts reading
    # 15 C low (a thermocouple fault). The controller keeps the reading at
    # setpoint, so the zone actually runs 15 C hot while the furnace log looks
    # normal. The only signal is in the product: D50 about 8% high, which is
    # about 1.4 sigma of D50 noise. That size is slow for a Shewhart chart to
    # catch and fast for EWMA or CUSUM, which is the contrast Milestone 2 tests.
    hot_furnace: str = "FURN-1"
    hot_zone: int = 3
    hot_start_day: int = 20  # Monday of week 5
    hot_end_day: int = 33  # thermocouple replaced Thursday of week 7
    hot_offset_c: float = 15.0

    # (c) Sample swaps: two crucibles from the same firing get each other's
    # labels at unloading. Three incidents, so detection can be scored on more
    # than one case.
    swap_days: tuple[int, ...] = (12, 24, 36)

    # (d) Upload errors: the station dispensed and logged correctly, but the
    # value that reached the lab database is wrong. Two of each kind, eight in
    # total, on random days after the baseline period.
    upload_error_types: tuple[str, ...] = UPLOAD_ERROR_TYPES * 2
    upload_error_day_range: tuple[int, int] = (10, 39)  # inclusive
