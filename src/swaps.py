"""Sample swap detection from cross-step consistency. SIMULATED data.

Every sample carries two signatures that should agree with its own recipe:
  recovery: recovered mass against the mass its recipe and doses predict
  D50:      particle size against the recipe's expected D50
Each is turned into a z score, and a run's consistency score is the sum of
its squared z scores. With no fault, that sum follows a chi-square
distribution with 2 degrees of freedom per run.

For every pair of runs from the same firing (the only place a crucible swap
can happen) the check asks two questions:
  1. As labelled, are the two runs jointly very unlikely?
     Score above the 99.9th percentile of chi-square with 4 df (18.5).
  2. With their labels swapped, do both runs look normal?
     Score below the 99th percentile of chi-square with 4 df (13.3).
A pair is flagged only if both answers are yes. The second question is what
separates a swap from a single bad run: an upload error makes one run look
wrong, and swapping it with a neighbour only moves the problem.

Limit: a swap between two recipes with similar batch size, yield and D50
leaves no signature and cannot be found this way.
This module never reads the truth_* tables.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd
from scipy.stats import chi2

FLAG_LEVEL = 0.999  # how unlikely the pair must be as labelled
ACCEPT_LEVEL = 0.99  # how normal the pair must look once swapped
DOF = 4  # two runs x two signatures


FLAG_AT = float(chi2.ppf(FLAG_LEVEL, DOF))  # 18.47
ACCEPT_AT = float(chi2.ppf(ACCEPT_LEVEL, DOF))  # 13.28


def score_pairs(run_sheet: pd.DataFrame, rec_center: float, rec_sigma: float, d50_center: float, d50_sigma: float) -> pd.DataFrame:
    """Score every pair of different-recipe runs that shared a firing.

    run_sheet is the output of sql/checks/run_sheet.sql. Centers and sigmas
    are the Phase I statistics of the normalized recovery and D50 residuals.
    Returns one row per pair with score_as_labelled and score_if_swapped.
    """

    def z_rec(recovered, expected):
        return (recovered / expected - 1 - rec_center) / rec_sigma

    def z_d50(d50, expected):
        return (np.log(d50 / expected) - d50_center) / d50_sigma

    pairs = []
    for firing_id, g in run_sheet.groupby("firing_id", sort=False):
        rows = list(g.itertuples(index=False))
        for a, b in combinations(rows, 2):
            if a.recipe_id == b.recipe_id:
                continue  # a swap within one recipe changes nothing
            as_labelled = (
                z_rec(a.recovered_mass_g, a.expected_recovered_g) ** 2
                + z_d50(a.d50_um, a.expected_d50_um) ** 2
                + z_rec(b.recovered_mass_g, b.expected_recovered_g) ** 2
                + z_d50(b.d50_um, b.expected_d50_um) ** 2
            )
            if_swapped = (
                z_rec(a.recovered_mass_g, b.expected_recovered_g) ** 2
                + z_d50(a.d50_um, b.expected_d50_um) ** 2
                + z_rec(b.recovered_mass_g, a.expected_recovered_g) ** 2
                + z_d50(b.d50_um, a.expected_d50_um) ** 2
            )
            pairs.append(
                {
                    "firing_id": firing_id,
                    "run_a": a.run_id,
                    "run_b": b.run_id,
                    "score_as_labelled": float(as_labelled),
                    "score_if_swapped": float(if_swapped),
                    "flagged_ts": max(pd.Timestamp(a.measured_ts), pd.Timestamp(b.measured_ts)),
                }
            )
    cols = ["firing_id", "run_a", "run_b", "score_as_labelled", "score_if_swapped", "flagged_ts"]
    return pd.DataFrame(pairs, columns=cols)


def find_swaps(run_sheet: pd.DataFrame, rec_center: float, rec_sigma: float, d50_center: float, d50_sigma: float) -> pd.DataFrame:
    """Return one row per flagged pair (same arguments as score_pairs)."""
    pairs = score_pairs(run_sheet, rec_center, rec_sigma, d50_center, d50_sigma)
    candidates = pairs[(pairs["score_as_labelled"] > FLAG_AT) & (pairs["score_if_swapped"] < ACCEPT_AT)]
    # A run can be in only one swap. Keep the best explanation for each run.
    keep, used = [], set()
    for idx, c in candidates.sort_values("score_if_swapped").iterrows():
        if c["run_a"] in used or c["run_b"] in used:
            continue
        keep.append(idx)
        used.update((c["run_a"], c["run_b"]))
    return pairs.loc[keep].reset_index(drop=True)
