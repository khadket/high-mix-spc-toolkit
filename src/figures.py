"""Figures for the walkthrough report. All data is SIMULATED, and every title says so.

Run from the repo root:
    python src/figures.py      # writes figures/*.png (builds the databases if missing)

Charts are drawn from the same functions the detectors use, so a figure
shows exactly what the evaluation scored. The shaded fault windows come from
the ground truth and are there only to help the reader.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import detectors  # noqa: E402
import monitor  # noqa: E402
import swaps  # noqa: E402
from database import DEFAULT_DB_PATH, connect  # noqa: E402
from detect import detect_all  # noqa: E402
from evaluate import ensure_databases, load_truth  # noqa: E402

FIG_DIR = Path(__file__).resolve().parents[1] / "figures"

# Colors: one data hue, one alarm hue, and neutral inks. Alarms also get their
# own marker shape, so color is never the only cue.
INK, INK2, MUTED = "#0b0b0b", "#52514e", "#898781"
GRID, AXIS, SURFACE, WASH = "#e1e0d9", "#c3c2b7", "#fcfcfb", "#ecebe6"
DATA, ALARM = "#2a78d6", "#d03b3b"


def apply_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": SURFACE,
            "axes.facecolor": SURFACE,
            "savefig.facecolor": SURFACE,
            "font.family": ["Segoe UI", "DejaVu Sans", "sans-serif"],
            "font.size": 9,
            "text.color": INK,
            "axes.labelcolor": INK2,
            "axes.titlecolor": INK,
            "axes.titlesize": 10,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.edgecolor": AXIS,
            "axes.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.grid.axis": "y",
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelcolor": INK2,
            "ytick.labelcolor": INK2,
            "legend.frameon": False,
            "legend.fontsize": 8,
        }
    )


def stream_frame(points: pd.DataFrame, stream: str, approach: str) -> pd.DataFrame:
    column, pooled = monitor.APPROACHES[approach]
    zp = monitor.add_z(points, column, pooled)
    return zp[zp["stream"] == stream].reset_index(drop=True)


def shade(ax, x0, x1, label=None):
    ax.axvspan(x0, x1, color=WASH, zorder=0, lw=0)
    if label:
        ax.text(x0, 0.03, " " + label, transform=ax.get_xaxis_transform(), va="bottom", ha="left", fontsize=8, color=INK2)


def baseline_line(ax, x, label=False):
    ax.axvline(x, color=MUTED, lw=0.8, zorder=1)
    if label:
        ax.text(x, 0.03, "end of baseline  ", transform=ax.get_xaxis_transform(), va="bottom", ha="right", fontsize=8, color=INK2)


def clip_y(ax, x, y, lo, hi):
    """Limit the y range and mark any point beyond it at the edge, with its value.

    One extreme point (a sample swap, for example) would otherwise squash the
    axis and hide everything else.
    """
    ax.set_ylim(lo, hi)
    y = np.asarray(y, dtype=float)
    x = np.asarray(x)
    for xi, yi in zip(x[y > hi], y[y > hi]):
        ax.annotate(f"off scale: {yi:.0f}", (xi, hi), xytext=(4, -2), textcoords="offset points", va="top", fontsize=8,
                    color=INK2, annotation_clip=False)
        ax.scatter([xi], [hi], s=30, marker="^", color=ALARM, zorder=5, clip_on=False)


def date_axis(ax):
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))


def limits(ax, center, lcl, ucl, x=None):
    """Center line solid, control limits dashed (a threshold, not a grid)."""
    kw = dict(color=INK2, lw=0.8, zorder=2)
    if x is None:
        ax.axhline(center, **kw)
        if lcl is not None:
            ax.axhline(lcl, ls="--", **kw)
        ax.axhline(ucl, ls="--", **kw)
    else:
        ax.plot(x, center, **kw)
        ax.plot(x, ucl, ls="--", **kw)
        if lcl is not None:
            ax.plot(x, lcl, ls="--", **kw)


def points_and_alarms(ax, x, y, alarm, size=6, connect=False):
    if connect:
        ax.plot(x, y, color=DATA, lw=1.0, zorder=3)
    ax.scatter(x, y, s=size, color=DATA, lw=0, zorder=3, label="point")
    if alarm.any():
        ax.scatter(np.asarray(x)[alarm], np.asarray(y)[alarm], s=40, marker="X", color=ALARM,
                   edgecolor=SURFACE, linewidth=0.8, zorder=4, label=f"signal ({int(alarm.sum())})")


def week_ticks(ax, ts: pd.Series):
    """Tick the first point of each week with its date (x is point order)."""
    week = ts.dt.to_period("W-SUN")
    first = np.flatnonzero(week.ne(week.shift()).to_numpy())
    ax.set_xticks(first)
    ax.set_xticklabels([ts.iat[i].strftime("%b %d") for i in first])


def fig_dispense_drift(faulty, faults):
    """DISP-2: the raw chart misses the drift; normalized charts catch it."""
    pts = faulty["points"]
    stream = "DISP-2 | dispense"
    raw = stream_frame(pts, stream, "naive")
    nrm = stream_frame(pts, stream, "normalized")
    x = np.arange(len(raw))
    f = faults[faults["fault_type"] == "dispense_drift"].iloc[0]
    in_fault = ((raw["ts"] >= f.start_ts) & (raw["ts"] < f.end_ts)).to_numpy()
    fx0, fx1 = x[in_fault].min(), x[in_fault].max()
    p1x = int(np.flatnonzero(~raw["phase1"].to_numpy())[0])

    fig, axes = plt.subplots(4, 1, figsize=(10, 10.5), sharex=True)
    fig.suptitle("SIMULATED DATA. DISP-2 dispensing: a slow over-dose drift, raw chart vs normalized charts",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")

    # (a) naive raw values
    ax = axes[0]
    c, s = raw["center"].iat[0], raw["sigma"].iat[0]
    limits(ax, c, c - 3 * s, c + 3 * s)
    points_and_alarms(ax, x, raw["raw"], detectors.shewhart(raw["z"].to_numpy()))
    ax.set_title("Naive: raw dispensed mass, Shewhart I chart. Limits are so wide that the drift is invisible;\n"
                 "the signals are just large doses, and they happen with or without the drift")
    ax.set_ylabel("dispensed mass (g)")

    # (b) normalized I chart
    ax = axes[1]
    z = nrm["z"].to_numpy()
    limits(ax, 0, -3, 3)
    points_and_alarms(ax, x, z, detectors.shewhart(z))
    ax.set_title("Normalized: each dose's error divided by the sd expected for its size, I chart (z units)")
    ax.set_ylabel("z")

    # (c) moving range chart
    ax = axes[2]
    mr = detectors.moving_range(z)
    mr_bar = np.nanmean(mr[: p1x])
    limits(ax, mr_bar, None, detectors.D4_N2 * mr_bar)
    points_and_alarms(ax, x, mr, np.nan_to_num(mr) > detectors.D4_N2 * mr_bar)
    ax.set_title("Normalized: moving range chart (the MR half of I-MR). It watches spread, and the drift does not change spread")
    ax.set_ylabel("moving range (z)")

    # (d) EWMA
    ax = axes[3]
    stat, lim, sig = detectors.ewma(z)
    limits(ax, np.zeros_like(stat), -lim, lim, x=x)
    points_and_alarms(ax, x, stat, sig, size=4, connect=True)
    ax.set_title(f"Normalized: EWMA (lambda {detectors.EWMA_LAMBDA}). Averaging recent doses makes a small steady shift stand out")
    ax.set_ylabel("EWMA of z")

    for i, ax in enumerate(axes):
        shade(ax, fx0, fx1, "drift active (ground truth)" if i == 0 else None)
        baseline_line(ax, p1x, label=(i == 0))
        ax.legend(loc="upper right", ncol=2, handletextpad=0.3, borderaxespad=0.2)
    week_ticks(axes[-1], raw["ts"])
    axes[-1].set_xlabel("doses on DISP-2 in time order (ticks mark the first dose of each week)")
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    return fig


def fig_hot_zone(faulty, faults):
    """FURN-1 zone 3: the log looks normal; normalized D50 shows the hot zone."""
    pts = faulty["points"]
    equip = "FURN-1 zone 3"
    raw = stream_frame(pts, f"{equip} | d50", "naive")
    nrm = stream_frame(pts, f"{equip} | d50", "normalized")
    tc = stream_frame(pts, f"{equip} | furnace_temp", "normalized")
    f = faults[faults["fault_type"] == "furnace_zone_hot"].iloc[0]
    p1 = pts.loc[~pts["phase1"], "ts"].min()

    fig, axes = plt.subplots(4, 1, figsize=(10, 10.5), sharex=True)
    fig.suptitle("SIMULATED DATA. FURN-1 zone 3 running 15 C hot: the furnace log looks normal, the product does not",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")

    ax = axes[0]
    c, s = raw["center"].iat[0], raw["sigma"].iat[0]
    # A negative lower limit means nothing for a particle size, so it is left off.
    limits(ax, c, (c - 3 * s) if c - 3 * s > 0 else None, c + 3 * s)
    points_and_alarms(ax, raw["ts"], raw["raw"], detectors.shewhart(raw["z"].to_numpy()), size=14)
    ax.set_title("Naive: raw D50, Shewhart I chart. Recipe-to-recipe differences swamp an 8% shift")
    ax.set_ylabel("D50 (um)")

    ax = axes[1]
    tz = tc["z"].to_numpy()
    limits(ax, 0, -3, 3)
    points_and_alarms(ax, tc["ts"], tz, detectors.shewhart(tz), size=14)
    ax.set_title("Furnace log: control thermocouple minus setpoint, I chart (z units). The fault cannot show here because\n"
                 "the thermocouple itself reads low. The one signal also appears on the fault-free twin: a false alarm")
    ax.set_ylabel("z")

    ax = axes[2]
    z = nrm["z"].to_numpy()
    limits(ax, 0, -3, 3)
    points_and_alarms(ax, nrm["ts"], z, detectors.shewhart(z), size=14)
    clip_y(ax, nrm["ts"], z, -5, 8)
    ax.set_title("Normalized: log(measured D50 / recipe's expected D50), I chart (z units). The shift is there but small.\n"
                 "The point off the top is a sample swap, which the swap check catches")
    ax.set_ylabel("z")

    ax = axes[3]
    up, lo, sig = detectors.cusum(z)
    ax.axhline(detectors.CUSUM_H, color=INK2, lw=0.8, ls="--", zorder=2)
    ax.plot(nrm["ts"], up, color=DATA, lw=1.2, zorder=3, label="upper CUSUM (evidence of an upward shift)")
    ax.plot(nrm["ts"], lo, color=MUTED, lw=1.2, zorder=3, label="lower CUSUM (evidence of a downward shift)")
    if sig.any():
        ax.scatter(nrm["ts"][sig], np.maximum(up, lo)[sig], s=40, marker="X", color=ALARM, edgecolor=SURFACE,
                   linewidth=0.8, zorder=4, label=f"signal ({int(sig.sum())})")
    ax.text(nrm["ts"].iat[0], detectors.CUSUM_H, f"  decision interval h = {detectors.CUSUM_H}", va="bottom", fontsize=8, color=INK2)
    clip_y(ax, nrm["ts"], np.maximum(up, lo), 0, 10)
    ax.set_title("Normalized: CUSUM of the same residual. Small excesses add up until they cross h, then the chart restarts")
    ax.set_ylabel("cumulative sum (z)")
    ax.legend(loc="upper left", bbox_to_anchor=(0.0, -0.12), ncol=3, handletextpad=0.3)

    for i, ax in enumerate(axes):
        shade(ax, f.start_ts, f.end_ts, "zone running hot (ground truth)" if i == 0 else None)
        baseline_line(ax, p1, label=(i == 0))
        if i < 3:
            ax.legend(loc="upper right", ncol=2, handletextpad=0.3, borderaxespad=0.2)
        date_axis(ax)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    return fig


def fig_swap_check(faulty):
    """Every same-firing pair: how unlikely as labelled vs if swapped."""
    pairs = faulty["swap_pairs"]
    flagged = faulty["swaps"]
    upload_runs = set(faulty["reconciliation"]["run_id"])
    key = set(zip(flagged["run_a"], flagged["run_b"]))
    is_flag = np.array([(a, b) in key for a, b in zip(pairs["run_a"], pairs["run_b"])])

    fig, ax = plt.subplots(figsize=(10, 6.2))
    fig.suptitle("SIMULATED DATA. Sample swap check: every pair of runs that shared a firing",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.grid(True, which="major", axis="both")
    x, y = pairs["score_if_swapped"], pairs["score_as_labelled"]
    ax.scatter(x[~is_flag], y[~is_flag], s=10, color=DATA, alpha=0.55, lw=0, label=f"pair not flagged ({int((~is_flag).sum())})")
    ax.scatter(x[is_flag], y[is_flag], s=60, marker="X", color=ALARM, edgecolor=SURFACE, linewidth=0.8,
               label=f"pair flagged as a swap ({int(is_flag.sum())})", zorder=4)
    for r in pairs[is_flag].itertuples():
        ax.annotate(f"{r.run_a} / {r.run_b}", (r.score_if_swapped, r.score_as_labelled), xytext=(8, 0),
                    textcoords="offset points", va="center", fontsize=8, color=INK, zorder=6,
                    bbox=dict(fc=SURFACE, ec="none", pad=1.0))
    ax.axhline(swaps.FLAG_AT, color=INK2, lw=0.8, ls="--")
    ax.axvline(swaps.ACCEPT_AT, color=INK2, lw=0.8, ls="--")
    ax.text(ax.get_xlim()[0], swaps.FLAG_AT, f"  unlikely as labelled: above {swaps.FLAG_AT:.1f}", va="bottom", fontsize=8, color=INK2)
    ax.text(swaps.ACCEPT_AT, ax.get_ylim()[0], f" normal once swapped: left of {swaps.ACCEPT_AT:.1f}", va="bottom", ha="left",
            fontsize=8, color=INK2)

    # The pairs that are wrong both ways contain one bad run: a swapped run
    # paired with a third run, or a run whose upload the reconciliation
    # flagged. Swapping labels does not fix them, so they are not flagged.
    bad_runs = upload_runs | set(flagged["run_a"]) | set(flagged["run_b"])
    both_bad = pairs[(pairs["run_a"].isin(bad_runs) | pairs["run_b"].isin(bad_runs)) & ~is_flag]
    if len(both_bad):
        top = both_bad.loc[both_bad["score_as_labelled"].idxmax()]
        ax.annotate("pairs with one bad run (a swapped run paired with a third run,\n"
                    "or a run with an upload error): unlikely as labelled, and\n"
                    "swapping does not fix them, so they are not flagged",
                    (top["score_if_swapped"], top["score_as_labelled"]), xytext=(40, 400), textcoords="data",
                    ha="left", va="center", fontsize=8, color=INK2, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.set_xlabel("score if the two labels were swapped (sum of squared z, log scale)")
    ax.set_ylabel("score as labelled (sum of squared z, log scale)")
    ax.legend(loc="lower right")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    return fig


SHORT_LABEL = {
    ("naive", "shewhart"): "Naive: Shewhart",
    ("naive", "western_electric"): "Naive: Shewhart + WE rules",
    ("naive", "ewma"): "Naive: EWMA",
    ("naive", "cusum"): "Naive: CUSUM",
    ("normalized", "shewhart"): "Normalized: Shewhart",
    ("normalized", "western_electric"): "Normalized: Shewhart + WE rules",
    ("normalized", "ewma"): "Normalized: EWMA",
    ("normalized", "cusum"): "Normalized: CUSUM",
}


def fig_seed_delays(detail: pd.DataFrame):
    """Days to detect the drift and the hot zone, one dot per seed."""
    n_seeds = detail["seed"].nunique()
    rows = list(SHORT_LABEL)[::-1]  # naive at the bottom, normalized on top
    max_day = 15
    missed_x = max_day + 2.5
    rng = np.random.default_rng(0)  # jitter only

    fig, axes = plt.subplots(1, 2, figsize=(11, 5.6), sharey=True)
    fig.suptitle(f"SIMULATED DATA. Working days to detect each lasting fault, across {n_seeds} seeds (one dot per seed)",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    for ax, (fault, title) in zip(axes, (("dispense_drift", "Dispense drift on DISP-2"),
                                         ("furnace_zone_hot", "FURN-1 zone 3 running hot"))):
        d = detail[detail["fault_type"] == fault]
        for y, (approach, method) in enumerate(rows):
            r = d[(d["approach"] == approach) & (d["method"] == method)]
            color = DATA if approach == "normalized" else MUTED
            days = r.loc[r["detected"], "delay_workdays"].astype(float).to_numpy()
            n_missed = int((~r["detected"]).sum())
            ax.scatter(days, y + rng.uniform(-0.18, 0.18, len(days)), s=16, color=color, lw=0, alpha=0.85, zorder=3)
            ax.scatter(np.full(n_missed, missed_x) + rng.uniform(-0.6, 0.6, n_missed),
                       y + rng.uniform(-0.18, 0.18, n_missed), s=16, color=color, lw=0, alpha=0.85, zorder=3)
            if len(days):
                ax.plot([np.median(days)] * 2, [y - 0.3, y + 0.3], color=INK, lw=1.6, zorder=4)
            ax.text(missed_x + 1.6, y, f"{len(days)}/{n_seeds}", va="center", fontsize=8, color=INK2)
        ax.axvline(max_day + 1, color=AXIS, lw=0.8)
        ax.set_xlim(-0.8, missed_x + 3.2)
        ax.set_xticks(list(range(0, max_day + 1, 5)) + [missed_x])
        ax.set_xticklabels([str(t) for t in range(0, max_day + 1, 5)] + ["missed"])
        ax.text(missed_x + 1.6, len(rows) - 0.45, "caught", va="bottom", fontsize=8, color=INK2)
        ax.set_xlabel("working days from fault start to first signal")
        ax.set_title(title)
        ax.grid(True, axis="x")
        ax.grid(False, axis="y")
    axes[0].set_yticks(range(len(rows)))
    axes[0].set_yticklabels([SHORT_LABEL[r] for r in rows])
    handles = [
        plt.Line2D([], [], marker="o", ls="", color=DATA, label="normalized (recipe residuals)"),
        plt.Line2D([], [], marker="o", ls="", color=MUTED, label="naive (raw values)"),
        plt.Line2D([], [], color=INK, lw=1.6, label="median over the seeds that caught it"),
    ]
    fig.legend(handles=handles, loc="lower left", ncol=3, bbox_to_anchor=(0.01, 0.0))
    fig.tight_layout(rect=(0, 0.06, 1, 0.95))
    return fig


def main() -> None:
    ensure_databases(rebuild=False)
    con = connect(DEFAULT_DB_PATH)
    try:
        faulty = detect_all(con)
        faults, _ = load_truth(con)
    finally:
        con.close()

    apply_style()
    FIG_DIR.mkdir(exist_ok=True)
    for name, fig in (
        ("fig1_dispense_drift.png", fig_dispense_drift(faulty, faults)),
        ("fig2_hot_zone.png", fig_hot_zone(faulty, faults)),
        ("fig3_swap_check.png", fig_swap_check(faulty)),
    ):
        fig.savefig(FIG_DIR / name, dpi=150)
        plt.close(fig)
        print(f"wrote figures/{name}")

    seeds_csv = FIG_DIR.parent / "results" / "seeds_detail.csv"
    if seeds_csv.exists():
        fig = fig_seed_delays(pd.read_csv(seeds_csv))
        fig.savefig(FIG_DIR / "fig4_seed_delays.png", dpi=150)
        plt.close(fig)
        print("wrote figures/fig4_seed_delays.png")
    else:
        print("skipped fig4: run python src/evaluate_seeds.py first")


if __name__ == "__main__":
    main()
