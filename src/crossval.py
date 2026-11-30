"""Cross-validation: every check that compares a station with the others on a common time grid."""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from .config import Config, CHANNELS, UNIT_FACTORS
from .flags import Finding
from .stats import runs, best_split, segments_by_shift, robust_z

fmt = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- pressure level shifts
def _sea_level(P, elev):
    ok = [s for s in P.columns if not pd.isna(elev.get(s, np.nan))]
    return pd.DataFrame({s: P[s] / ((1 - float(elev[s]) / 44330.77) ** 5.25588) for s in ok})


def pressure_steps(sid, net, elev, cfg: Config, interval):
    out = []
    P = net.ch["pressure_hpa"]
    if P.shape[1] < cfg.min_network_stations or P[sid].notna().sum() < 4 * cfg.shift_min_segment_samples:
        return out
    anom = P - P.median()
    res = (anom[sid] - anom.drop(columns=sid).median(axis=1)).rolling(6, center=True, min_periods=3).median()
    segs = segments_by_shift(res.values, cfg.shift_min_segment_samples, cfg.pressure_min_step_hpa)
    if len(segs) < 2:
        return out
    SL = _sea_level(P, elev)
    have_sl = sid in SL.columns and SL.shape[1] >= cfg.min_network_stations
    spread = np.nan
    if have_sl:
        slres = SL[sid] - SL.drop(columns=sid).median(axis=1)
        offs = np.array([np.nanmedian(SL[o] - SL.drop(columns=o).median(axis=1)) for o in SL.columns if o != sid])
        spread = max(0.5, float(1.4826 * np.nanmedian(np.abs(offs - np.nanmedian(offs))))) if len(offs) else 1.0
        sl = [float(np.nanmedian(slres.values[a:b])) for a, b in segs]
    meds = [float(np.nanmedian(res.values[a:b])) for a, b in segs]
    if have_sl:
        trust, why = int(np.argmin(np.abs(sl))), "its sea-level-reduced pressure agrees best with the neighbours"
    else:
        trust, why = int(np.argmax([b - a for a, b in segs])), "it is the longest segment (no elevations to test against)"
    p_raw = P[sid]
    for k, (a, b) in enumerate(segs):
        if k == trust:
            continue
        step = meds[k] - meds[trust]
        if abs(step) < cfg.pressure_min_step_hpa:
            continue
        edge = a if k > trust else b
        lo, hi = max(1, edge - 6), min(len(p_raw) - 1, edge + 6)
        d1 = p_raw.diff().abs().iloc[lo:hi + 1]
        t_edge = d1.idxmax() if d1.notna().any() else res.index[min(edge, len(res) - 1)]
        if k > trust:
            s, e = t_edge, res.index[b - 1]
        else:
            s, e = res.index[a], t_edge - pd.Timedelta(minutes=interval)
        if e < s:
            continue
        ev = {"step_hpa": round(step, 2), "event_utc": s if k > trust else t_edge, "trusted_segment": f"{fmt(res.index[segs[trust][0]])} to {fmt(res.index[segs[trust][1] - 1])}", "trusted_because": why}
        if have_sl:
            ev.update({"trusted_sea_level_offset": round(sl[trust], 2), "other_sea_level_offset": round(sl[k], 2), "neighbour_spread": round(spread, 2)})
            strong = abs(sl[trust]) <= 2 * spread and abs(sl[k]) >= 4 * spread and abs(step) >= cfg.pressure_high_conf_step_hpa
            side_txt = f"after elevation reduction the trusted segment sits {sl[trust]:+.1f} hPa from the neighbours (their spread is {spread:.1f}) and this one {sl[k]:+.1f}"
        else:
            strong = False
            side_txt = "no elevations were available to test which side is right"
        out.append(Finding(
            sid, "pressure_hpa", s, e, "pressure level shifted", "correct",
            f"relative to the other stations pressure steps by {step:+.2f} hPa at {fmt(t_edge)}; {side_txt}; subtract {step:.2f} hPa from this segment",
            kind="pressure_step", confidence="high" if strong else "medium", correction={"type": "offset", "channel": "pressure_hpa", "value": round(-step, 2)},
            evidence=ev, alternative="the other side is the faulty one, or the new board also has a gain error (only a reference barometer can tell)", window_samples=int((e - s) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- wind scale
def wind_scale(sid, net, cfg: Config, interval):
    out = []
    W = net.ch["wind_kmh"]
    if W.shape[1] < cfg.min_network_stations or W[sid].notna().sum() < 3 * cfg.scale_min_segment_samples:
        return out
    ref = W.drop(columns=sid).median(axis=1)
    lr = np.log((W[sid] + 1.0) / (ref + 1.0))
    h = lr.rolling(36, center=True, min_periods=12).mean()
    segs = segments_by_shift(h.values, cfg.scale_min_segment_samples, cfg.scale_min_log_delta)
    if len(segs) < 2:
        return out
    ratios, corrs = [], []
    for a, b in segs:
        ww, rr = W[sid].values[a:b], ref.values[a:b]
        ok = ~np.isnan(ww) & ~np.isnan(rr)
        ratios.append(float(ww[ok].sum() / max(rr[ok].sum(), 1e-9)))
        corrs.append(float(pd.Series(ww[ok]).corr(pd.Series(rr[ok]))) if ok.sum() > 20 else np.nan)
    trust = int(np.argmin(np.abs(np.log(np.maximum(ratios, 1e-6)))))     # the segment that agrees best with the other stations
    for k, (a, b) in enumerate(segs):
        if k == trust:
            continue
        f = ratios[trust] / max(ratios[k], 1e-9)
        edge = a if k > trust else b
        lo, hi = max(0, edge - 72), min(len(lr), edge + 72)
        seg = lr.values[lo:hi]
        okm = ~np.isnan(seg)
        sp = best_split(seg[okm], 6)
        t_edge = lr.index[lo:hi][okm][sp[0]] if sp else lr.index[min(edge, len(lr) - 1)]
        if k > trust:
            s, e = t_edge, lr.index[b - 1]
        else:
            s, e = lr.index[a], t_edge - pd.Timedelta(minutes=interval)
        if e < s:
            continue
        snap, meaning = min(UNIT_FACTORS, key=lambda u: abs(math.log(f / u[0])))
        rel = abs(f / snap - 1)
        cdiff = abs(corrs[k] - corrs[trust]) if not (np.isnan(corrs[k]) or np.isnan(corrs[trust])) else 1.0
        unit_like = rel <= cfg.scale_unit_tolerance
        high = unit_like and cdiff <= cfg.scale_corr_tolerance
        ev = {"ratio_trusted": round(ratios[trust], 3), "ratio_changed": round(ratios[k], 3), "factor": round(f, 3), "nearest_unit_factor": round(snap, 4),
              "relative_error": round(rel, 3), "corr_trusted": None if np.isnan(corrs[trust]) else round(corrs[trust], 2), "corr_changed": None if np.isnan(corrs[k]) else round(corrs[k], 2),
              "event_utc": s if k > trust else t_edge}
        if unit_like:
            note = (f"wind averages {ratios[k]:.2f}x the network median here vs {ratios[trust]:.2f}x in the trusted segment (factor {f:.2f}, within {rel * 100:.0f}% of the {meaning} factor {snap:.3g}); "
                    f"correlation with the network is {corrs[trust]:.2f} before and {corrs[k]:.2f} after, so the shape is unchanged; multiply by {snap:.3g}")
            act, corr = "correct", {"type": "scale", "channel": "wind_kmh", "value": round(snap, 4)}
        else:
            note = f"wind averages {ratios[k]:.2f}x the network median vs {ratios[trust]:.2f}x in the trusted segment (factor {f:.2f}), which is not a recognised unit factor"
            act, corr = "exclude", None
        out.append(Finding(sid, "wind_kmh", s, e, "wind speed scale changed", act, note, kind="wind_scale", confidence="high" if high else "medium", correction=corr, evidence=ev,
                           alternative="a less sensitive replacement sensor (a gain error, not a unit change); only a handheld comparison can separate them",
                           window_samples=int((e - s) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- sunshine-linked temperature bias
def _fit_onset(y, min_pre=5):
    n = len(y)
    t = np.arange(n, dtype=float)
    best = None
    for t0 in range(min_pre, n - 4):
        pre = y[:t0]
        if np.isnan(pre).all():
            continue
        base = np.nanmedian(pre)
        x = np.clip(t - t0, 0, None)
        m = ~np.isnan(y) & (x > 0)
        if m.sum() < 4:
            continue
        slope = ((y[m] - base) * x[m]).sum() / (x[m] ** 2).sum()
        pred = np.where(x > 0, base + slope * x, base)
        sse = np.nansum((y - pred) ** 2)
        if best is None or sse < best[3]:
            best = (t0, base, slope, sse)
    return best


def radiation_bias(sid, net, cfg: Config, interval):
    out = []
    T, G = net.ch["temp_c"], net.ch["ghi_wm2"]
    if T.shape[1] < cfg.min_network_stations:
        return out

    A = T - T.median()

    def kday(s_):
        rr = A[s_] - A.drop(columns=s_).median(axis=1)
        rn = rr[G[s_] < 5].median()
        g = G[s_] / 1000.0
        m = (G[s_] > 100) & rr.notna()
        key = rr[m].index.normalize()
        num = ((rr - rn) * g)[m].groupby(key).sum()
        den = (g * g)[m].groupby(key).sum()
        return num / den

    R = pd.DataFrame({s_: kday(s_) for s_ in T.columns})
    mine = R[sid] - R.drop(columns=sid).median(axis=1)
    y = mine.values
    if len(y) < 14 or np.isnan(y).sum() > len(y) * 0.5:
        return out
    fit = _fit_onset(y)
    flat = np.nansum((y - np.nanmedian(y)) ** 2)
    if fit is None or flat == 0:
        return out
    t0, base, slope, sse = fit
    final = base + slope * (len(y) - 1 - t0)
    noise = np.nanstd(y[:t0]) + 0.3
    if final - base < cfg.bias_min_effect_c_per_kwm2 or final - base < 2 * noise or sse > cfg.bias_max_sse_ratio * flat:
        return out
    fitted = mine.index[t0]
    # Start excluding where the error is persistently detectable, not where a fitted ramp first leaves zero.
    w = cfg.bias_onset_window_days
    early = mine.iloc[:max(7, len(mine) // 3)].dropna()
    level = float(early.median())
    sigma = 1.4826 * float((early - level).abs().median())
    margin = max(cfg.bias_onset_floor_c, 1.2533 * sigma / math.sqrt(w))
    smooth = mine.rolling(w, center=True, min_periods=(w + 1) // 2).median()
    below = np.where(~(smooth > level + margin).values)[0]
    k0 = (below[-1] + 1) if len(below) else 0
    if k0 >= len(mine) - 2:
        return out
    s = mine.index[k0]
    uncertain_from = min(fitted, s)
    end = T[sid].dropna().index.max()
    post = pd.DataFrame({"r": (T[sid] - T.drop(columns=sid).median(axis=1))[s:], "g": G[sid][s:]}).dropna()
    post = post[post.g > 0]
    k = float(np.polyfit(post.g / 1000, post.r, 1)[0]) if len(post) > 50 else float("nan")
    # trend of the same metric on the other stations, so the reader can see this one is the outlier
    trend = {}
    for o in R.columns:
        m = (R[o] - R.drop(columns=o).median(axis=1)).values
        ok = ~np.isnan(m)
        trend[o] = float(np.polyfit(np.arange(len(m))[ok], m[ok], 1)[0]) if ok.sum() > 5 else np.nan
    others = [v for kk, v in trend.items() if kk != sid and not np.isnan(v)]
    out.append(Finding(
        sid, "temp_c", s, end, "daytime warm bias (sun-linked)", "exclude",
        f"error per 1000 W/m2 of sunshine against the other stations climbs from about {level:.1f} to {final:.1f} C by the last day (trend {slope:.2f} C/day vs at most {max(abs(v) for v in others):.2f} elsewhere), "
        f"so daytime temperatures read too warm; the {w}-day median stays above the early level from {fmt(s)[:10]}, but the true onset is uncertain (a ramp fit suggests {fmt(fitted)[:10]})",
        kind="radiation_bias", confidence="medium",
        evidence={"persistent_from": fmt(s), "fitted_onset": fmt(fitted), "early_level": round(level, 2), "margin": round(margin, 2), "final": round(final, 2), "slope_per_day": round(slope, 3), "c_per_kwm2": None if np.isnan(k) else round(k, 2),
                  "other_station_trend_max_abs": round(max(abs(v) for v in others), 3), "sse_ratio": round(sse / flat, 2), "event_utc": s},
        alternative="a real warm microclimate that developed at the site, or an unrelated drift",
        window_samples=int((end - s) / pd.Timedelta(minutes=interval)) + 1))
    if s - uncertain_from >= pd.Timedelta(days=1):
        e = s - pd.Timedelta(minutes=interval)
        out.append(Finding(
            sid, "temp_c", uncertain_from, e, "possible early stage of warm bias", "keep",
            f"a ramp fit places the start of the sun-linked drift as early as {fmt(uncertain_from)[:10]}, but the error before {fmt(s)[:10]} is not distinguishable from day-to-day scatter, so the data are kept",
            kind="bias_uncertain", confidence="low", alternative="the bias had already started and these days are slightly warm",
            window_samples=int((e - uncertain_from) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- blocked rain gauge
def rain_clog(sid, net, cfg: Config, interval):
    out = []
    R = net.ch["rain_mm"]
    if R.shape[1] < cfg.min_network_stations:
        return out
    oth = R.drop(columns=sid)
    omax = float(np.nanmax(oth.values)) if oth.notna().any().any() else 0.0
    thr = max(cfg.clog_dump_floor_mm, cfg.clog_dump_factor * omax)
    x = R[sid]
    for a, b in runs((x > thr).fillna(False).values):
        ds, de = x.index[a], x.index[b]
        dump = float(x.iloc[a:b + 1].sum())
        before = x[:ds - pd.Timedelta(minutes=interval)]
        pos = before[before > 0]
        last = pos.index[-1] if len(pos) else x.index[0]
        win = slice(last + pd.Timedelta(minutes=interval), ds - pd.Timedelta(minutes=interval))
        wet = (oth[win] > 0).sum(axis=1).rolling(6, min_periods=1).sum()
        first = wet[wet >= 6].index
        s = first[0] if len(first) else last
        tot = oth[win].sum()
        net_total = float(tot.median()) if len(tot) else 0.0
        mine_total = float(x[win].sum())
        out.append(Finding(
            sid, "rain_mm", s, de, "rain gauge blocked, then dumped", "exclude",
            f"reads {mine_total:.1f} mm from {fmt(s)} while 3+ neighbours record rain (median {net_total:.0f} mm over the stretch), then {dump:.1f} mm arrives in {b - a + 1} samples "
            f"(neighbour maximum is {omax:.1f} mm per sample); timing is lost but the window total is roughly right; the blockage may have started as early as {fmt(last)}",
            kind="rain_clog", confidence="high" if (dump >= 0.5 * net_total and net_total > 5) else "medium",
            evidence={"dump_mm": round(dump, 1), "dump_start": fmt(ds), "last_rain_before": fmt(last), "own_total_mm": round(mine_total, 1), "neighbour_median_total_mm": round(net_total, 1), "event_utc": ds},
            alternative="the storm genuinely missed this site (ruled out when most neighbours were wet)", window_samples=int((de - s) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- sunlight sensor obstruction
def sunlight_dark(sid, net, cfg: Config, interval):
    out = []
    G = net.ch["ghi_wm2"]
    if G.shape[1] < cfg.min_network_stations:
        return out
    ref = G.drop(columns=sid).median(axis=1)
    dark = ((G[sid] < cfg.ghi_dark_ratio * ref) & (ref > 300)).fillna(False).values
    for a, b in runs(dark):
        if b - a + 1 >= cfg.ghi_dark_min_samples:
            s, e = G.index[a], G.index[b]
            out.append(Finding(sid, "ghi_wm2", s, e, "sunlight sensor dark while neighbours are bright", "exclude",
                               f"{b - a + 1} samples read under {cfg.ghi_dark_ratio * 100:.0f}% of the network median (median {ref.iloc[a:b + 1].median():.0f} W/m2) during daylight",
                               kind="ghi_dark", confidence="medium", alternative="a local shadow or cloud (ruled out when it lasts hours)", window_samples=b - a + 1))
    dm = G.resample("D").max()
    rf = dm.drop(columns=sid).median(axis=1)
    ratio = dm[sid] / rf
    bad = ((ratio < cfg.ghi_daily_ratio) & (rf > 300)).fillna(False).values
    for a, b in runs(bad):
        if b - a + 1 >= cfg.ghi_daily_min_days:
            s, e = dm.index[a], dm.index[b] + pd.Timedelta(days=1, minutes=-interval)
            out.append(Finding(sid, "ghi_wm2", s, e, "sunlight sensor reads far below neighbours", "exclude",
                               f"daily peak sunlight is {ratio.iloc[a:b + 1].mean() * 100:.0f}% of the network median for {b - a + 1} days; likely covered or shaded",
                               kind="ghi_low", confidence="medium", window_samples=int((e - s) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- real but extreme
def extremes(sid, net, cfg: Config):
    """This station's most extreme value of a channel, when most neighbours were at an extreme of their own range within 3 h."""
    out = []
    for c, mode in (("temp_c", "min"), ("pressure_hpa", "min"), ("wind_kmh", "max"), ("rain_mm", "max")):
        X = net.ch[c]
        if c == "rain_mm":
            X = X.rolling(36, min_periods=30).sum()
        x = X[sid]
        if x.notna().sum() < 500 or X.shape[1] < cfg.min_network_stations:
            continue
        t = x.idxmin() if mode == "min" else x.idxmax()
        z = (x - x.median()) / (x.std() + 1e-9) if c == "rain_mm" else pd.Series(robust_z(x.values), index=x.index)
        zt = float(z.loc[t])
        if abs(zt) < cfg.keep_min_z:
            continue
        w = slice(t - pd.Timedelta(hours=3), t + pd.Timedelta(hours=3))
        conf = n = 0
        for o in X.columns:
            if o == sid or X[o].notna().sum() < 500:
                continue
            n += 1
            thr = X[o].quantile(0.05 if mode == "min" else 0.95)
            seg = X[o][w]
            if ((seg <= thr).any() if mode == "min" else (seg >= thr).any()):
                conf += 1
        if n and conf / n >= cfg.keep_neighbour_share:
            v = float(net.ch[c][sid].loc[t]) if c != "rain_mm" else float(x.loc[t])
            what = "6-hour rain total" if c == "rain_mm" else c
            out.append((abs(zt), Finding(sid, c, t - pd.Timedelta(hours=3), t + pd.Timedelta(hours=3), "extreme but real", "keep",
                                         f"{what} reaches {v:g} here, far outside this station's usual range, but {conf} of {n} neighbours are also at an extreme of their own range within 3 h (weather, not a fault)",
                                         kind="extreme", confidence="high" if conf / n >= 0.75 else "medium", evidence={"z": round(zt, 2), "neighbours_confirming": conf, "neighbours": n},
                                         alternative="a fault that happens to coincide with weather (unlikely when most neighbours agree)")))
    return out


# ---------------------------------------------------------------- solar-noon clock cross-check
def _noon_minutes(lon, doy):
    B = 2 * math.pi * (doy - 81) / 364
    eot = 9.87 * math.sin(2 * B) - 7.53 * math.cos(B) - 1.5 * math.sin(B)
    return 720 - 4 * lon - eot


def solar_noon_deviation(df, lon):
    """Median minutes between the sunlight-weighted centroid of clear days and astronomical solar noon at this longitude."""
    if lon is None or pd.isna(lon):
        return None
    G = df["ghi_wm2"].dropna()
    dev = []
    for day, g in G.groupby(G.index.normalize()):
        if len(g) < 120 or g.max() < 600:
            continue
        m = np.asarray(g.index.hour * 60 + g.index.minute - 5, float)
        w = g.values.astype(float)
        k = w > 0.5 * w.max()
        dev.append((m[k] * w[k]).sum() / w[k].sum() - _noon_minutes(lon, day.dayofyear))
    return float(np.median(dev)) if len(dev) >= 5 else None


# ---------------------------------------------------------------- gauge silent while neighbours are wet (no dump)
def rain_silent(sid, net, cfg: Config, interval):
    R = net.ch["rain_mm"]
    if R.shape[1] < cfg.min_network_stations:
        return []
    x, oth = R[sid], R.drop(columns=sid)
    out = []
    for a, b in runs((x == 0).values):
        s, e = x.index[a], x.index[b]
        part = oth.iloc[a:b + 1]
        total = float(part.sum().median())
        wet = int(((part > 0).sum(axis=1) >= max(3, part.shape[1] // 2)).sum())
        if total < cfg.silent_min_neighbour_mm or wet < cfg.silent_min_wet_samples:
            continue
        when = part.index[(part > 0).sum(axis=1) >= max(3, part.shape[1] // 2)]
        s, e = when.min(), when.max()
        out.append(Finding(sid, "rain_mm", s, e, "no rain recorded while neighbours are wet", "exclude",
                           f"reads 0 mm while most neighbours record rain in {wet} samples (neighbour median total {total:.0f} mm over the dry stretch)",
                           kind="rain_silent", confidence="medium", evidence={"neighbour_median_total_mm": round(total, 1), "wet_samples": wet},
                           alternative="rain that genuinely missed this site", window_samples=int((e - s) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- wind-direction consistency
def vane_shift(sid, net, cfg: Config, interval):
    """A sustained change in this vane's direction relative to the other stations. Site effects cannot be ruled out."""
    D, W = net.ch["wind_dir_deg"], net.ch["wind_kmh"]
    if D.shape[1] < cfg.min_network_stations:
        return []
    rad = np.radians(D.where(W >= cfg.vane_min_wind_kmh))
    z = np.exp(1j * rad.values)
    cols = list(D.columns)
    i = cols.index(sid)
    others = np.delete(z, i, axis=1)
    n = np.sum(~np.isnan(others), axis=1)
    ref = np.nansum(others, axis=1) / np.maximum(n, 1)
    ok = (n >= 3) & (np.abs(ref) > 0.7) & ~np.isnan(z[:, i])
    diff = pd.Series(np.where(ok, z[:, i] * np.conj(ref / np.maximum(np.abs(ref), 1e-9)), np.nan + 0j), index=D.index)
    day = diff.index.normalize()
    re_, im_ = pd.Series(diff.values.real, diff.index).groupby(day), pd.Series(diff.values.imag, diff.index).groupby(day)
    m = (re_.mean() + 1j * im_.mean())
    m = m[(re_.count() >= 18) & (np.abs(m) > 0.6)]
    if len(m) < 3 * cfg.vane_min_days:
        return []
    usual = np.angle(m.sum())
    dev = pd.Series(np.degrees(np.angle(m.values * np.exp(-1j * usual))), index=m.index)
    out = []
    for a, b in runs((dev.abs() >= cfg.vane_min_shift_deg).values):
        if b - a + 1 < cfg.vane_min_days:
            continue
        s, e = dev.index[a], dev.index[b] + pd.Timedelta(days=1, minutes=-interval)
        shift = float(dev.iloc[a:b + 1].median())
        out.append(Finding(sid, "wind_dir_deg", s, e, "wind direction shifted against neighbours", "keep",
                           f"daily mean direction differs from this station's usual offset to the network by {shift:+.0f} degrees for {b - a + 1} usable days; kept because local terrain can do this",
                           kind="vane_shift", confidence="low", evidence={"shift_deg": round(shift, 1), "days": b - a + 1},
                           alternative="the vane was rotated or slipped on its mast", window_samples=int((e - s) / pd.Timedelta(minutes=interval)) + 1))
    return out


# ---------------------------------------------------------------- abrupt changes and contextual outliers
def abrupt_changes(sid, net, cfg: Config, interval):
    """A large one-interval jump that the other stations do not share and that does not immediately reverse."""
    out = []
    for c, thr in cfg.abrupt_thresholds.items():
        X = net.ch[c]
        if X.shape[1] < cfg.min_network_stations:
            continue
        d = X.diff()
        own, ref = d[sid], d.drop(columns=sid).median(axis=1)
        hit = ((own.abs() >= thr) & ((own - ref).abs() >= thr)).fillna(False)
        for t in own.index[hit]:
            out.append(Finding(sid, c, t, t, "abrupt change not seen elsewhere", "keep",
                               f"{c} jumps by {own.loc[t]:+.1f} in one interval while the network median moves {ref.loc[t]:+.1f}; kept because one jump does not show which side is wrong",
                               kind="abrupt", confidence="low", evidence={"jump": round(float(own.loc[t]), 2)}, alternative="a sensor or wiring disturbance", window_samples=1))
    return out


def contextual_outliers(sid, net, cfg: Config, interval):
    """Values far from the neighbours after removing this station's usual offset for that hour of day."""
    out = []
    for c, thr in cfg.outlier_thresholds.items():
        X = net.ch[c]
        if X.shape[1] < cfg.min_network_stations or X[sid].notna().sum() < 500:
            continue
        A = X - X.median()               # each station about its own level, so a missing neighbour cannot shift the reference
        res = A[sid] - A.drop(columns=sid).median(axis=1)
        res = res - res.groupby(res.index.hour).transform("median")
        z = pd.Series(robust_z(res.values), index=res.index)
        bad = ((res.abs() >= thr) & (z.abs() >= cfg.outlier_min_z)).fillna(False).values
        merged = []
        for a, b in runs(bad):
            if merged and a - merged[-1][1] <= 36:       # up to 36 samples apart: one episode
                merged[-1][1] = b
            else:
                merged.append([a, b])
        for a, b in merged:
            if b - a + 1 < cfg.outlier_min_samples:
                continue                  # one or two odd samples are ordinary noise (large spikes are caught separately)
            seg = res.iloc[a:b + 1]
            peak = float(seg.loc[seg.abs().idxmax()])
            out.append(Finding(sid, c, res.index[a], res.index[b], "unusual against neighbours", "keep",
                               f"{c} departs from its usual relation to the network by up to {peak:+.1f} for {b - a + 1} sample(s); no specific fault pattern, so the data are kept",
                               kind="outlier", confidence="low", evidence={"peak_residual": round(peak, 2), "samples": b - a + 1},
                               alternative="a developing sensor fault, or a genuine local event", window_samples=b - a + 1))
    return out
