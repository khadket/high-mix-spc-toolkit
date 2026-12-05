"""Tests for the walkthrough report. Built on fresh SIMULATED databases."""

from dataclasses import replace

import pandas as pd
import pytest

from config import SimConfig
from database import write_database
from report import build_report, gather, md_table
from simulator import simulate


@pytest.fixture(scope="module")
def text(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("report")
    cfg = SimConfig()
    faulty = write_database(simulate(cfg), tmp / "lab.db")
    clean = write_database(simulate(replace(cfg, faults_enabled=False)), tmp / "lab_clean.db")
    empty_results = tmp / "results"
    empty_results.mkdir()
    return build_report(gather(faulty, clean), results_dir=empty_results)


def tables(text):
    """Every markdown table in the text, as a list of its lines."""
    found, current = [], []
    for line in text.splitlines():
        if line.startswith("|"):
            current.append(line)
        elif current:
            found.append(current)
            current = []
    if current:
        found.append(current)
    return found


def test_md_table():
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    assert md_table(df) == "| a | b |\n|---|---|\n| 1 | x |\n| 2 | y |"


def test_report_is_labelled_simulated_and_has_no_dashes(text):
    assert "**SIMULATED DATA.**" in text
    em_dash, en_dash = chr(0x2014), chr(0x2013)
    assert em_dash not in text and en_dash not in text


def test_every_table_row_has_the_same_number_of_cells(text):
    # A stray "|" inside a cell (for example "DISP-2 | dispense") breaks the table.
    found = tables(text)
    assert len(found) >= 8
    for table in found:
        widths = {line.count("|") for line in table}
        assert len(widths) == 1, table[0]


def test_report_shows_each_upload_error_and_each_swap(text):
    found = tables(text)
    uploads = next(t for t in found if "Reconciliation's likely cause" in t[0])
    assert len(uploads) == 2 + 8
    assert not any("missed" in line for line in uploads)
    swap_rows = next(t for t in found if "Injected swap?" in t[0])
    assert [line.endswith("| yes |") for line in swap_rows[2:]] == [True] * 3


def test_seed_section_says_what_to_run_when_results_are_missing(text):
    assert "python src/evaluate_seeds.py" in text
