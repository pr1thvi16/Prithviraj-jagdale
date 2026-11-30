"""Sensor diagnostics: isolated spikes, values frozen at one number, humidity pinned at saturation."""
from __future__ import annotations
import numpy as np
import pandas as pd
from .config import Config
from .flags import Finding
from .stats import runs

fmt = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- isolated spikes
def spikes(sid, df, cfg: Config, sentinels):
    out = []
    for c, thr in cfg.spike_thresholds.items():
        x = df[c]
        med = x.rolling(7, center=True, min_periods=3).median()
        bad = ((x - med).abs() > thr).fillna(False).values
        for a, b in runs(bad):
            if b - a + 1 > cfg.spike_max_len:
                continue
            for i in range(a, b + 1):
                v = x.iloc[i]
                code = " (a common sensor error code)" if v in sentinels.get(c, ()) else ""
                out.append(Finding(sid, c, x.index[i], x.index[i], "isolated spike", "exclude",
                                   f"{v:g} where the neighbouring samples are about {med.iloc[i]:.1f}{code}; the series is back to normal at the next sample",
                                   kind="spike", confidence="high" if code else "medium", evidence={"value": float(v), "neighbour_median": round(float(med.iloc[i]), 2)},
                                   alternative="a real brief excursion (very unlikely at this size and duration)", window_samples=1))
    return out


# ---------------------------------------------------------------- flatlines
def flatlines(sid, df: pd.DataFrame, net, cfg: Config):
    """df: this station's cleaned series. net: Network with all stations (unmasked), used only for comparison."""
    out = []
    for c, minrun in cfg.stuck_min_samples.items():
        x = df[c]
        grp = (x != x.shift()).cumsum()
        for _, g in x.groupby(grp):
            if len(g) < minrun or g.isna().any():
                continue
            if c == "wind_kmh" and g.iloc[0] == 0:
                continue                       # calm is legitimately a long run of zeros
            s, e = g.index[0], g.index[-1]
            if c == "wind_dir_deg" and not df["wind_kmh"].loc[s:e].median() >= 2.0:
                continue                       # a vane legitimately stays put in calm air
            moved, nn = 0.0, 0
            if len(net.stations) >= cfg.min_network_stations and c in ("temp_c", "pressure_hpa", "wind_kmh"):
                oth = net.others_median(c, sid).loc[s:e].dropna()
                nn = len(oth)
                moved = float(oth.max() - oth.min()) if nn else 0.0
                floor = {"temp_c": 0.5, "pressure_hpa": 0.5, "wind_kmh": 1.0}[c]
                if nn and moved < floor:
                    continue                   # neighbours are flat too: not enough evidence of a fault
            out.append(Finding(
                sid, c, s, e, "sensor stuck at one value", "exclude",
                f"{c} reads exactly {g.iloc[0]:g} for {len(g)} samples ({len(g) / 6:.0f} h) while the other stations moved by {moved:.1f}; a real value does not stay this constant",
                kind="stuck", confidence="high" if moved >= 2 or c == "wind_dir_deg" else "medium",
                evidence={"value": float(g.iloc[0]), "samples": len(g), "neighbour_range": round(moved, 2)},
                alternative="a genuinely calm, stable period (ruled out by the neighbours' movement)", window_samples=len(g)))
    rh = df["rh_pct"]
    for a, b in runs((rh >= cfg.rh_pinned_level).values):
        if b - a + 1 < cfg.rh_pinned_min_samples:
            continue
        s, e = rh.index[a], rh.index[b]
        seg = rh.iloc[a:b + 1]
        over = int((seg > 100).sum())
        share, corr = np.nan, np.nan
        if len(net.stations) >= cfg.min_network_stations:
            oth = net.ch["rh_pct"].drop(columns=sid).loc[s:e]
            share = float((oth >= 95).mean().mean())
            ref = oth.median(axis=1)
            with np.errstate(all="ignore"):
                corr = float(seg.corr(ref)) if len(seg) > 10 else np.nan
        fog = (not np.isnan(share)) and share >= cfg.rh_neighbour_saturation_share and over <= 5
        if fog:
            continue                            # the neighbours are saturated too: a real fog or rain event
        out.append(Finding(
            sid, "rh_pct", s, e, "humidity pinned at saturation", "exclude",
            f"RH stays at {seg.min():g}-{seg.max():g}% for {len(seg)} samples ({len(seg) / 6:.0f} h) with {over} reading(s) above 100% while the other stations are saturated only "
            f"{(0 if np.isnan(share) else share) * 100:.0f}% of the time and correlate {corr:+.2f} with this one",
            kind="rh_pinned", confidence="high" if (over > 5 or (not np.isnan(share) and share < 0.1)) else "medium",
            evidence={"samples": len(seg), "above_100": over, "neighbour_saturated_share": None if np.isnan(share) else round(share, 3), "corr_with_network": None if np.isnan(corr) else round(corr, 2)},
            alternative="local fog or dew (ruled out when neighbours are not saturated and daytime sunshine is present)", window_samples=len(seg)))
    return out
