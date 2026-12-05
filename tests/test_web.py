"""Tests for the interactive page in docs/. SIMULATED data.

The page's detection code, docs/lab.js, is a JavaScript port of the Python
pipeline. The main test runs it in a headless browser (Edge or Chrome, if one
is installed) on an exported data set, and checks that it raises exactly the
chart signals, reconciliation flags and swap flags that the Python code raises
on the same data. Without a browser that test is skipped.
"""

import html
import json
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from config import SimConfig
from database import connect, write_database
from detect import detect_all
from export_web import build_payload, write_data_js
from simulator import simulate

ROOT = Path(__file__).resolve().parents[1]
LAB_JS = ROOT / "docs" / "lab.js"
APP_FILES = [ROOT / "docs" / n for n in ("index.html", "app.js", "lab.js")]
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "msedge",
    "google-chrome",
    "chromium",
    "chrome",
]

HARNESS = """<!doctype html>
<meta charset="utf-8">
<pre id="out">pending</pre>
<script src="data.js"></script>
<script src="%LAB_JS%"></script>
<script>
try {
  var pts = LabCheck.buildPoints(LAB, LAB.days);
  var sig = LabCheck.allSignals(LabCheck.runCharts(LAB, pts, "normalized"))
    .concat(LabCheck.allSignals(LabCheck.runCharts(LAB, pts, "naive")));
  var swaps = [];
  LAB.days.forEach(function (d) {
    LabCheck.findSwaps(LAB, LabCheck.runSheet(LAB, d)).forEach(function (p) { swaps.push([p.run_a, p.run_b]); });
  });
  var problems = LAB.days.map(function (d, i) { return LabCheck.checkDay(LAB, LAB.days, i, LabCheck.METHODS).length; });
  document.getElementById("out").textContent = JSON.stringify({
    signals: sig.map(function (s) { return [s.approach, s.method, s.stream, s.ts]; }),
    reconcile: LabCheck.reconcile(LAB, LAB.days).map(function (f) { return [f.run_id, f.precursor, f.likely_cause]; }),
    swaps: swaps,
    problems: problems
  });
} catch (e) {
  document.getElementById("out").textContent = "ERROR " + e + "\\n" + e.stack;
}
</script>
"""


def find_browser():
    for b in BROWSERS:
        path = shutil.which(b) or (b if Path(b).exists() else None)
        if path:
            return path
    return None


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("web")
    db = write_database(simulate(SimConfig()), tmp / "lab.db")
    payload = build_payload(db)
    write_data_js(payload, tmp)
    con = connect(db)
    try:
        det = detect_all(con)
    finally:
        con.close()
    return {"tmp": tmp, "payload": payload, "det": det}


def test_export_is_labelled_and_complete(exported):
    p = exported["payload"]
    assert p["meta"]["simulated"] is True and "SIMULATED" in p["meta"]["note"]
    assert len(p["days"]) == SimConfig().n_days
    assert sum(len(d["runs"]) for d in p["days"]) == 480
    text = (exported["tmp"] / "data.js").read_text(encoding="utf-8")
    assert text.startswith("// SIMULATED DATA.")


def test_page_detection_code_never_reads_the_truth():
    # Any use of LAB.truth (or lab.truth, lab["truth"]) would show up here.
    assert re.search(r"\.truth|\[\s*['\"]truth", LAB_JS.read_text(encoding="utf-8")) is None


def test_page_files_have_no_dashes():
    for path in APP_FILES:
        text = path.read_text(encoding="utf-8")
        assert chr(0x2014) not in text and chr(0x2013) not in text, path.name


def test_page_matches_python_on_the_same_data(exported):
    browser = find_browser()
    if browser is None:
        pytest.skip("no Edge or Chrome to run the page's JavaScript")
    tmp = exported["tmp"]
    harness = tmp / "harness.html"
    harness.write_text(HARNESS.replace("%LAB_JS%", LAB_JS.as_uri()), encoding="utf-8")
    run = subprocess.run(
        [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
         f"--user-data-dir={tmp / 'profile'}", "--allow-file-access-from-files", "--dump-dom", harness.as_uri()],
        capture_output=True, text=True, timeout=180,
    )
    found = re.search(r'<pre id="out">(.*?)</pre>', run.stdout, re.S)
    assert found, run.stdout[-2000:] + run.stderr[-2000:]
    out = html.unescape(found.group(1))
    assert not out.startswith("ERROR"), out
    js = json.loads(out)
    det = exported["det"]

    py_signals = {
        (r.approach, r.method, r.stream, r.ts.strftime("%Y-%m-%d %H:%M:%S")) for r in det["signals"].itertuples()
    }
    js_signals = {tuple(s) for s in js["signals"]}
    assert len(js_signals) == len(js["signals"])
    assert js_signals == py_signals

    rec = det["reconciliation"]
    assert {tuple(r) for r in js["reconcile"]} == set(zip(rec["run_id"], rec["precursor"], rec["likely_cause"]))
    assert {frozenset(s) for s in js["swaps"]} == {frozenset((r.run_a, r.run_b)) for r in det["swaps"].itertuples()}
    assert len(js["problems"]) == SimConfig().n_days
