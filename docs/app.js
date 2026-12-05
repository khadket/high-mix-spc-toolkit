/* The interactive page. SIMULATED data.
 *
 * Detection lives in lab.js (LabCheck). This file holds the page: the day
 * picker, the editable records, the problem list, the reveal button and the
 * charts. The reveal button is the only code that reads LAB.truth.
 */
(function () {
  "use strict";

  const LAB = window.LAB, C = window.LabCheck;
  const REPO = "https://github.com/khadket/high-mix-spc-toolkit";
  const DAYS = LAB.days;
  const WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const METRIC_LABEL = { dispense: "Dispensed mass", recovery: "Recovered mass", d50: "Particle size D50", furnace_temp: "Furnace thermocouple" };
  const UNIT = { dispense: "g", recovery: "g", d50: "µm", furnace_temp: "°C" };
  const DECIMALS = { dispense: 4, recovery: 4, d50: 3, furnace_temp: 1 };
  const P1_DATE = LAB.meta.phase1_end_ts.slice(0, 10);

  const $ = (sel) => document.querySelector(sel);
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  const SVGNS = "http://www.w3.org/2000/svg";
  function sv(tag, attrs, parent) {
    const e = document.createElementNS(SVGNS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }

  function parseDate(s) { const p = s.slice(0, 10).split("-"); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function dayLabel(s) { const d = parseDate(s); return WEEKDAY[d.getDay()] + " " + MONTH[d.getMonth()] + " " + d.getDate(); }
  function shortDate(s) { const d = parseDate(s); return MONTH[d.getMonth()] + " " + d.getDate(); }
  const isBaseline = (i) => DAYS[i].date < P1_DATE;
  const signed = (x, n) => (x >= 0 ? "+" : "") + x.toFixed(n);
  const round = (x, n) => Math.round(x * Math.pow(10, n)) / Math.pow(10, n);
  const FIRST_MONITORED = DAYS.findIndex((d, i) => !isBaseline(i));

  const state = {
    day: FIRST_MONITORED, methods: ["shewhart", "ewma"], edits: {}, stream: "DISP-2 | dispense",
    view: "normalized", lower: "ewma", table: false, revealed: false, injectN: 0, message: "", hover: null
  };

  // ---------------------------------------------------------------------
  // Edits: a visitor's changes, kept per day on top of the simulated records
  // ---------------------------------------------------------------------

  const fkey = (f) => f.firing_id + "|" + f.zone;
  function editsFor(i) { return state.edits[i] || (state.edits[i] = { doses: {}, runs: {}, furnace: {} }); }
  function hasEdits(i) {
    const e = state.edits[i];
    return !!e && Object.keys(e.doses).length + Object.keys(e.runs).length + Object.keys(e.furnace).length > 0;
  }
  function baseRecord(i, kind, key) {
    const d = DAYS[i];
    if (kind === "doses") return d.doses.find((x) => String(x.dispense_id) === String(key));
    if (kind === "runs") return d.runs.find((x) => x.run_id === key);
    return d.furnace.find((x) => fkey(x) === key);
  }
  function setEdit(i, kind, key, field, value) {
    const e = editsFor(i);
    const rec = e[kind][key] || (e[kind][key] = {});
    const orig = baseRecord(i, kind, key)[field];
    const same = value === orig || (value !== null && orig !== null && Math.abs(value - orig) < 1e-9);
    if (same) delete rec[field]; else rec[field] = value;
    if (!Object.keys(rec).length) delete e[kind][key];
  }
  function effectiveDay(i) {
    const base = DAYS[i], e = state.edits[i];
    if (!e) return base;
    return {
      date: base.date,
      doses: base.doses.map((d) => (e.doses[d.dispense_id] ? Object.assign({}, d, e.doses[d.dispense_id]) : d)),
      runs: base.runs.map((r) => (e.runs[r.run_id] ? Object.assign({}, r, e.runs[r.run_id]) : r)),
      furnace: base.furnace.map((f) => (e.furnace[fkey(f)] ? Object.assign({}, f, e.furnace[fkey(f)]) : f))
    };
  }
  function isEdited(i, kind, key, field) {
    const e = state.edits[i];
    return !!(e && e[kind][key] && field in e[kind][key]);
  }

  // ---------------------------------------------------------------------
  // Analysis: run every check on every day, with the visitor's edits
  // ---------------------------------------------------------------------

  let A = null;
  function analyze() {
    const days = DAYS.map((_, i) => effectiveDay(i));
    const pts = C.buildPoints(LAB, days);
    const charts = { normalized: C.runCharts(LAB, pts, "normalized"), naive: C.runCharts(LAB, pts, "naive") };
    const rank = { act: 0, investigate: 1 };
    const problems = days.map((_, i) =>
      C.checkDay(LAB, days, i, state.methods, charts.normalized).sort((p, q) => rank[p.severity] - rank[q.severity]));
    // z of every record, for the tables
    const z = {};
    Object.values(charts.normalized).forEach((ch) => {
      ch.points.forEach((p, k) => {
        const key = p.metric === "dispense" ? "dose:" + p.dispense_id : p.metric === "furnace_temp" ? "furn:" + p.firing_id + "|" + p.equipment.slice(-1) : p.metric + ":" + p.run_id;
        z[key] = ch.z[k];
      });
    });
    A = { days, charts, problems, z };
  }

  // ---------------------------------------------------------------------
  // Calendar
  // ---------------------------------------------------------------------

  function mark(kind, n) {
    const m = el("span", "mark");
    m.append(el("i", "ico " + kind), document.createTextNode(String(n)));
    return m;
  }

  function renderCalendar() {
    const cal = $("#calendar");
    cal.textContent = "";
    cal.append(el("div", "hd", ""));
    ["Mon", "Tue", "Wed", "Thu", "Fri"].forEach((n) => cal.append(el("div", "hd", n)));
    for (let w = 0; w * 5 < DAYS.length; w++) {
      cal.append(el("div", "wk", "Week " + (w + 1) + (isBaseline(w * 5) ? " (baseline)" : "")));
      for (let k = 0; k < 5 && w * 5 + k < DAYS.length; k++) {
        const i = w * 5 + k;
        const pr = A.problems[i];
        const nAct = pr.filter((p) => p.severity === "act").length, nInv = pr.length - nAct;
        const b = el("button", "cell" + (isBaseline(i) ? " baseline" : "") + (i === state.day ? " selected" : ""));
        b.type = "button";
        b.append(el("span", "", shortDate(DAYS[i].date) + (hasEdits(i) ? " ✎" : "")));
        const marks = el("span", "marks");
        if (nAct) marks.append(mark("act", nAct));
        if (nInv) marks.append(mark("investigate", nInv));
        b.append(marks);
        const words = pr.length ? nAct + " to act on, " + nInv + " to investigate" : "no problems flagged";
        b.setAttribute("aria-label", dayLabel(DAYS[i].date) + ": " + words + (hasEdits(i) ? ", edited by you" : ""));
        if (i === state.day) b.setAttribute("aria-current", "date");
        b.addEventListener("click", () => selectDay(i));
        cal.append(b);
      }
    }
  }

  // ---------------------------------------------------------------------
  // Records
  // ---------------------------------------------------------------------

  function numInput(value, decimals, label, onChange, edited, allowEmpty, tag) {
    const inp = document.createElement("input");
    if (tag) { inp.dataset.kind = tag[0]; inp.dataset.key = String(tag[1]); inp.dataset.field = tag[2]; }
    inp.type = "number";
    inp.step = String(Math.pow(10, -decimals));
    inp.value = value === null || value === undefined ? "" : value.toFixed(decimals);
    inp.setAttribute("aria-label", label);
    if (edited) inp.classList.add("edited");
    inp.addEventListener("change", () => {
      const raw = inp.value.trim();
      if (raw === "" && allowEmpty) { onChange(null); return; }
      const v = parseFloat(raw);
      if (!isFinite(v) || v <= 0) { inp.value = value === null ? "" : value.toFixed(decimals); return; }
      onChange(round(v, decimals));
    });
    return inp;
  }

  function zCell(id) {
    const td = el("td", "num");
    td.id = id;
    return td;
  }

  function headRow(table, cols) {
    const tr = el("tr");
    cols.forEach((c) => { const th = el("th", c[1] || "", c[0]); th.scope = "col"; tr.append(th); });
    const thead = el("thead"); thead.append(tr); table.append(thead);
  }

  function renderRecords() {
    const i = state.day, day = effectiveDay(i);
    $("#rec-h").textContent = "Records for " + dayLabel(day.date);
    renderDayNote();

    // Doses
    const dt = $("#doses"); dt.textContent = "";
    headRow(dt, [["Run"], ["Powder"], ["Station"], ["Target (g)", "num"], ["Station log (g)", "num"], ["Lab database (g)", "num"], ["z", "num"]]);
    const db = el("tbody");
    day.doses.forEach((d) => {
      const tr = el("tr");
      tr.append(el("td", "", d.run_id), el("td", "", d.precursor), el("td", "", d.station_id), el("td", "num", d.target_mass_g.toFixed(4)));
      const a = el("td", "num");
      a.append(numInput(d.dispensed_mass_g, 4, d.run_id + " " + d.precursor + " station log, grams",
        (v) => change(() => setEdit(i, "doses", d.dispense_id, "dispensed_mass_g", v)), isEdited(i, "doses", d.dispense_id, "dispensed_mass_g"), false, ["doses", d.dispense_id, "dispensed_mass_g"]));
      const b = el("td", "num");
      b.append(numInput(d.recorded_mass_g, 4, d.run_id + " " + d.precursor + " lab database record, grams",
        (v) => change(() => setEdit(i, "doses", d.dispense_id, "recorded_mass_g", v)), isEdited(i, "doses", d.dispense_id, "recorded_mass_g"), true, ["doses", d.dispense_id, "recorded_mass_g"]));
      tr.append(a, b, zCell("z-dose-" + d.dispense_id));
      db.append(tr);
    });
    dt.append(db);

    // Samples
    const st = $("#samples"); st.textContent = "";
    headRow(st, [["Run"], ["Recipe"], ["Furnace zone"], ["Recovered (g)", "num"], ["Expected (g)", "num"], ["z", "num"], ["D50 (µm)", "num"], ["Expected (µm)", "num"], ["z", "num"]]);
    const sb = el("tbody");
    C.runSheet(LAB, day).forEach((r) => {
      const tr = el("tr");
      tr.id = "row-" + r.run_id;
      tr.append(el("td", "", r.run_id), el("td", "", r.recipe_id), el("td", "", r.furnace_id + " zone " + r.zone));
      const a = el("td", "num");
      a.append(numInput(r.recovered_mass_g, 4, r.run_id + " recovered mass, grams",
        (v) => change(() => setEdit(i, "runs", r.run_id, "recovered_mass_g", v)), isEdited(i, "runs", r.run_id, "recovered_mass_g"), false, ["runs", r.run_id, "recovered_mass_g"]));
      const ex = el("td", "num"); ex.id = "exp-" + r.run_id;
      const b = el("td", "num");
      b.append(numInput(r.d50_um, 3, r.run_id + " D50, micrometres",
        (v) => change(() => setEdit(i, "runs", r.run_id, "d50_um", v)), isEdited(i, "runs", r.run_id, "d50_um"), false, ["runs", r.run_id, "d50_um"]));
      tr.append(a, ex, zCell("z-recovery-" + r.run_id), b, el("td", "num", r.expected_d50_um.toFixed(2)), zCell("z-d50-" + r.run_id));
      sb.append(tr);
    });
    st.append(sb);

    // Furnace
    const ft = $("#furnace"); ft.textContent = "";
    headRow(ft, [["Firing"], ["Zone", "num"], ["Program"], ["Setpoint (°C)", "num"], ["Thermocouple mean (°C)", "num"], ["z", "num"]]);
    const fb = el("tbody");
    day.furnace.forEach((f) => {
      const tr = el("tr");
      tr.append(el("td", "", f.firing_id), el("td", "num", String(f.zone)), el("td", "", f.program_id), el("td", "num", f.setpoint_c.toFixed(0)));
      const a = el("td", "num");
      a.append(numInput(f.tc_mean_c, 1, f.furnace_id + " zone " + f.zone + " thermocouple mean, degrees C",
        (v) => change(() => setEdit(i, "furnace", fkey(f), "tc_mean_c", v)), isEdited(i, "furnace", fkey(f), "tc_mean_c"), false, ["furnace", fkey(f), "tc_mean_c"]));
      tr.append(a, zCell("z-furn-" + fkey(f)));
      fb.append(tr);
    });
    ft.append(fb);
    updateComputed();
  }

  function renderDayNote() {
    const i = state.day;
    const note = isBaseline(i)
      ? "Baseline day. The control limits were set from days 1 to 10, which have no injected faults."
      : "Monitored day " + (i - FIRST_MONITORED + 1) + " of " + (DAYS.length - FIRST_MONITORED) + ".";
    $("#day-note").textContent = note + (state.message ? " " + state.message : "") + (hasEdits(i) ? " Edited values are shaded." : "");
  }

  function setZ(id, z) {
    const td = document.getElementById(id);
    if (!td) return;
    td.textContent = z === undefined ? "" : signed(z, 1);
    td.classList.toggle("zhot", z !== undefined && Math.abs(z) > 3);
  }

  // Refresh the computed cells without rebuilding the inputs (keeps focus).
  function updateComputed() {
    const day = A.days[state.day];
    day.doses.forEach((d) => setZ("z-dose-" + d.dispense_id, A.z["dose:" + d.dispense_id]));
    C.runSheet(LAB, day).forEach((r) => {
      const ex = document.getElementById("exp-" + r.run_id);
      if (ex) ex.textContent = r.expected_recovered_g.toFixed(4);
      setZ("z-recovery-" + r.run_id, A.z["recovery:" + r.run_id]);
      setZ("z-d50-" + r.run_id, A.z["d50:" + r.run_id]);
    });
    day.furnace.forEach((f) => setZ("z-furn-" + fkey(f), A.z["furn:" + f.firing_id + "|" + f.zone]));
    document.querySelectorAll(".records input[data-kind]").forEach((inp) =>
      inp.classList.toggle("edited", isEdited(state.day, inp.dataset.kind, inp.dataset.key, inp.dataset.field)));
  }

  // ---------------------------------------------------------------------
  // Problems and the reveal
  // ---------------------------------------------------------------------

  function runZone(runId) {
    const r = A.days[state.day].runs.find((x) => x.run_id === runId);
    return r ? r.furnace_id + " zone " + r.zone : null;
  }

  function relatedStream(p) {
    if (p.stream) return p.stream;
    const zone = p.run_ids && p.run_ids[0] ? runZone(p.run_ids[0]) : null;
    if (!zone) return null;
    return zone + (p.kind === "swap" ? " | d50" : " | recovery");
  }

  function renderProblems() {
    const list = A.problems[state.day];
    const box = $("#problems"); box.textContent = "";
    const sum = $("#summary"); sum.textContent = "";
    const nAct = list.filter((p) => p.severity === "act").length;
    if (!list.length) {
      sum.append(el("i", "ico ok"), el("span", "", "No problems flagged on this day with the chart rules selected."));
    } else {
      sum.append(el("span", "", list.length + (list.length === 1 ? " possible problem: " : " possible problems: ")
        + nAct + " to act on now, " + (list.length - nAct) + " to investigate."));
    }
    list.forEach((p) => {
      const card = el("article", "problem " + p.severity);
      const chip = el("div", "chip");
      chip.append(el("i", "ico " + p.severity), document.createTextNode(p.severity === "act" ? "Act now" : "Investigate"));
      card.append(chip, el("h3", "", p.title));
      const ev = el("ul");
      p.evidence.forEach((t) => ev.append(el("li", "", t)));
      card.append(ev);
      const causes = el("p");
      causes.append(el("span", "k", "Possible causes: "), document.createTextNode(p.causes.join("; ") + "."));
      const act = el("p");
      act.append(el("span", "k", "What I would do: "), document.createTextNode(p.action));
      card.append(causes, act);
      const stream = relatedStream(p);
      if (stream && A.charts.normalized[stream]) {
        const b = el("button", "", "Show chart: " + stream.replace(" | ", ", ").replace("furnace_temp", "furnace log").replace("d50", "D50"));
        b.type = "button";
        b.addEventListener("click", () => {
          state.stream = stream;
          if (p.method === "ewma" || p.method === "cusum") state.lower = p.method;
          syncChartControls();
          renderChart();
          $(".chartcard").scrollIntoView({ behavior: "smooth", block: "start" });
        });
        card.append(b);
      }
      box.append(card);
    });
    renderTruth();
  }

  // Faults the simulator injected that touch this day. Reads LAB.truth.
  function faultsOnDay(i) {
    const day = DAYS[i], runIds = new Set(day.runs.map((r) => r.run_id)), out = [];
    LAB.truth.forEach((f) => {
      if (f.fault_type === "dispense_drift") {
        const start = DAYS.findIndex((d) => d.date === f.start_ts.slice(0, 10));
        if (day.date >= f.start_ts.slice(0, 10) && day.date < f.end_ts.slice(0, 10)) {
          const pct = f.magnitude * (i - start + 1) * 100;
          out.push({ f, text: f.equipment_id + " is over-dosing by " + pct.toFixed(2) + "% of target today (the drift grows 0.05% a working day). That is too little to push any dose outside its 2% tolerance.",
            caught: (p) => p.stream === f.equipment_id + " | dispense" });
        }
      } else if (f.fault_type === "furnace_zone_hot") {
        const z = f.equipment_id.split(" zone ");
        const row = day.furnace.find((x) => x.furnace_id === z[0] && String(x.zone) === z[1]);
        if (row && row.start_ts >= f.start_ts && row.start_ts < f.end_ts) {
          out.push({ f, text: f.equipment_id + " ran " + f.magnitude + " °C hotter than its log shows tonight, because its thermocouple reads low. Its samples come out coarser.",
            caught: (p) => p.stream === f.equipment_id + " | d50" || p.stream === f.equipment_id + " | recovery" });
        }
      } else if (f.run_ids.some((r) => runIds.has(r))) {
        out.push({ f, text: f.description,
          caught: f.fault_type === "sample_swap"
            ? (p) => p.run_ids && f.run_ids.some((r) => p.run_ids.indexOf(r) >= 0)
            : (p) => p.kind === "reconcile" && f.run_ids.indexOf(p.run_ids[0]) >= 0 });
      }
    });
    return out;
  }

  const FAULT_NAME = { dispense_drift: "Dispense drift", furnace_zone_hot: "Hot furnace zone", sample_swap: "Sample swap", upload_error: "Upload error" };

  function renderTruth() {
    const box = $("#truth"), btn = $("#reveal");
    btn.textContent = state.revealed ? "Hide what was injected" : "Reveal what was injected on this day";
    btn.setAttribute("aria-expanded", String(state.revealed));
    box.hidden = !state.revealed;
    if (!state.revealed) return;
    box.textContent = "";
    const faults = faultsOnDay(state.day), list = A.problems[state.day];
    if (!faults.length) {
      box.append(el("p", "", "Nothing was injected on this day."
        + (list.length ? " Every problem flagged above is a false alarm" + (hasEdits(state.day) ? " or comes from your edits." : ".") : "")));
    }
    faults.forEach((x) => {
      const hits = list.filter(x.caught);
      const d = el("div", "fault");
      const h = el("p");
      h.append(el("span", "k", x.f.fault_id + ", " + FAULT_NAME[x.f.fault_type] + ". "), document.createTextNode(x.text));
      const c = el("p", "small");
      c.append(el("i", "ico " + (hits.length ? "ok" : "act")), document.createTextNode(" " + (hits.length
        ? "Flagged today: " + hits.map((p) => p.title).join("; ") + "."
        : "Not flagged today with the chart rules selected.")));
      d.append(h, c);
      box.append(d);
    });
    if (hasEdits(state.day)) box.append(el("p", "small secondary", "Your edits are not part of the injected faults."));
  }

  // ---------------------------------------------------------------------
  // Breaking things on purpose
  // ---------------------------------------------------------------------

  function inject(kind) {
    const i = state.day, day = effectiveDay(i);
    const tol = LAB.constants.reconcile_tolerance_g;
    const pick = (arr) => arr[state.injectN++ % arr.length];
    let msg = "";
    if (kind === "decimal" || kind === "target") {
      const cands = day.doses.filter((d) => d.recorded_mass_g !== null && Math.abs(d.recorded_mass_g - d.dispensed_mass_g) <= tol
        && (kind === "decimal" || Math.abs(d.target_mass_g - d.dispensed_mass_g) > 2 * tol));
      if (!cands.length) { msg = "No untouched dose left to break."; }
      else {
        const d = pick(cands);
        const v = kind === "decimal" ? round(d.dispensed_mass_g * 10, 4) : d.target_mass_g;
        setEdit(i, "doses", d.dispense_id, "recorded_mass_g", v);
        msg = "Changed: the database record for " + d.run_id + " " + d.precursor + " now reads " + v.toFixed(4) + " g; the station dispensed " + d.dispensed_mass_g.toFixed(4) + " g.";
      }
    } else if (kind === "swap") {
      // Leave out runs already edited or already in a flagged problem, so the
      // swap is the only thing wrong with the pair.
      const busy = new Set();
      A.problems[i].forEach((p) => (p.run_ids || []).forEach((r) => busy.add(r)));
      const sheet = C.runSheet(LAB, day).filter((r) => !(state.edits[i] && state.edits[i].runs[r.run_id]) && !busy.has(r.run_id));
      const pairs = [];
      for (let a = 0; a < sheet.length; a++) for (let b = a + 1; b < sheet.length; b++) {
        const x = sheet[a], y = sheet[b];
        if (x.firing_id !== y.firing_id || x.recipe_id === y.recipe_id) continue;
        pairs.push({ x, y, d: Math.abs(Math.log(x.expected_recovered_g / y.expected_recovered_g)) + Math.abs(Math.log(x.expected_d50_um / y.expected_d50_um)) });
      }
      if (!pairs.length) { msg = "No untouched pair of samples left to swap."; }
      else {
        pairs.sort((p, q) => q.d - p.d);
        const { x, y } = pairs[0];
        setEdit(i, "runs", x.run_id, "recovered_mass_g", y.recovered_mass_g); setEdit(i, "runs", x.run_id, "d50_um", y.d50_um);
        setEdit(i, "runs", y.run_id, "recovered_mass_g", x.recovered_mass_g); setEdit(i, "runs", y.run_id, "d50_um", x.d50_um);
        msg = "Changed: " + x.run_id + " and " + y.run_id + " swapped labels, so each now carries the other's recovered mass and D50.";
      }
    } else if (kind === "overdose") {
      // The extra powder is real, so the fired sample is heavier too: add the
      // extra mass that survives firing, times the recipe's expected recovery.
      const extra = {};
      day.doses.filter((d) => d.station_id === "DISP-2").forEach((d) => {
        setEdit(i, "doses", d.dispense_id, "dispensed_mass_g", round(d.dispensed_mass_g * 1.01, 4));
        if (d.recorded_mass_g !== null) setEdit(i, "doses", d.dispense_id, "recorded_mass_g", round(d.recorded_mass_g * 1.01, 4));
        extra[d.run_id] = (extra[d.run_id] || 0) + 0.01 * d.dispensed_mass_g * (1 - LAB.precursors[d.precursor].volatile_loss_frac);
      });
      day.runs.forEach((r) => {
        if (!extra[r.run_id]) return;
        const frac = LAB.recipes[r.recipe_id].expected_recovery_frac;
        setEdit(i, "runs", r.run_id, "recovered_mass_g", round(r.recovered_mass_g + extra[r.run_id] * frac, 4));
      });
      msg = "Changed: every DISP-2 dose today is 1% heavier, in both records, and the samples that used them came out heavier to match. A 1% shift is inside the 2% tolerance, so the tolerance check alone would not catch it.";
    } else if (kind === "hot") {
      const factor = Math.exp(15 * LAB.simulator.d50_temp_sensitivity);
      day.runs.filter((r) => r.furnace_id === "FURN-1" && r.zone === 3).forEach((r) => setEdit(i, "runs", r.run_id, "d50_um", round(r.d50_um * factor, 3)));
      msg = "Changed: the two FURN-1 zone 3 samples are " + ((factor - 1) * 100).toFixed(0) + "% coarser, as if the zone ran 15 °C hot. One day of this is often too little to flag; a real hot zone lasts for days.";
    }
    state.message = msg;
    renderAll();
  }

  function change(fn) {
    fn();
    state.message = "";
    analyze();
    renderCalendar();
    renderDayNote();
    updateComputed();
    renderProblems();
    renderChart();
  }

  // ---------------------------------------------------------------------
  // Chart
  // ---------------------------------------------------------------------

  function niceTicks(lo, hi, count) {
    const span = hi - lo, step0 = span / count, mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) || 10 * mag;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(round(v, 10));
    return out;
  }

  function fmtTick(v, span) {
    const d = span < 0.05 ? 3 : span < 0.5 ? 2 : span < 5 ? 1 : 0;
    return v.toFixed(d);
  }

  function streamTitle(s) {
    const [eq, m] = s.split(" | ");
    return METRIC_LABEL[m] + ", " + eq;
  }

  function buildStreamSelect() {
    const sel = $("#stream");
    const groups = {};
    Object.keys(A.charts.normalized).forEach((s) => {
      const m = A.charts.normalized[s].metric;
      (groups[m] || (groups[m] = [])).push(s);
    });
    ["dispense", "recovery", "d50", "furnace_temp"].forEach((m) => {
      const og = document.createElement("optgroup");
      og.label = METRIC_LABEL[m];
      (groups[m] || []).forEach((s) => { const o = el("option", "", s.split(" | ")[0]); o.value = s; og.append(o); });
      sel.append(og);
    });
  }

  function syncChartControls() {
    $("#stream").value = state.stream;
    document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === state.view)));
    document.querySelectorAll("[data-lower]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lower === state.lower)));
    $("#table-toggle").setAttribute("aria-pressed", String(state.table));
    $("#table-toggle").textContent = state.table ? "Hide table" : "Show as table";
  }

  function renderChart() {
    const ch = A.charts[state.view][state.stream];
    const box = $("#chart");
    box.textContent = "";
    let n = 0;
    while (n < ch.points.length && ch.points[n].day <= state.day) n++;
    if (!n) { box.append(el("p", "secondary", "No points yet on this chart.")); return; }

    const naive = state.view === "naive", metric = ch.metric, unit = UNIT[metric];
    const pts = ch.points.slice(0, n);
    const vals = naive ? pts.map((p) => p.raw) : ch.z.slice(0, n);
    const center = naive ? ch.center : 0, s = naive ? ch.sigma : 1;
    const ucl = center + 3 * s, lcl = center - 3 * s;
    const showLcl = !(naive && lcl <= 0);

    $("#chart-caption").textContent = naive
      ? "Raw values with Shewhart limits from the baseline. The limits are wide because they measure the spread between recipes, not the noise of the equipment" + (showLcl ? "." : "; the lower limit is below zero, so it is not drawn.")
      : "Each point is its deviation from what its recipe predicts, divided by the baseline noise (z). Limits at plus and minus 3. Points after the selected day are not shown: a lab only knows the past.";

    const W = Math.max(340, box.clientWidth), M = { l: 56, r: 16, t: 12 }, H1 = 230, H2 = 130, GAP = 34, AX = 22;
    const H = M.t + H1 + GAP + H2 + AX;
    const svg = sv("svg", { width: W, height: H, viewBox: "0 0 " + W + " " + H, role: "img", tabindex: "0",
      "aria-label": streamTitle(state.stream) + ", " + (naive ? "raw values" : "recipe-normalized z") + ", up to " + dayLabel(DAYS[state.day].date) + ". Use the arrow keys to read points." });
    box.append(svg);
    const pw = W - M.l - M.r;
    const x = (i) => M.l + (i + 0.5) * pw / n;
    const top1 = M.t, top2 = M.t + H1 + GAP;

    // upper y scale, clipped so one wild value cannot flatten the chart
    let lo = Math.min(showLcl ? lcl : center, ...vals), hi = Math.max(ucl, ...vals);
    lo = Math.max(lo, center - 8 * s); hi = Math.min(hi, center + 8 * s);
    if (naive && !showLcl) lo = 0;
    const pad = (hi - lo) * 0.06; lo -= naive && !showLcl ? 0 : pad; hi += pad;
    const y1 = (v) => top1 + H1 - (Math.min(Math.max(v, lo), hi) - lo) / (hi - lo) * H1;

    // lower panel scale
    const isE = state.lower === "ewma";
    let lo2, hi2;
    if (isE) {
      const m = Math.max(...ch.ewma.limit.slice(0, n), ...ch.ewma.stat.slice(0, n).map(Math.abs));
      lo2 = -Math.min(m, 3) * 1.08; hi2 = Math.min(m, 3) * 1.08;
    } else {
      const h = LAB.constants.cusum_h;
      lo2 = 0; hi2 = Math.min(Math.max(h, ...ch.cusum.upper.slice(0, n), ...ch.cusum.lower.slice(0, n)), 3 * h) * 1.08;
    }
    const y2 = (v) => top2 + H2 - (Math.min(Math.max(v, lo2), hi2) - lo2) / (hi2 - lo2) * H2;

    // bands: baseline and the selected day
    const band = (cls, test, y0, h) => {
      let a = -1, b = -1;
      pts.forEach((p, i) => { if (test(p)) { if (a < 0) a = i; b = i; } });
      if (a >= 0) sv("rect", { class: cls, x: x(a) - pw / n / 2, y: y0, width: (b - a + 1) * pw / n, height: h }, svg);
    };
    [[top1, H1], [top2, H2]].forEach(([y0, h]) => {
      band("base-band", (p) => p.phase1, y0, h);
      band("day-band", (p) => p.day === state.day, y0, h);
    });

    // gridlines and y ticks
    const span1 = hi - lo;
    niceTicks(lo, hi, 5).forEach((v) => {
      sv("line", { class: "gridline", x1: M.l, x2: W - M.r, y1: y1(v), y2: y1(v) }, svg);
      sv("text", { class: "tick", x: M.l - 6, y: y1(v) + 4, "text-anchor": "end" }, svg).textContent = fmtTick(v, span1);
    });
    niceTicks(lo2, hi2, 3).forEach((v) => {
      sv("line", { class: "gridline", x1: M.l, x2: W - M.r, y1: y2(v), y2: y2(v) }, svg);
      sv("text", { class: "tick", x: M.l - 6, y: y2(v) + 4, "text-anchor": "end" }, svg).textContent = fmtTick(v, hi2 - lo2);
    });
    sv("line", { class: "axisline", x1: M.l, x2: W - M.r, y1: top1 + H1, y2: top1 + H1 }, svg);
    sv("line", { class: "axisline", x1: M.l, x2: W - M.r, y1: top2 + H2, y2: top2 + H2 }, svg);

    // x ticks: the first point of each week
    let lastWeek = -1;
    pts.forEach((p, i) => {
      const wk = Math.floor(p.day / 5);
      if (wk !== lastWeek) {
        lastWeek = wk;
        sv("line", { class: "axisline", x1: x(i), x2: x(i), y1: top2 + H2, y2: top2 + H2 + 4 }, svg);
        sv("text", { class: "tick", x: x(i), y: top2 + H2 + 16, "text-anchor": "middle" }, svg).textContent = shortDate(DAYS[p.day].date);
      }
    });

    // axis titles
    sv("text", { class: "axis-title", x: M.l, y: top1 - 2 }, svg).textContent = naive ? METRIC_LABEL[metric] + " (" + unit + ")" : "z";
    sv("text", { class: "axis-title", x: M.l, y: top2 - 8 }, svg).textContent = isE ? "EWMA of z, with its limits (it restarts at zero after a signal, so the limits narrow again)" : "CUSUM of z: upward and downward sums, with h (both restart at zero after a signal)";

    // center and limits
    sv("line", { class: "center", x1: M.l, x2: W - M.r, y1: y1(center), y2: y1(center) }, svg);
    sv("line", { class: "limit", x1: M.l, x2: W - M.r, y1: y1(ucl), y2: y1(ucl) }, svg);
    if (showLcl) sv("line", { class: "limit", x1: M.l, x2: W - M.r, y1: y1(lcl), y2: y1(lcl) }, svg);
    sv("text", { class: "tick", x: W - M.r, y: y1(ucl) - 4, "text-anchor": "end" }, svg).textContent = "upper limit";
    if (showLcl) sv("text", { class: "tick", x: W - M.r, y: y1(lcl) + 13, "text-anchor": "end" }, svg).textContent = "lower limit";

    // points
    pts.forEach((p, i) => {
      const v = vals[i], cx = x(i);
      if (v > hi || v < lo) {
        const yy = v > hi ? top1 + 1 : top1 + H1 - 1, dir = v > hi ? 1 : -1;
        sv("path", { class: "offscale", d: "M" + (cx - 4) + "," + (yy + 6 * dir) + "L" + cx + "," + yy + "L" + (cx + 4) + "," + (yy + 6 * dir) + "Z" }, svg);
      } else {
        const today = p.day === state.day;
        sv("circle", { class: "pt" + (today ? " today" : ""), cx: cx, cy: y1(v), r: today ? 4 : n > 300 ? 1.8 : 2.6 }, svg);
      }
    });

    // signals from the checked rules
    const cross = (cx, cy, r) => sv("path", { class: "sig", d: "M" + (cx - r) + "," + (cy - r) + "L" + (cx + r) + "," + (cy + r) + "M" + (cx + r) + "," + (cy - r) + "L" + (cx - r) + "," + (cy + r) }, svg);
    pts.forEach((p, i) => {
      if (state.methods.some((m) => ch.signal[m][i])) cross(x(i), y1(vals[i]), 5);
    });

    // lower panel
    const path = (arr) => arr.map((v, i) => (i ? "L" : "M") + x(i).toFixed(1) + "," + y2(v).toFixed(1)).join("");
    if (isE) {
      sv("line", { class: "center", x1: M.l, x2: W - M.r, y1: y2(0), y2: y2(0) }, svg);
      sv("path", { class: "limit", d: path(ch.ewma.limit.slice(0, n)) }, svg);
      sv("path", { class: "limit", d: path(ch.ewma.limit.slice(0, n).map((v) => -v)) }, svg);
      sv("path", { class: "stat", d: path(ch.ewma.stat.slice(0, n)) }, svg);
      pts.forEach((p, i) => { if (ch.signal.ewma[i]) cross(x(i), y2(ch.ewma.stat[i]), 4); });
    } else {
      sv("line", { class: "limit", x1: M.l, x2: W - M.r, y1: y2(LAB.constants.cusum_h), y2: y2(LAB.constants.cusum_h) }, svg);
      sv("text", { class: "tick", x: W - M.r, y: y2(LAB.constants.cusum_h) - 4, "text-anchor": "end" }, svg).textContent = "h = " + LAB.constants.cusum_h;
      sv("path", { class: "stat", d: path(ch.cusum.upper.slice(0, n)) }, svg);
      sv("path", { class: "stat2", d: path(ch.cusum.lower.slice(0, n)) }, svg);
      pts.forEach((p, i) => { if (ch.signal.cusum[i]) cross(x(i), y2(Math.max(ch.cusum.upper[i], ch.cusum.lower[i])), 4); });
    }

    // hover layer: a crosshair that snaps to the nearest point, plus keyboard reading
    const hoverG = sv("g", {}, svg);
    const tip = el("div", "tooltip"); tip.hidden = true; box.append(tip);
    const show = (i) => {
      state.hover = i;
      hoverG.textContent = "";
      sv("line", { class: "cross", x1: x(i), x2: x(i), y1: top1, y2: top2 + H2 }, hoverG);
      sv("circle", { class: "hover-dot", cx: x(i), cy: y1(vals[i]), r: 5 }, hoverG);
      const p = pts[i];
      tip.textContent = "";
      tip.append(el("div", "v", naive ? p.raw.toFixed(DECIMALS[metric]) + " " + unit : "z = " + signed(ch.z[i], 2)));
      const who = p.run_id ? p.run_id + (runRecipe(p.run_id) ? " (" + runRecipe(p.run_id) + ")" : "") : p.firing_id;
      tip.append(el("div", "s", dayLabel(p.ts) + " " + p.ts.slice(11, 16) + ", " + who));
      if (!naive) tip.append(el("div", "s", "value: " + p.raw.toFixed(DECIMALS[metric]) + " " + unit));
      tip.append(el("div", "s", isE ? "EWMA " + signed(ch.ewma.stat[i], 2) + " (limit " + ch.ewma.limit[i].toFixed(2) + ")"
        : "CUSUM up " + ch.cusum.upper[i].toFixed(2) + ", down " + ch.cusum.lower[i].toFixed(2)));
      const sig = C.METHODS.filter((m) => ch.signal[m][i]).map((m) => C.METHOD_NAME[m]);
      if (sig.length) tip.append(el("div", "", "Signal: " + sig.join(", ")));
      tip.hidden = false;
      const left = Math.min(Math.max(x(i) + 12, 0), W - 200);
      tip.style.left = (x(i) + 200 > W ? x(i) - 190 : left) + "px";
      tip.style.top = (top1 + 8) + "px";
    };
    const hide = () => { hoverG.textContent = ""; tip.hidden = true; };
    const hit = sv("rect", { x: M.l, y: top1, width: pw, height: top2 + H2 - top1, fill: "transparent" }, svg);
    hit.addEventListener("pointermove", (ev) => {
      const r = svg.getBoundingClientRect();
      const i = Math.round((ev.clientX - r.left - M.l) / (pw / n) - 0.5);
      show(Math.min(Math.max(i, 0), n - 1));
    });
    hit.addEventListener("pointerleave", hide);
    svg.addEventListener("focus", () => {
      const first = pts.findIndex((p) => p.day === state.day);
      show(state.hover !== null && state.hover < n ? state.hover : Math.max(first, 0));
    });
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", (ev) => {
      const cur = state.hover === null ? n - 1 : state.hover;
      const next = { ArrowLeft: cur - 1, ArrowRight: cur + 1, Home: 0, End: n - 1 }[ev.key];
      if (next === undefined) return;
      ev.preventDefault();
      show(Math.min(Math.max(next, 0), n - 1));
    });

    renderLegend(isE);
    renderChartTable(ch, n, naive);
  }

  function runRecipe(runId) {
    for (const d of DAYS) { const r = d.runs.find((x) => x.run_id === runId); if (r) return r.recipe_id; }
    return null;
  }

  function renderLegend(isE) {
    const lg = $("#chart-legend"); lg.textContent = "";
    const item = (keyEl, text) => { const s = el("span"); s.append(keyEl, document.createTextNode(text)); lg.append(s); };
    item(el("i", "dotkey"), "points (the selected day's are larger)");
    item(el("i", "sigkey"), "signal from a checked rule (lower panel: its own chart)");
    const b1 = el("i", "bandkey"); b1.style.background = "var(--select)"; item(b1, "selected day");
    const b2 = el("i", "bandkey"); b2.style.background = "var(--wash)"; item(b2, "baseline");
    if (isE) {
      const k = el("i", "keyline"); k.style.borderColor = "var(--series-1)"; item(k, "EWMA");
    } else {
      const k1 = el("i", "keyline"); k1.style.borderColor = "var(--series-1)"; item(k1, "upward sum");
      const k2 = el("i", "keyline"); k2.style.borderColor = "var(--series-2)"; item(k2, "downward sum");
    }
  }

  function renderChartTable(ch, n, naive) {
    const box = $("#chart-table");
    box.hidden = !state.table;
    if (!state.table) return;
    box.textContent = "";
    const t = el("table");
    headRow(t, [["Time"], ["Run or firing"], ["Value (" + UNIT[ch.metric] + ")", "num"], ["z", "num"], ["EWMA", "num"], ["CUSUM up", "num"], ["CUSUM down", "num"], ["Signals"]]);
    const tb = el("tbody");
    ch.points.forEach((p, i) => {
      if (i >= n || p.day !== state.day) return;
      const tr = el("tr");
      tr.append(el("td", "", p.ts.slice(5, 16)), el("td", "", p.run_id || p.firing_id), el("td", "num", p.raw.toFixed(DECIMALS[ch.metric])),
        el("td", "num", signed(ch.z[i], 2)), el("td", "num", signed(ch.ewma.stat[i], 2)), el("td", "num", ch.cusum.upper[i].toFixed(2)),
        el("td", "num", ch.cusum.lower[i].toFixed(2)), el("td", "", C.METHODS.filter((m) => ch.signal[m][i]).map((m) => C.METHOD_NAME[m]).join(", ")));
      tb.append(tr);
    });
    t.append(tb);
    box.append(el("p", "small secondary", "Points from " + dayLabel(DAYS[state.day].date) + " on this chart (" + (naive ? "raw values" : "recipe-normalized") + ")."), t);
  }

  // ---------------------------------------------------------------------
  // Wiring
  // ---------------------------------------------------------------------

  function renderAll() {
    analyze();
    renderCalendar();
    renderRecords();
    renderProblems();
    renderChart();
  }

  function selectDay(i) {
    state.day = Math.min(Math.max(i, 0), DAYS.length - 1);
    state.revealed = false;
    state.message = "";
    state.hover = null;
    $("#day").value = String(state.day);
    history.replaceState(null, "", "#day=" + (state.day + 1));
    renderCalendar();
    renderRecords();
    renderProblems();
    renderChart();
  }

  function init() {
    $("#link-repo").href = REPO;
    $("#link-walk").href = REPO + "/blob/main/walkthrough.md";
    $("#link-map").href = REPO + "/blob/main/failure_mode_map.md";

    const sel = $("#day");
    DAYS.forEach((d, i) => {
      const o = el("option", "", "Day " + (i + 1) + ", " + dayLabel(d.date) + (isBaseline(i) ? " (baseline)" : ""));
      o.value = String(i);
      sel.append(o);
    });
    const m = /day=(\d+)/.exec(location.hash);
    if (m) state.day = Math.min(Math.max(+m[1] - 1, 0), DAYS.length - 1);
    sel.value = String(state.day);
    sel.addEventListener("change", () => selectDay(+sel.value));
    $("#prev").addEventListener("click", () => selectDay(state.day - 1));
    $("#next").addEventListener("click", () => selectDay(state.day + 1));

    document.querySelectorAll("input[name=rule]").forEach((cb) => cb.addEventListener("change", () => {
      state.methods = Array.from(document.querySelectorAll("input[name=rule]:checked")).map((x) => x.value);
      analyze(); renderCalendar(); renderProblems(); renderChart();
    }));
    document.querySelectorAll("[data-inject]").forEach((b) => b.addEventListener("click", () => inject(b.dataset.inject)));
    $("#reset").addEventListener("click", () => { delete state.edits[state.day]; state.message = "Reset to the simulated records."; renderAll(); });
    $("#reveal").addEventListener("click", () => { state.revealed = !state.revealed; renderTruth(); });

    analyze();
    buildStreamSelect();
    $("#stream").addEventListener("change", (e) => { state.stream = e.target.value; state.hover = null; renderChart(); });
    document.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => { state.view = b.dataset.view; syncChartControls(); renderChart(); }));
    document.querySelectorAll("[data-lower]").forEach((b) => b.addEventListener("click", () => { state.lower = b.dataset.lower; syncChartControls(); renderChart(); }));
    $("#table-toggle").addEventListener("click", () => { state.table = !state.table; syncChartControls(); renderChart(); });

    const forced = /theme=(light|dark)/.exec(location.search);
    if (forced) document.documentElement.dataset.theme = forced[1];
    const themeBtn = $("#theme");
    const dark = () => document.documentElement.dataset.theme === "dark" ||
      (!document.documentElement.dataset.theme && window.matchMedia("(prefers-color-scheme: dark)").matches);
    const syncTheme = () => { themeBtn.textContent = dark() ? "Light mode" : "Dark mode"; themeBtn.setAttribute("aria-pressed", String(dark())); };
    themeBtn.addEventListener("click", () => { document.documentElement.dataset.theme = dark() ? "light" : "dark"; syncTheme(); });
    syncTheme();

    let t = null;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(renderChart, 150); });

    syncChartControls();
    renderCalendar();
    renderRecords();
    renderProblems();
    renderChart();
  }

  init();
})();
