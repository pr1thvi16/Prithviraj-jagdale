"""Temporal diagnostics: unreadable and off-grid stamps, logger-clock offset (from GPS), backward steps, gaps, duplicates."""
from __future__ import annotations
import numpy as np
import pandas as pd
from .config import Config, CHANNELS
from .flags import Finding
from .gps import GpsLog
from .stats import runs

fmt = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d %H:%M")


def _deglitch(o, min_run):
    """Replace short runs of a different offset with the surrounding long run (a single bad fix is not a clock change)."""
    cuts = np.r_[0, np.where(np.diff(o) != 0)[0] + 1, len(o)]
    spans = list(zip(cuts[:-1], cuts[1:]))
    long = [(a, b) for a, b in spans if b - a >= min_run]
    if not long:
        return o
    out = o.copy()
    for a, b in spans:
        if b - a < min_run:
            before = [x for x in long if x[1] <= a]
            out[a:b] = o[(before[-1] if before else long[0])[0]]
    return out


def row_offsets(t: pd.Series, gl: GpsLog | None, interval: int, cfg: Config):
    """Clock offset in minutes (logger minus true UTC) for every data row.

    Data rows and GPS fixes are both split into monotonic runs in file order, so a clock that steps back
    (overlapping stamps) is handled; run k of the data is paired with run k of the GPS log. Inside a run the
    offset follows the latest valid fix, with each change moved to the nearest discontinuity in the data."""
    n = len(t)
    off = np.zeros(n)
    if gl is None:
        return off, False, 0
    r = gl.valid_rmc
    if len(r) < cfg.clock_min_fixes:
        return off, False, 0
    tv = t.values
    drun = np.cumsum(np.r_[True, tv[1:] < tv[:-1]]) - 1
    gts = r.ts.values
    grun = np.cumsum(np.r_[True, gts[1:] < gts[:-1]]) - 1
    same = drun.max() == grun.max()
    for k in range(drun.max() + 1):
        rows = np.where(drun == k)[0]
        sel = r[grun == k] if same else r[(r.ts >= t.iloc[rows[0]]) & (r.ts <= t.iloc[rows[-1]])]
        if len(sel) == 0:
            continue
        o = sel.off_min.values.astype(float).copy()
        o[np.abs(o) < cfg.clock_tolerance_min] = 0
        o = _deglitch(o, cfg.clock_min_run_fixes)
        st = sel.ts.values
        rt = tv[rows]
        pos = np.clip(np.searchsorted(st, rt, side="right") - 1, 0, len(st) - 1)
        row_off = o[pos].copy()
        mins = rt.astype("datetime64[m]").astype(np.int64)
        dt = np.diff(mins, prepend=mins[0])
        for j in range(1, len(o)):
            if o[j] != o[j - 1]:
                win = (rt > st[j - 1]) & (rt <= st[j])
                inside = np.where(win & (dt != interval))[0]
                if len(inside):
                    b = inside[0]
                    idx = np.arange(len(rt))
                    row_off[win & (idx < b)] = o[j - 1]
                    row_off[win & (idx >= b)] = o[j]
        off[rows] = row_off
    return off, True, len(r)


