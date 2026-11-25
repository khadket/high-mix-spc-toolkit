"""Control chart math. Every chart here works on standardized values z.

z = (x - center) / sigma, where center and sigma come from the Phase I
(baseline) data. Working in z units means one set of rules serves every chart,
whatever the metric. The naive and normalized methods differ only in what x
is (a raw measurement or a recipe-normalized residual), not in the chart math.

Each function returns a boolean array: True where the chart signals.
EWMA, CUSUM and the Western Electric rules restart after every signal, as a
lab would after investigating an alarm. That way one problem counts as one
signal instead of a long string of flagged points.
"""

from __future__ import annotations

import numpy as np

# d2 for subgroups of 2. The average moving range of independent normal data
# is 1.128 sigma, so sigma is estimated as MR-bar / 1.128.
D2_N2 = 1.128
# D4 for subgroups of 2: the moving range chart's upper limit is 3.267 MR-bar.
D4_N2 = 3.267

# Chart settings. All three are set to raise a false alarm about once every
# 370 points on independent normal data (in-control ARL about 370, checked by
# simulation in tests/test_detectors.py), so speed can be compared fairly.
SHEWHART_L = 3.0  # textbook 3 sigma limits
EWMA_LAMBDA = 0.2  # weight on the newest point; 0.2 suits shifts of about 1 sigma
EWMA_L = 2.86  # limit width that gives ARL about 370 with lambda = 0.2
CUSUM_K = 0.5  # allowance: half the 1 sigma shift the chart is tuned for
CUSUM_H = 4.77  # decision interval that gives ARL about 370 with k = 0.5


def mr_sigma(x: np.ndarray) -> float:
    """Sigma estimated from the average moving range: MR-bar / d2."""
    x = np.asarray(x, dtype=float)
    return float(np.mean(np.abs(np.diff(x))) / D2_N2)


def moving_range(x: np.ndarray) -> np.ndarray:
    """|x_i - x_(i-1)|, with NaN for the first point."""
    x = np.asarray(x, dtype=float)
    return np.concatenate([[np.nan], np.abs(np.diff(x))])


def shewhart(z: np.ndarray, limit: float = SHEWHART_L) -> np.ndarray:
    """Western Electric rule 1 alone: one point beyond +/- limit."""
    return np.abs(np.asarray(z, dtype=float)) > limit


def western_electric(z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The four Western Electric rules, checked point by point.

    Rule 1: one point beyond 3 sigma.
    Rule 2: 2 of the last 3 points beyond 2 sigma, on the same side.
    Rule 3: 4 of the last 5 points beyond 1 sigma, on the same side.
    Rule 4: 8 points in a row on the same side of the center line.

    Returns (signal, rule), where rule is the first rule that fired at each
    signal (0 where there is no signal). Only points since the last signal
    count toward a pattern.
    """
    z = np.asarray(z, dtype=float)
    signal = np.zeros(len(z), dtype=bool)
    rule = np.zeros(len(z), dtype=int)
    start = 0  # first point that may count toward a pattern
    for i in range(len(z)):
        w = z[start : i + 1]
        fired = 0
        if abs(z[i]) > 3:
            fired = 1
        elif _k_of_last_n(w, 2, 3, 2.0):
            fired = 2
        elif _k_of_last_n(w, 4, 5, 1.0):
            fired = 3
        elif len(w) >= 8 and (np.all(w[-8:] > 0) or np.all(w[-8:] < 0)):
            fired = 4
        if fired:
            signal[i], rule[i] = True, fired
            start = i + 1
    return signal, rule


def _k_of_last_n(w: np.ndarray, k: int, n: int, level: float) -> bool:
    """True if at least k of the last n values are beyond level on one side.

    The newest point must be one of them; otherwise the pattern would already
    have been flagged at an earlier point.
    """
    if len(w) < k:
        return False
    last = w[-n:]
    if w[-1] > level:
        return np.sum(last > level) >= k
    if w[-1] < -level:
        return np.sum(last < -level) >= k
    return False


def ewma(z: np.ndarray, lam: float = EWMA_LAMBDA, L: float = EWMA_L):
    """Exponentially weighted moving average chart.

    stat_i = lam * z_i + (1 - lam) * stat_(i-1), starting from 0.
    Limits widen over the first few points and settle at
    L * sqrt(lam / (2 - lam)). After a signal the chart restarts from 0.

    Returns (stat, limit, signal).
    """
    z = np.asarray(z, dtype=float)
    stat = np.zeros(len(z))
    limit = np.zeros(len(z))
    signal = np.zeros(len(z), dtype=bool)
    prev, t = 0.0, 0  # t = points since the last restart
    for i, zi in enumerate(z):
        t += 1
        prev = lam * zi + (1 - lam) * prev
        stat[i] = prev
        limit[i] = L * np.sqrt(lam / (2 - lam) * (1 - (1 - lam) ** (2 * t)))
        if abs(prev) > limit[i]:
            signal[i] = True
            prev, t = 0.0, 0
    return stat, limit, signal


def cusum(z: np.ndarray, k: float = CUSUM_K, h: float = CUSUM_H):
    """Two-sided tabular CUSUM.

    upper_i = max(0, upper_(i-1) + z_i - k)   piles up evidence of an upward shift
    lower_i = max(0, lower_(i-1) - z_i - k)   piles up evidence of a downward shift
    Signal when either passes h. After a signal both restart from 0.

    Returns (upper, lower, signal).
    """
    z = np.asarray(z, dtype=float)
    upper = np.zeros(len(z))
    lower = np.zeros(len(z))
    signal = np.zeros(len(z), dtype=bool)
    hi = lo = 0.0
    for i, zi in enumerate(z):
        hi = max(0.0, hi + zi - k)
        lo = max(0.0, lo - zi - k)
        upper[i], lower[i] = hi, lo
        if hi > h or lo > h:
            signal[i] = True
            hi = lo = 0.0
    return upper, lower, signal


METHODS = {
    "shewhart": lambda z: shewhart(z),
    "western_electric": lambda z: western_electric(z)[0],
    "ewma": lambda z: ewma(z)[2],
    "cusum": lambda z: cusum(z)[2],
}
