-- Schema for the SIMULATED high-mix powder synthesis lab.
--
-- STRICT tables make SQLite enforce column types (by default it accepts any
-- value in any column). Foreign keys are enforced when the connection runs
-- PRAGMA foreign_keys = ON, which src/database.py does.

PRAGMA foreign_keys = ON;

-- Where the data came from, the seed, and the full simulation settings.
CREATE TABLE sim_metadata (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

-- ---------------------------------------------------------------------------
-- Reference data
-- ---------------------------------------------------------------------------

CREATE TABLE precursors (
    precursor          TEXT PRIMARY KEY,
    molar_mass_g_mol   REAL NOT NULL CHECK (molar_mass_g_mol > 0),
    volatile_loss_frac REAL NOT NULL CHECK (volatile_loss_frac >= 0 AND volatile_loss_frac < 1),
    dispense_station   TEXT NOT NULL
) STRICT;

-- One row per recipe, with the outcomes the lab expects from it.
CREATE TABLE recipes (
    recipe_id              TEXT PRIMARY KEY,
    program_id             TEXT NOT NULL,
    setpoint_c             REAL NOT NULL,
    dwell_min              INTEGER NOT NULL,
    n_precursors           INTEGER NOT NULL,
    batch_mass_g           REAL NOT NULL CHECK (batch_mass_g > 0),
    theoretical_yield      REAL NOT NULL CHECK (theoretical_yield > 0 AND theoretical_yield <= 1),
    expected_recovery_frac REAL NOT NULL CHECK (expected_recovery_frac > 0 AND expected_recovery_frac <= 1),
    expected_d50_um        REAL NOT NULL CHECK (expected_d50_um > 0)
) STRICT;

-- The powders in each recipe and how much of each to dispense.
CREATE TABLE recipe_components (
    recipe_id      TEXT NOT NULL REFERENCES recipes (recipe_id),
    precursor      TEXT NOT NULL REFERENCES precursors (precursor),
    addition_order INTEGER NOT NULL,
    target_mass_g  REAL NOT NULL CHECK (target_mass_g > 0),
    PRIMARY KEY (recipe_id, precursor)
) STRICT;

-- ---------------------------------------------------------------------------
-- Process records
-- ---------------------------------------------------------------------------

-- One row per firing per zone, written by the furnace controller.
-- tc_mean_c is the control thermocouple's average reading during the dwell.
CREATE TABLE furnace_log (
    firing_id  TEXT NOT NULL,
    furnace_id TEXT NOT NULL,
    zone       INTEGER NOT NULL,
    program_id TEXT NOT NULL,
    setpoint_c REAL NOT NULL,
    start_ts   TEXT NOT NULL,
    dwell_min  REAL NOT NULL,
    tc_mean_c  REAL NOT NULL,
    tc_max_c   REAL NOT NULL,
    PRIMARY KEY (firing_id, zone)
) STRICT;

-- One row per run: one recipe made once, as one labelled sample.
-- recovered_mass_g is weighed after unloading, under the sample's label.
CREATE TABLE runs (
    run_id           TEXT PRIMARY KEY,
    sample_id        TEXT NOT NULL UNIQUE,
    recipe_id        TEXT NOT NULL REFERENCES recipes (recipe_id),
    run_date         TEXT NOT NULL,
    mixer_id         TEXT NOT NULL,
    mix_min          REAL NOT NULL,
    press_id         TEXT NOT NULL,
    press_mpa        REAL NOT NULL,
    firing_id        TEXT NOT NULL,
    zone             INTEGER NOT NULL,
    position         INTEGER NOT NULL,
    unload_ts        TEXT NOT NULL,
    recovered_mass_g REAL NOT NULL,
    FOREIGN KEY (firing_id, zone) REFERENCES furnace_log (firing_id, zone)
) STRICT;

-- Written by the dispensing station itself: what it actually dispensed.
CREATE TABLE dispense_log (
    dispense_id      INTEGER PRIMARY KEY,
    run_id           TEXT NOT NULL REFERENCES runs (run_id),
    station_id       TEXT NOT NULL,
    precursor        TEXT NOT NULL REFERENCES precursors (precursor),
    target_mass_g    REAL NOT NULL,
    dispensed_mass_g REAL NOT NULL,
    dispensed_ts     TEXT NOT NULL
) STRICT;

-- What reached the lab database. Normally identical to dispense_log, but it
-- has its own key, so matching the two means joining on (run_id, precursor).
CREATE TABLE uploaded_records (
    record_id       INTEGER PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES runs (run_id),
    precursor       TEXT NOT NULL REFERENCES precursors (precursor),
    target_mass_g   REAL NOT NULL,
    recorded_mass_g REAL NOT NULL,
    uploaded_ts     TEXT NOT NULL,
    UNIQUE (run_id, precursor)
) STRICT;

-- Particle size results, keyed by the label on the sample vial.
CREATE TABLE characterization (
    char_id       INTEGER PRIMARY KEY,
    sample_id     TEXT NOT NULL REFERENCES runs (sample_id),
    instrument_id TEXT NOT NULL,
    measured_ts   TEXT NOT NULL,
    d50_um        REAL NOT NULL CHECK (d50_um > 0)
) STRICT;

-- ---------------------------------------------------------------------------
-- Ground truth. Detectors must never read these tables. Only the evaluation
-- step does, to score what the detectors found.
-- ---------------------------------------------------------------------------

CREATE TABLE truth_faults (
    fault_id       TEXT PRIMARY KEY,
    fault_type     TEXT NOT NULL CHECK (fault_type IN ('dispense_drift', 'furnace_zone_hot', 'sample_swap', 'upload_error')),
    equipment_id   TEXT NOT NULL,
    start_ts       TEXT NOT NULL,
    end_ts         TEXT NOT NULL,
    magnitude      REAL,
    magnitude_unit TEXT,
    description    TEXT NOT NULL
) STRICT;

-- Which runs, doses and uploaded records each fault touched.
CREATE TABLE truth_fault_targets (
    fault_id    TEXT NOT NULL REFERENCES truth_faults (fault_id),
    run_id      TEXT NOT NULL REFERENCES runs (run_id),
    dispense_id INTEGER REFERENCES dispense_log (dispense_id),
    record_id   INTEGER REFERENCES uploaded_records (record_id)
) STRICT;

-- The true process values the lab does not know. The expected values in
-- recipes are estimates of these.
CREATE TABLE truth_recipe_params (
    recipe_id          TEXT PRIMARY KEY REFERENCES recipes (recipe_id),
    popularity_weight  REAL NOT NULL,
    handling_loss_true REAL NOT NULL,
    true_recovery_frac REAL NOT NULL,
    true_d50_um        REAL NOT NULL
) STRICT;

-- Indexes for the lookups the detectors will make most often.
CREATE INDEX idx_runs_recipe ON runs (recipe_id);
CREATE INDEX idx_dispense_station_ts ON dispense_log (station_id, dispensed_ts);
CREATE INDEX idx_dispense_run ON dispense_log (run_id, precursor);
CREATE INDEX idx_targets_fault ON truth_fault_targets (fault_id);