def validate_and_correct(sid, d: pd.DataFrame, gl: GpsLog | None, interval: int, cfg: Config):
    """Returns (frame with corrected time column 'tc', findings, info). The input frame is not modified."""
    findings, info = [], {}
    d = d.copy()
    bad_ts = d["_ts_missing"].values
    if bad_ts.any():
        good = d[~bad_ts]
        for a, b in runs(bad_ts):
            prev = d.t.iloc[:a].dropna()
            nxt = d.t.iloc[b + 1:].dropna()
            s = (prev.iloc[-1] + pd.Timedelta(minutes=interval)) if len(prev) else good.t.min()
            e = (nxt.iloc[0] - pd.Timedelta(minutes=interval)) if len(nxt) else good.t.max()
            findings.append(Finding(sid, "all", s, max(e, s), "unparseable timestamp", "exclude",
                                    f"{b - a + 1} row(s) at file rows {int(d.file_row.iloc[a])}-{int(d.file_row.iloc[b])} have a timestamp that cannot be read",
                                    kind="timestamp", confidence="high"))
        d = good.reset_index(drop=True)
    off, used_gps, nfix = row_offsets(d.t, gl, interval, cfg)
    d["off"] = off
    shifted = off % interval != 0
    tc = d.t - pd.to_timedelta(off, unit="m")
    d["tc"] = tc.dt.round(f"{interval}min").where(shifted | (off != 0), tc)
    info["clock_offsets_min"] = sorted({int(x) for x in np.unique(off)})
    # clock offset findings
    for a, b in runs(off != 0):
        seg = off[a:b + 1]
        cuts = np.where(np.diff(seg) != 0)[0] + 1
        for s0, s1 in zip(np.r_[0, cuts], np.r_[cuts, len(seg)]):
            o = float(seg[s0])
            if o == 0:
                continue
            ra, rb = a + int(s0), a + int(s1) - 1
            ts, te = d.tc.iloc[ra], d.tc.iloc[rb]
            v = gl.valid_rmc
            n_agree = int((v.off_min == o).sum())
            span = v[(v.ts >= d.t.iloc[ra]) & (v.ts <= d.t.iloc[rb])]
            other = int(((span.off_min != o) & (span.off_min.abs() >= cfg.clock_tolerance_min)).sum())
            n_other = 0 if other <= 0.02 * max(len(span), 1) else other
            direction = "behind" if o < 0 else "ahead of"
            hrs = abs(o) / 60
            conf = "high" if n_agree >= cfg.clock_min_fixes and n_other == 0 else "medium"
            findings.append(Finding(
                sid, "all", ts, te, "logger clock wrong", "correct",
                f"GPS RMC time says the logger clock is {hrs:.2f} h {direction} UTC on {n_agree} valid fixes (logger stamps {fmt(d.t.iloc[ra])} to {fmt(d.t.iloc[rb])}); "
                f"{'add' if o < 0 else 'subtract'} {hrs:.2f} h to timestamp_utc; times here are corrected UTC",
                kind="clock", confidence=conf, correction={"type": "timestamp_shift_min", "value": -o},
                evidence={"offset_min": o, "agreeing_fixes": n_agree, "event_utc": ts, "first_logger_stamp": fmt(d.t.iloc[ra])},
                alternative="the logger may now be showing local time instead of UTC (cannot be verified from the data)"))
    if not used_gps:
        bj = np.where(np.diff(d.t.values) < np.timedelta64(0, "ns"))[0]
        for i in bj:
            findings.append(Finding(sid, "all", d.t.iloc[i + 1], d.t.iloc[-1], "clock stepped back (no usable GPS to size it)", "exclude",
                                    f"timestamps go backwards from {fmt(d.t.iloc[i])} to {fmt(d.t.iloc[i + 1])} and there are too few valid GPS fixes to measure the offset",
                                    kind="clock_unsized", confidence="medium"))
    # off-grid stamps (only where no clock offset explains them)
    on = (d.t.dt.minute % interval != 0) | (d.t.dt.second != 0)
    og = on.values & (off == 0)
    for a, b in runs(og):
        findings.append(Finding(sid, "all", d.tc.iloc[a], d.tc.iloc[b], "timestamps off the logging grid", "exclude",
                                f"{b - a + 1} row(s) are not on the {interval}-minute grid (first {fmt(d.t.iloc[a])})", kind="offgrid", confidence="medium"))
    info["backward_steps"] = int((np.diff(d.t.values) < np.timedelta64(0, "ns")).sum())
    return d, findings, info


def dedupe_and_gaps(sid, d: pd.DataFrame, interval: int):
    """d has column 'tc'. Returns (frame indexed by unique tc, findings, info). First copy of a repeated stamp is kept."""
    findings = []
    dup = d.duplicated("tc", keep="first").values
    n_dup = int(dup.sum())
    for a, b in runs(dup):
        cur = d.iloc[a:b + 1]
        first = d[~dup].set_index("tc")
        keys = [t for t in cur.tc if t in first.index]
        if keys:
            m = first.loc[keys, CHANNELS].values.astype(float)
            c = cur[cur.tc.isin(keys)][CHANNELS].values.astype(float)
            same = m.shape == c.shape and bool(np.allclose(m, c, equal_nan=True))
        else:
            same = False
        if same:
            action, conf = "correct", "high"
            note = (f"{len(cur)} row(s) at file rows {int(cur.file_row.iloc[0])}-{int(cur.file_row.iloc[-1])} are exact repeats of rows already logged; "
                    "remove only the repeated rows and keep the first copy, whose values remain usable")
            corr = {"type": "drop_repeated_rows", "file_rows": [int(cur.file_row.iloc[0]), int(cur.file_row.iloc[-1])]}
        else:
            action, conf, corr = "exclude", "medium", None
            note = (f"{len(cur)} row(s) at file rows {int(cur.file_row.iloc[0])}-{int(cur.file_row.iloc[-1])} reuse timestamps already logged with different values; "
                    "which copy is right cannot be told, so exclude both for this period")
        findings.append(Finding(
            sid, "all", cur.tc.min(), cur.tc.max(), "repeated rows" if same else "conflicting duplicate timestamps", action, note,
            kind="duplicate", confidence=conf, correction=corr, evidence={"rows": len(cur), "identical": same},
            alternative="" if same else "a clock step that was not detected"))
    d = d[~dup].sort_values("tc").set_index("tc")
    gap_min = np.diff(d.index.values).astype("timedelta64[m]").astype(int)
    n_missing = 0
    for i in np.where(gap_min > 1.5 * interval)[0]:
        s = d.index[i] + pd.Timedelta(minutes=interval)
        e = d.index[i + 1] - pd.Timedelta(minutes=interval)
        miss = int((gap_min[i] - interval) / interval)
        n_missing += miss
        findings.append(Finding(
            sid, "all", s, e, "gap in records", "exclude",
            f"no records for {(gap_min[i] - interval) / 60:.1f} h ({miss} samples) between {fmt(d.index[i])} and {fmt(d.index[i + 1])}; leave empty, do not interpolate",
            kind="gap", confidence="high", evidence={"missing_samples": miss}))
    info = {"unique_stamps": int(len(d)), "duplicate_rows": n_dup, "missing_stamps_inside_span": n_missing}
    return d, findings, info
