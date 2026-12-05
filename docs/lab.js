/* Detection logic for the interactive page. SIMULATED data.
 *
 * A browser port of the Python pipeline: residuals (src/monitor.py), the chart
 * rules (src/detectors.py), the reconciliation (src/reconcile.py) and the swap
 * check (src/swaps.py). tests/test_web.py runs it in a headless browser and
 * checks that it raises exactly the signals the Python code raises.
 *
 * It works on the lab's records, limits and settings only. It never reads the
 * ground truth; the page's "reveal" button does that separately.
 */
(function (global) {
  "use strict";

  // ---------------------------------------------------------------------
  // Chart rules, all in z units (src/detectors.py)
  // ---------------------------------------------------------------------

  function shewhart(z, L) {
    return z.map(function (v) { return Math.abs(v) > L; });
  }

  // At least k of the last n values beyond level on one side, newest included.
  function kOfLastN(w, k, n, level) {
    if (w.length < k) return false;
    var last = w.slice(-n);
    var x = w[w.length - 1];
    if (x > level) return last.filter(function (v) { return v > level; }).length >= k;
    if (x < -level) return last.filter(function (v) { return v < -level; }).length >= k;
    return false;
  }

  // Rules 1 to 4; only points since the last signal count toward a pattern.
  function westernElectric(z) {
    var n = z.length, signal = new Array(n).fill(false), rule = new Array(n).fill(0);
    var start = 0;
    for (var i = 0; i < n; i++) {
      var w = z.slice(Math.max(start, i - 7), i + 1);  // no rule looks back more than 8 points
      var fired = 0;
      if (Math.abs(z[i]) > 3) fired = 1;
      else if (kOfLastN(w, 2, 3, 2.0)) fired = 2;
      else if (kOfLastN(w, 4, 5, 1.0)) fired = 3;
      else if (w.length >= 8 && (w.every(function (v) { return v > 0; }) || w.every(function (v) { return v < 0; }))) fired = 4;
      if (fired) { signal[i] = true; rule[i] = fired; start = i + 1; }
    }
    return { signal: signal, rule: rule };
  }

  // EWMA with limits that widen over the first points; restarts after a signal.
  function ewma(z, lam, L) {
    var n = z.length, stat = new Array(n), limit = new Array(n), signal = new Array(n).fill(false);
    var prev = 0, t = 0;
    for (var i = 0; i < n; i++) {
      t += 1;
      prev = lam * z[i] + (1 - lam) * prev;
      stat[i] = prev;
      limit[i] = L * Math.sqrt(lam / (2 - lam) * (1 - Math.pow(1 - lam, 2 * t)));
      if (Math.abs(prev) > limit[i]) { signal[i] = true; prev = 0; t = 0; }
    }
    return { stat: stat, limit: limit, signal: signal };
  }

  // Two-sided tabular CUSUM; both sides restart after a signal.
  function cusum(z, k, h) {
    var n = z.length, upper = new Array(n), lower = new Array(n), signal = new Array(n).fill(false);
    var hi = 0, lo = 0;
    for (var i = 0; i < n; i++) {
      hi = Math.max(0, hi + z[i] - k);
      lo = Math.max(0, lo - z[i] - k);
      upper[i] = hi; lower[i] = lo;
      if (hi > h || lo > h) { signal[i] = true; hi = 0; lo = 0; }
    }
    return { upper: upper, lower: lower, signal: signal };
  }

  var METHODS = ["shewhart", "western_electric", "ewma", "cusum"];

  // ---------------------------------------------------------------------
  // Chart points (src/monitor.py build_points and sql/checks/run_sheet.sql)
  // ---------------------------------------------------------------------

  function zoneName(furnaceId, zone) { return furnaceId + " zone " + zone; }

  // One row per run: mass in, mass that survives firing, expected recovered mass.
  // Input masses are the lab database's copies, as in run_sheet.sql.
  function runSheet(lab, day) {
    var byRun = {};
    day.doses.forEach(function (d) {
      if (d.recorded_mass_g === null || d.recorded_mass_g === undefined || isNaN(d.recorded_mass_g)) return;
      var r = byRun[d.run_id] || (byRun[d.run_id] = { m_in_g: 0, m_stable_g: 0 });
      r.m_in_g += d.recorded_mass_g;
      r.m_stable_g += d.recorded_mass_g * (1 - lab.precursors[d.precursor].volatile_loss_frac);
    });
    return day.runs.map(function (r) {
      var rc = lab.recipes[r.recipe_id];
      var m = byRun[r.run_id] || { m_in_g: 0, m_stable_g: 0 };
      return Object.assign({}, r, {
        m_in_g: m.m_in_g,
        m_stable_g: m.m_stable_g,
        expected_recovery_frac: rc.expected_recovery_frac,
        expected_recovered_g: m.m_stable_g * rc.expected_recovery_frac,
        expected_d50_um: rc.expected_d50_um
      });
    });
  }

  function buildPoints(lab, days) {
    var a = lab.dispense_model.dispense_sd_floor_g, b = lab.dispense_model.dispense_sd_rel;
    var p1 = lab.meta.phase1_end_ts;
    var pts = [];
    days.forEach(function (day, di) {
      day.doses.forEach(function (d) {
        var sd = Math.sqrt(a * a + (b * d.target_mass_g) * (b * d.target_mass_g));
        pts.push({
          stream: d.station_id + " | dispense", equipment: d.station_id, metric: "dispense",
          ts: d.dispensed_ts, key: d.dispense_id, day: di, run_id: d.run_id, dispense_id: d.dispense_id,
          raw: d.dispensed_mass_g, residual: (d.dispensed_mass_g - d.target_mass_g) / sd
        });
      });
      runSheet(lab, day).forEach(function (r) {
        var eq = zoneName(r.furnace_id, r.zone);
        var key = r.unload_ts + "|" + r.run_id;
        pts.push({
          stream: eq + " | recovery", equipment: eq, metric: "recovery", ts: r.unload_ts, key: key, day: di,
          run_id: r.run_id, raw: r.recovered_mass_g, residual: r.recovered_mass_g / r.expected_recovered_g - 1
        });
        pts.push({
          stream: eq + " | d50", equipment: eq, metric: "d50", ts: r.measured_ts, key: key, day: di,
          run_id: r.run_id, raw: r.d50_um, residual: Math.log(r.d50_um / r.expected_d50_um)
        });
      });
      day.furnace.forEach(function (f) {
        var eq = zoneName(f.furnace_id, f.zone);
        pts.push({
          stream: eq + " | furnace_temp", equipment: eq, metric: "furnace_temp", ts: f.start_ts, key: f.firing_id,
          day: di, run_id: null, firing_id: f.firing_id, raw: f.tc_mean_c, residual: f.tc_mean_c - f.setpoint_c
        });
      });
    });
    pts.forEach(function (p) { p.phase1 = p.ts < p1; });
    return pts;
  }

  function cmp(x, y) { return x < y ? -1 : x > y ? 1 : 0; }

  // Run all four rules on every stream. approach: "normalized" (recipe
  // residuals, pooled sigma) or "naive" (raw values, sigma per stream).
  function runCharts(lab, points, approach) {
    var column = approach === "naive" ? "raw" : "residual";
    var limits = lab.limits[approach];
    var c = lab.constants;
    var groups = {};
    points.forEach(function (p) { (groups[p.stream] || (groups[p.stream] = [])).push(p); });
    var charts = {};
    Object.keys(groups).sort().forEach(function (stream) {
      var g = groups[stream].slice().sort(function (p, q) { return cmp(p.ts, q.ts) || cmp(p.key, q.key); });
      var lim = limits[stream];
      var z = g.map(function (p) { return (p[column] - lim.center) / lim.sigma; });
      var we = westernElectric(z);
      var ew = ewma(z, c.ewma_lambda, c.ewma_L);
      var cu = cusum(z, c.cusum_k, c.cusum_h);
      charts[stream] = {
        stream: stream, metric: g[0].metric, equipment: g[0].equipment, approach: approach,
        center: lim.center, sigma: lim.sigma, points: g, z: z,
        signal: { shewhart: shewhart(z, c.shewhart_L), western_electric: we.signal, ewma: ew.signal, cusum: cu.signal },
        we_rule: we.rule, ewma: ew, cusum: cu
      };
    });
    return charts;
  }

  // Every signal as a flat list, for comparison with the Python results.
  function allSignals(charts) {
    var out = [];
    Object.keys(charts).forEach(function (s) {
      var ch = charts[s];
      METHODS.forEach(function (m) {
        ch.signal[m].forEach(function (hit, i) {
          if (hit) out.push({ approach: ch.approach, method: m, stream: s, ts: ch.points[i].ts, run_id: ch.points[i].run_id });
        });
      });
    });
    return out;
  }

  // ---------------------------------------------------------------------
  // Reconciliation (sql/checks/reconcile.sql and src/reconcile.py)
  // ---------------------------------------------------------------------

  function digits(v) { return v.toFixed(4).replace(".", "").split("").sort().join(""); }

  function likelyCause(f, tol) {
    var rec = f.recorded_mass_g, act = f.dispensed_mass_g;
    var same = function (x, y) { return x !== null && y !== null && x !== undefined && y !== undefined && Math.abs(x - y) <= tol; };
    if (same(rec, f.target_mass_g)) return "target saved instead of measured value";
    if (Math.abs(rec - act * 10) <= 10 * tol || Math.abs(rec - act / 10) <= tol) return "decimal point shifted";
    if (same(rec, f.prev_on_station_g)) return "previous dose on the station saved again";
    if (digits(rec) === digits(act)) return "digits transposed";
    return "unexplained";
  }

  // Doses whose two records disagree, or whose database copy is missing.
  function reconcile(lab, days) {
    var tol = lab.constants.reconcile_tolerance_g;
    var all = [];
    days.forEach(function (day, di) { day.doses.forEach(function (d) { all.push(Object.assign({ day: di }, d)); }); });
    all.sort(function (x, y) { return cmp(x.station_id, y.station_id) || cmp(x.dispensed_ts, y.dispensed_ts) || (x.dispense_id - y.dispense_id); });
    var flags = [];
    all.forEach(function (d, i) {
      var prev = i > 0 && all[i - 1].station_id === d.station_id ? all[i - 1].dispensed_mass_g : null;
      var row = Object.assign({}, d, { prev_on_station_g: prev });
      var missing = d.recorded_mass_g === null || d.recorded_mass_g === undefined || isNaN(d.recorded_mass_g);
      if (missing) {
        flags.push(Object.assign(row, { issue: "not_uploaded", likely_cause: "not uploaded", diff_g: null }));
      } else if (Math.abs(d.recorded_mass_g - d.dispensed_mass_g) > tol) {
        flags.push(Object.assign(row, { issue: "value_mismatch", diff_g: d.recorded_mass_g - d.dispensed_mass_g, likely_cause: likelyCause(row, tol) }));
      }
    });
    return flags;
  }

  // ---------------------------------------------------------------------
  // Swap check (src/swaps.py)
  // ---------------------------------------------------------------------

  function scorePairs(sheet, st) {
    var zr = function (rec, exp) { return (rec / exp - 1 - st.rec_center) / st.rec_sigma; };
    var zd = function (d50, exp) { return (Math.log(d50 / exp) - st.d50_center) / st.d50_sigma; };
    var byFiring = {}, order = [];
    sheet.forEach(function (r) {
      if (!byFiring[r.firing_id]) { byFiring[r.firing_id] = []; order.push(r.firing_id); }
      byFiring[r.firing_id].push(r);
    });
    var pairs = [];
    order.forEach(function (fid) {
      var g = byFiring[fid];
      for (var i = 0; i < g.length; i++) {
        for (var j = i + 1; j < g.length; j++) {
          var a = g[i], b = g[j];
          if (a.recipe_id === b.recipe_id) continue;
          var asLabelled = Math.pow(zr(a.recovered_mass_g, a.expected_recovered_g), 2) + Math.pow(zd(a.d50_um, a.expected_d50_um), 2)
            + Math.pow(zr(b.recovered_mass_g, b.expected_recovered_g), 2) + Math.pow(zd(b.d50_um, b.expected_d50_um), 2);
          var ifSwapped = Math.pow(zr(a.recovered_mass_g, b.expected_recovered_g), 2) + Math.pow(zd(a.d50_um, b.expected_d50_um), 2)
            + Math.pow(zr(b.recovered_mass_g, a.expected_recovered_g), 2) + Math.pow(zd(b.d50_um, a.expected_d50_um), 2);
          pairs.push({ firing_id: fid, run_a: a.run_id, run_b: b.run_id, score_as_labelled: asLabelled, score_if_swapped: ifSwapped });
        }
      }
    });
    return pairs;
  }

  // Flag pairs unlikely as labelled and normal once swapped; one swap per run.
  function findSwaps(lab, sheet) {
    var c = lab.constants;
    var cands = scorePairs(sheet, lab.swap_stats).filter(function (p) {
      return p.score_as_labelled > c.swap_flag_at && p.score_if_swapped < c.swap_accept_at;
    });
    cands.sort(function (p, q) { return p.score_if_swapped - q.score_if_swapped; });
    var used = {}, keep = [];
    cands.forEach(function (p) {
      if (used[p.run_a] || used[p.run_b]) return;
      keep.push(p); used[p.run_a] = used[p.run_b] = true;
    });
    return keep;
  }

  // ---------------------------------------------------------------------
  // One day's check: every possible problem, with evidence and next steps.
  // The causes and controls come from failure_mode_map.md.
  // ---------------------------------------------------------------------

  var METHOD_NAME = { shewhart: "Shewhart I chart", western_electric: "Western Electric rules", ewma: "EWMA", cusum: "CUSUM" };
  var WE_RULE = {
    1: "rule 1, one point beyond 3 sigma",
    2: "rule 2, 2 of 3 points beyond 2 sigma",
    3: "rule 3, 4 of 5 points beyond 1 sigma",
    4: "rule 4, 8 points in a row on one side"
  };

  function fmt(x, n) { return (x >= 0 ? "+" : "") + x.toFixed(n); }
  function hhmm(ts) { return ts.slice(11, 16); }

  // What a signal on each kind of chart may mean, by whether it is one point or a trend.
  function interpret(metric, equipment, trend, high) {
    var hl = high ? "high" : "low";
    if (metric === "dispense") {
      return trend ? {
        title: equipment + " doses drifting " + hl,
        causes: ["powder building up at the dosing head", "the balance drifting out of calibration"],
        action: "Run a check-weight test on " + equipment + " and clean the dosing head. Each dose can still pass its tolerance check while this happens."
      } : {
        title: "A dose far from target on " + equipment,
        causes: ["a clog or a spill at the dosing head", "a disturbance at the balance (a draft or a knock)",
                 "the start of a lasting shift on " + equipment + ", if the next doses stay " + hl],
        action: "Check that dose against its tolerance and re-dispense if needed."
      };
    }
    if (metric === "recovery") {
      return trend ? {
        title: "Recovered mass running " + hl + " in " + equipment,
        causes: high ? ["dwell too short, so carbonates do not fully decompose", "the recovery balance reading high"]
                     : ["more powder than usual left in the crucibles", "the recovery balance reading low"],
        action: "Check the recovery balance with a check weight and review this zone's firing records."
      } : {
        title: "Recovered mass " + (high ? "above" : "below") + " what the recipe predicts, " + equipment,
        causes: (high ? ["a dose record in the database lower than what was dispensed (upload error)", "this sample's label swapped with another", "incomplete decomposition in this run"]
                      : ["powder left in the crucible or spilled", "a dose record in the database higher than what was dispensed (upload error)", "this sample's label swapped with another"])
          .concat(["the start of a lasting shift in " + equipment + ", if the next samples stay " + hl]),
        action: "Compare this run's dose records with the station log, and check its label."
      };
    }
    if (metric === "d50") {
      return trend ? {
        title: "Particles running " + (high ? "coarse" : "fine") + " in " + equipment,
        causes: high ? ["the zone running hot while its thermocouple reads low", "the particle size analyzer drifting, if other zones shift too"]
                     : ["the zone running cool", "the particle size analyzer drifting, if other zones shift too"],
        action: "Check this zone's thermocouple against a calibrated reference, and measure a reference material on the analyzer."
      } : {
        title: "Particle size " + (high ? "high" : "low") + " for one sample from " + equipment,
        causes: ["this sample's label swapped with another", "sample preparation, for example poor dispersion", "a measurement error",
                 "the zone starting to run " + (high ? "hot" : "cool") + ", if the next samples from it stay " + (high ? "coarse" : "fine")],
        action: "Remeasure the sample and check its label."
      };
    }
    return {
      title: equipment + " temperature off setpoint",
      causes: ["a controller or heating element fault"],
      action: "Check the furnace controller's alarms and the heating elements in " + equipment + "."
    };
  }

  function chartProblems(charts, dayIndex, methods, lab) {
    var problems = [];
    Object.keys(charts).forEach(function (s) {
      var ch = charts[s];
      var hits = [];
      ch.points.forEach(function (p, i) {
        if (p.day !== dayIndex) return;
        methods.forEach(function (m) {
          if (!ch.signal[m][i]) return;
          var trend = m === "ewma" || m === "cusum" || (m === "western_electric" && ch.we_rule[i] > 1);
          var high = m === "ewma" ? ch.ewma.stat[i] > 0 : m === "cusum" ? ch.cusum.upper[i] > ch.cusum.lower[i] : ch.z[i] > 0;
          hits.push({ i: i, m: m, trend: trend, high: high });
        });
      });
      if (!hits.length) return;
      // A trend rule that fires on a point already beyond the Shewhart limit is
      // reacting to that one point, so it does not by itself show a lasting shift.
      var L = lab.constants.shewhart_L;
      var trendHits = hits.filter(function (h) { return h.trend && Math.abs(ch.z[h.i]) <= L; });
      var lead = trendHits.length ? trendHits[0] : hits[0];
      var info = interpret(ch.metric, ch.equipment, !!trendHits.length, lead.high);
      var evidence = hits.map(function (h) {
        var p = ch.points[h.i];
        var what = METHOD_NAME[h.m] + (h.m === "western_electric" ? " (" + WE_RULE[ch.we_rule[h.i]] + ")" : "");
        var stat = h.m === "ewma" ? "EWMA " + fmt(ch.ewma.stat[h.i], 2) + " against a limit of " + ch.ewma.limit[h.i].toFixed(2)
          : h.m === "cusum" ? "CUSUM " + Math.max(ch.cusum.upper[h.i], ch.cusum.lower[h.i]).toFixed(2) + " against h = " + lab.constants.cusum_h
          : "z = " + fmt(ch.z[h.i], 2);
        var who = p.run_id ? p.run_id : p.firing_id;
        return what + " at " + hhmm(p.ts) + " (" + who + "): " + stat;
      });
      problems.push({
        kind: "chart", severity: "investigate", stream: s, method: lead.m, run_ids: hits.map(function (h) { return ch.points[h.i].run_id; }),
        title: info.title, evidence: evidence, causes: info.causes, action: info.action
      });
    });
    // A coarse-particle trend with a quiet furnace log points at the thermocouple itself.
    problems.forEach(function (pr) {
      if (charts[pr.stream].metric !== "d50" || pr.title.indexOf("coarse") < 0) return;
      var eq = charts[pr.stream].equipment;
      var log = charts[eq + " | furnace_temp"];
      var quiet = log && !log.points.some(function (p, i) {
        return p.day === dayIndex && methods.some(function (m) { return log.signal[m][i]; });
      });
      if (quiet) pr.evidence.push("The furnace log for " + eq + " shows nothing unusual today, so the thermocouple itself is a suspect.");
    });
    return problems;
  }

  function checkDay(lab, days, dayIndex, methods, charts) {
    charts = charts || runCharts(lab, buildPoints(lab, days.slice(0, dayIndex + 1)), "normalized");
    var day = days[dayIndex];
    var problems = [];

    reconcile(lab, days.slice(0, dayIndex + 1)).filter(function (f) { return f.day === dayIndex; }).forEach(function (f) {
      var missing = f.issue === "not_uploaded";
      problems.push({
        kind: "reconcile", severity: "act", run_ids: [f.run_id], dispense_id: f.dispense_id,
        title: missing ? "Dose missing from the lab database" : "Database record differs from the station log",
        evidence: [missing
          ? f.run_id + ", " + f.precursor + ": " + f.station_id + " dispensed " + f.dispensed_mass_g.toFixed(4) + " g, but the database has no record."
          : f.run_id + ", " + f.precursor + ": " + f.station_id + " dispensed " + f.dispensed_mass_g.toFixed(4) + " g; the database has " + f.recorded_mass_g.toFixed(4) + " g."],
        causes: ["likely cause: " + f.likely_cause],
        action: "Correct the record from the station log. Upload straight from the instrument so nobody retypes values."
      });
    });

    findSwaps(lab, runSheet(lab, day)).forEach(function (p) {
      problems.push({
        kind: "swap", severity: "act", run_ids: [p.run_a, p.run_b],
        title: "Possible label swap: " + p.run_a + " and " + p.run_b,
        evidence: ["Both from firing " + p.firing_id + ". As labelled the pair scores " + p.score_as_labelled.toFixed(1)
          + " (above " + lab.constants.swap_flag_at.toFixed(1) + " is very unlikely); with the labels swapped it scores "
          + p.score_if_swapped.toFixed(1) + " (below " + lab.constants.swap_accept_at.toFixed(1) + " looks normal)."],
        causes: ["the two crucibles' labels were exchanged at unloading"],
        action: "Check both labels against the crucible position map, and remeasure if unsure."
      });
    });

    // A swap or an upload error explains the chart signals it causes on its own
    // runs, so fold those into it: the list then points at the root cause.
    // An upload error can only move the recovered mass chart; a swap moves both.
    var NICE = { recovery: "recovered mass", d50: "particle size" };
    var kept = chartProblems(charts, dayIndex, methods, lab).filter(function (cp) {
      var metric = charts[cp.stream].metric;
      var owner = problems.find(function (a) {
        var moves = a.kind === "swap" ? (metric === "recovery" || metric === "d50") : (a.kind === "reconcile" && metric === "recovery");
        return moves && cp.run_ids.every(function (r) { return a.run_ids.indexOf(r) >= 0; });
      });
      if (!owner) return true;
      (owner.explains || (owner.explains = [])).push(charts[cp.stream].equipment + " " + NICE[metric]);
      return false;
    });
    problems.forEach(function (a) {
      if (a.explains) a.evidence.push("This also explains the chart signals on " + a.explains.join(", ") + ".");
    });
    return problems.concat(kept);
  }

  global.LabCheck = {
    METHODS: METHODS, METHOD_NAME: METHOD_NAME,
    shewhart: shewhart, westernElectric: westernElectric, ewma: ewma, cusum: cusum,
    runSheet: runSheet, buildPoints: buildPoints, runCharts: runCharts, allSignals: allSignals,
    reconcile: reconcile, likelyCause: likelyCause, scorePairs: scorePairs, findSwaps: findSwaps,
    checkDay: checkDay
  };
})(typeof window !== "undefined" ? window : this);
