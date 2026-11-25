"""Write the simulated tables to SQLite, using the schema in sql/schema.sql."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "sql" / "schema.sql"
DEFAULT_DB_PATH = ROOT / "data" / "lab.db"

# Parent tables first, so every foreign key points at a row that already exists.
TABLE_ORDER = (
    "sim_metadata",
    "precursors",
    "recipes",
    "recipe_components",
    "furnace_log",
    "runs",
    "dispense_log",
    "uploaded_records",
    "characterization",
    "truth_faults",
    "truth_fault_targets",
    "truth_recipe_params",
)


def write_database(tables: dict[str, pd.DataFrame], path: str | Path = DEFAULT_DB_PATH) -> Path:
    """Create a fresh database at path and load every table into it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        for name in TABLE_ORDER:
            tables[name].to_sql(name, con, if_exists="append", index=False)
        con.commit()
        broken = con.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise ValueError(f"foreign key check failed: {broken[:5]}")
    finally:
        con.close()
    return path


def connect(path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open an existing database with foreign keys enforced."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Build it first: python src/build_data.py")
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    return con
