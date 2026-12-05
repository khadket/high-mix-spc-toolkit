"""Export the simulated lab for the interactive page in docs/. SIMULATED data.

Writes docs/data.js, which defines one global, LAB, holding:
- every record the lab keeps (doses with both their copies, runs, furnace
  log, particle size), grouped by working day
- the Phase I limits, the dispense noise model and the swap check statistics,
  taken from the same Python code the evaluation uses, so the page charts
  exactly what the pipeline charts
- the ground truth, under LAB.truth. Only the page's "reveal" button reads it;
  docs/lab.js, the page's detection code, never does (a test checks this).

The page recomputes residuals and charts in the browser from the raw records,
so a visitor can edit a value and see what the checks make of it.

Run from the repo root, after evaluate.py has built the database:
    python src/export_web.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

import detectors
import monitor
import reconcile
import swaps
from database import DEFAULT_DB_PATH, connect
from detect import detect_all
from evaluate import ROOT, ensure_databases, load_truth

DOCS_DIR = ROOT / "docs"
TS = "%Y-%m-%d %H:%M:%S"


def _ts(series: pd.Series) -> list[str]:
    return pd.to_datetime(series).dt.strftime(TS).tolist()


def _round(x: float, n: int = 6) -> float:
    return float(round(x, n))


def build_payload(db_path: Path = DEFAULT_DB_PATH) -> dict:
    con = connect(db_path)
    try:
        det = detect_all(con)
        faults, targets = load_truth(con)
        q = lambda sql: pd.read_sql_query(sql, con)  # noqa: E731
        meta = q("SELECT key, value FROM sim_metadata").set_index("key")["value"]
        precursors = q("SELECT * FROM precursors")
        recipes = q("SELECT * FROM recipes")
        runs = q("SELECT r.*, c.d50_um, c.measured_ts FROM runs r JOIN characterization c USING (sample_id)")
        doses = q(
            "SELECT d.*, u.record_id, u.recorded_mass_g, u.uploaded_ts FROM dispense_log d "
            "LEFT JOIN uploaded_records u ON u.run_id = d.run_id AND u.precursor = d.precursor"
        )
        furnace = q("SELECT * FROM furnace_log")
    finally:
        con.close()

    points = det["points"]
    norm = monitor.phase1_limits(points, "residual", pooled=True)
    raw = monitor.phase1_limits(points, "raw", pooled=False)
    rec_c, rec_s, d50_c, d50_s = det["swap_stats"]

    days = []
    furnace["day"] = furnace["start_ts"].str[:10]
    for day, g in runs.sort_values(["unload_ts", "run_id"]).groupby("run_date", sort=True):
        d = doses[doses["run_id"].isin(g["run_id"])].sort_values(["dispensed_ts", "dispense_id"])
        f = furnace[furnace["day"] == day].sort_values(["furnace_id", "zone"])
        days.append(
            {
                "date": day,
                "runs": [
                    {
                        "run_id": r.run_id,
                        "recipe_id": r.recipe_id,
                        "firing_id": r.firing_id,
                        "furnace_id": r.firing_id.rsplit("-", 1)[0],
                        "zone": int(r.zone),
                        "position": int(r.position),
                        "mixer_id": r.mixer_id,
                        "unload_ts": r.unload_ts,
                        "measured_ts": r.measured_ts,
                        "recovered_mass_g": r.recovered_mass_g,
                        "d50_um": r.d50_um,
                    }
                    for r in g.itertuples()
                ],
                "doses": [
                    {
                        "dispense_id": int(x.dispense_id),
                        "record_id": None if pd.isna(x.record_id) else int(x.record_id),
                        "run_id": x.run_id,
                        "precursor": x.precursor,
                        "station_id": x.station_id,
                        "target_mass_g": x.target_mass_g,
                        "dispensed_mass_g": x.dispensed_mass_g,
                        "recorded_mass_g": None if pd.isna(x.recorded_mass_g) else x.recorded_mass_g,
                        "dispensed_ts": x.dispensed_ts,
                        "uploaded_ts": x.uploaded_ts,
                    }
                    for x in d.itertuples()
                ],
                "furnace": [
                    {
                        "firing_id": x.firing_id,
                        "furnace_id": x.furnace_id,
                        "zone": int(x.zone),
                        "program_id": x.program_id,
                        "setpoint_c": x.setpoint_c,
                        "start_ts": x.start_ts,
                        "tc_mean_c": x.tc_mean_c,
                    }
                    for x in f.itertuples()
                ],
            }
        )

    truth = []
    for f in faults.itertuples():
        t = targets[targets["fault_id"] == f.fault_id]
        truth.append(
            {
                "fault_id": f.fault_id,
                "fault_type": f.fault_type,
                "equipment_id": f.equipment_id,
                "start_ts": f.start_ts.strftime(TS),
                "end_ts": f.end_ts.strftime(TS),
                "magnitude": None if pd.isna(f.magnitude) else f.magnitude,
                "description": f.description,
                "run_ids": sorted(set(t["run_id"])) if f.fault_type in ("sample_swap", "upload_error") else [],
                "record_ids": [int(v) for v in t["record_id"].dropna()],
            }
        )

    return {
        "meta": {
            "simulated": True,
            "note": "SIMULATED DATA. Generated by src/simulator.py; exported by src/export_web.py. No real lab data.",
            "seed": int(meta["seed"]),
            "phase1_end_ts": pd.Timestamp(meta["phase1_end_ts"]).strftime(TS),
        },
        "constants": {
            "shewhart_L": detectors.SHEWHART_L,
            "ewma_lambda": detectors.EWMA_LAMBDA,
            "ewma_L": detectors.EWMA_L,
            "cusum_k": detectors.CUSUM_K,
            "cusum_h": detectors.CUSUM_H,
            "reconcile_tolerance_g": reconcile.TOLERANCE_G,
            "swap_flag_at": swaps.FLAG_AT,
            "swap_accept_at": swaps.ACCEPT_AT,
        },
        "dispense_model": {k: float(v) for k, v in det["dispense_model"].items()},
        # Used only by the page's "run a zone hot" button, to size the change it makes.
        "simulator": {"d50_temp_sensitivity": json.loads(meta["config_json"])["d50_temp_sensitivity"]},
        "limits": {
            "normalized": {r.stream: {"center": float(r.center), "sigma": float(r.sigma)} for r in norm.itertuples()},
            "naive": {r.stream: {"center": float(r.center), "sigma": float(r.sigma)} for r in raw.itertuples()},
        },
        "swap_stats": {"rec_center": rec_c, "rec_sigma": rec_s, "d50_center": d50_c, "d50_sigma": d50_s},
        "precursors": {
            p.precursor: {"volatile_loss_frac": p.volatile_loss_frac, "station": p.dispense_station}
            for p in precursors.itertuples()
        },
        "recipes": {
            r.recipe_id: {
                "program_id": r.program_id,
                "setpoint_c": r.setpoint_c,
                "n_precursors": int(r.n_precursors),
                "batch_mass_g": r.batch_mass_g,
                "expected_recovery_frac": r.expected_recovery_frac,
                "expected_d50_um": r.expected_d50_um,
            }
            for r in recipes.itertuples()
        },
        "days": days,
        "truth": truth,
    }


def write_data_js(payload: dict, out_dir: Path = DOCS_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "data.js"
    body = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    path.write_text(
        "// SIMULATED DATA. Generated by src/export_web.py; do not edit by hand.\n"
        f"window.LAB = {body};\n",
        encoding="utf-8",
    )
    return path


def main() -> None:
    ensure_databases(rebuild=False)
    path = write_data_js(build_payload())
    print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
