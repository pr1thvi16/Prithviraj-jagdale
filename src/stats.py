"""Small numeric helpers: runs, mean-shift change points."""
import numpy as np
from scipy.stats import median_abs_deviation


def runs(mask):
    """(start, end_inclusive) index pairs of True runs."""
    m = np.asarray(mask, bool)
    if not m.any():
        return []
    d = np.diff(np.r_[False, m, False].astype(int))
    return list(zip(np.where(d == 1)[0].tolist(), (np.where(d == -1)[0] - 1).tolist()))


def best_split(x, min_seg):
    """Best single mean-shift split of a NaN-free array: (index, delta, score) or None."""
    n = len(x)
    if n < 2 * min_seg:
        return None
    c = np.cumsum(x)
    tot = c[-1]
    k = np.arange(min_seg, n - min_seg + 1)
    left = c[k - 1] / k
    right = (tot - c[k - 1]) / (n - k)
    score = np.abs(left - right) * np.sqrt(k * (n - k) / n)
    i = int(np.argmax(score))
    return int(k[i]), float(right[i] - left[i]), float(score[i])


def segments_by_shift(x, min_seg, min_delta, depth=3):
    """Binary segmentation on mean shifts; x may contain NaN. Returns [(start, end_exclusive)] positions."""
    x = np.asarray(x, float)
    idx = np.where(~np.isnan(x))[0]
    out = []

    def rec(lo, hi, d):
        seg = x[idx[lo:hi]]
        s = best_split(seg, min_seg) if d > 0 else None
        if s and abs(s[1]) >= min_delta:
            k = lo + s[0]
            sd = np.sqrt((np.var(x[idx[lo:k]]) + np.var(x[idx[k:hi]])) / 2) + 1e-9
            if abs(s[1]) / sd > 1.5:            # the shift must dwarf the noise on either side
                rec(lo, k, d - 1)
                rec(k, hi, d - 1)
                return
        out.append((int(idx[lo]), int(idx[hi - 1]) + 1))

    if len(idx):
        rec(0, len(idx), depth)
    return out


def robust_z(x):
    x = np.asarray(x, float)
    med = np.nanmedian(x)
    mad = median_abs_deviation(x, nan_policy="omit") if np.isfinite(x).any() else np.nan
    return (x - med) / (1.4826 * mad + 1e-9)


def time_runs(mask, index, interval_min):
    """Like runs(), but a run also ends wherever the time index jumps (so a flag never spans missing records)."""
    out = []
    step = np.timedelta64(int(interval_min * 90), "s")          # 1.5 intervals
    t = index.values
    for a, b in runs(mask):
        cuts = [a] + [i for i in range(a + 1, b + 1) if t[i] - t[i - 1] > step]
        out += [(s, e - 1) for s, e in zip(cuts, cuts[1:] + [b + 1])]
    return out
