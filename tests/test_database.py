"""Tests for writing the SIMULATED data to SQLite."""

import sqlite3

import pytest

from database import TABLE_ORDER, connect, write_database
from simulator import simulate


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tables = simulate()
    path = write_database(tables, tmp_path_factory.mktemp("db") / "lab.db")
    return tables, path


def test_every_table_is_written_in_full(built):
    tables, path = built
    con = connect(path)
    try:
        for name in TABLE_ORDER:
            (count,) = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()
            assert count == len(tables[name]), name
    finally:
        con.close()


def test_foreign_keys_hold(built):
    _, path = built
    con = connect(path)
    try:
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        con.close()


def test_data_is_labelled_simulated(built):
    _, path = built
    con = connect(path)
    try:
        (origin,) = con.execute("SELECT value FROM sim_metadata WHERE key = 'data_origin'").fetchone()
    finally:
        con.close()
    assert origin.startswith("SIMULATED")


def test_strict_tables_reject_wrong_types(built):
    _, path = built
    con = connect(path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            con.execute("UPDATE runs SET recovered_mass_g = 'heavy' WHERE run_id = 'RUN-0001'")
    finally:
        con.close()


def test_connect_requires_an_existing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        connect(tmp_path / "missing.db")
