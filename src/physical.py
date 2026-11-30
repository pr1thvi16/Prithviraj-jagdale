"""Physical checks that need one station only: ranges, missing values, rain-bucket resolution, night-time irradiance."""
from __future__ import annotations
import numpy as np
import pandas as pd
from .config import Config, CHANNELS
from .flags import Finding
from .stats import runs, time_runs


def _std_pressure(z):
    return 1013.25 * (1 - z / 44330.77) ** 5.25588


def _emit(out, sid, ch, x, mask, issue, why, interval):
    m = np.asarray(mask, bool)
    for a, b in time_runs(m, x.index, interval):
        seg = x.iloc[a:b + 1]
        out.append(Finding(sid, ch, x.index[a], x.index[b], issue, "exclude",
                           f"{b - a + 1} sample(s) {why} (values {seg.min():g} to {seg.max():g})",
                           kind="range", confidence="high", evidence={"samples": b - a + 1, "min": float(seg.min()), "max": float(seg.max())},
                           window_samples=b - a + 1))


def check(sid, df: pd.DataFrame, station_row, cfg: Config, interval: int):
    out = []
    t = df["temp_c"]
    _emit(out, sid, "temp_c", t, ((t < cfg.temp_limits[0]) | (t > cfg.temp_limits[1])).fillna(False), "temperature outside physical range",
          f"are outside {cfg.temp_limits[0]:g} to {cfg.temp_limits[1]:g} C", interval)
    h = df["rh_pct"]
    _emit(out, sid, "rh_pct", h, ((h > cfg.rh_max) | (h < 0)).fillna(False), "humidity outside 0-100%", f"are outside 0 to {cfg.rh_max:g}%", interval)
    p = df["pressure_hpa"]
    z = station_row.get("elevation_m") if station_row is not None else np.nan
    if z is not None and not pd.isna(z):
        exp = _std_pressure(float(z))
        bad = (p - exp).abs() > cfg.pressure_window_hpa
        why = f"are more than {cfg.pressure_window_hpa:g} hPa from the {exp:.0f} hPa standard value at {z:.0f} m"
    else:
        bad = (p < cfg.pressure_abs_limits[0]) | (p > cfg.pressure_abs_limits[1])
        why = f"are outside {cfg.pressure_abs_limits[0]:g} to {cfg.pressure_abs_limits[1]:g} hPa"
    _emit(out, sid, "pressure_hpa", p, bad.fillna(False), "pressure implausible for the station elevation", why, interval)
    w = df["wind_kmh"]
    _emit(out, sid, "wind_kmh", w, ((w < 0) | (w > cfg.wind_max_kmh)).fillna(False), "wind speed outside physical range", f"are outside 0 to {cfg.wind_max_kmh:g} km/h", interval)
    wd = df["wind_dir_deg"]
    _emit(out, sid, "wind_dir_deg", wd, ((wd < 0) | (wd > 360)).fillna(False), "wind direction outside 0-360", "are outside 0 to 360 degrees", interval)
    r = df["rain_mm"]
    _emit(out, sid, "rain_mm", r, ((r < 0) | (r > cfg.rain_max_per_interval_mm)).fillna(False), "rain outside physical range",
          f"are outside 0 to {cfg.rain_max_per_interval_mm:g} mm per interval", interval)
    g = df["ghi_wm2"]
    _emit(out, sid, "ghi_wm2", g, ((g < 0) | (g > cfg.ghi_max)).fillna(False), "sunlight outside physical range", f"are outside 0 to {cfg.ghi_max:g} W/m2", interval)
    # runs of missing values (blank, unreadable or from a malformed row); all channels together become one flag
    blank = df[CHANNELS].isna()
    everything = blank.all(axis=1).values
    for name, m in [("all", everything)] + [(c, blank[c].values & ~everything) for c in CHANNELS]:
        for a, b in time_runs(m, df.index, interval):
            if b - a + 1 >= cfg.missing_run_min_samples:
                what = "any measurement" if name == "all" else f"{name} value"
                out.append(Finding(sid, name, df.index[a], df.index[b], "missing values", "exclude",
                                   f"{b - a + 1} consecutive row(s) have no readable {what}; leave empty, do not interpolate",
                                   kind="missing", confidence="high", window_samples=b - a + 1))
    return out


def rain_resolution(sid, df, cfg: Config, interval: int):
    """A tipping bucket reports whole tips; other values suggest processing or corruption, but not which amount is true."""
    r = df["rain_mm"].dropna()
    tips = r / cfg.rain_tip_mm
    odd = ((tips - tips.round()).abs() > 1e-6) & (r > 0)
    if not odd.any():
        return []
    wet = int((r > 0).sum())
    mk = lambda s, e, note, n: Finding(sid, "rain_mm", s, e, "rain values not whole bucket tips", "keep", note, kind="rain_tip",
                                       confidence="low", evidence={"samples": n}, alternative="a different gauge or rescaled data", window_samples=n)
    if odd.sum() > 0.5 * wet and odd.sum() > 10:
        i = r.index[odd]
        return [mk(i.min(), i.max(), f"{int(odd.sum())} of {wet} wet samples are not multiples of {cfg.rain_tip_mm:g} mm, so the gauge resolution differs from the stated one", int(odd.sum()))]
    full = odd.reindex(df.index, fill_value=False).values
    return [mk(df.index[a], df.index[b], f"{b - a + 1} sample(s) are not multiples of the {cfg.rain_tip_mm:g} mm bucket (first {df.rain_mm.iloc[a]:g} mm); kept because the true amount is unknown", b - a + 1)
            for a, b in time_runs(full, df.index, interval)]


def solar_elevation(times, lat, lon):
    """Approximate solar elevation in degrees (good to about a degree, enough to tell night from day)."""
    doy = times.dayofyear.values
    dec = np.radians(-23.44 * np.cos(2 * np.pi * (doy + 10) / 365))
    ha = np.radians((times.hour.values + times.minute.values / 60 + lon / 15 - 12) * 15)
    s = np.sin(np.radians(lat)) * np.sin(dec) + np.cos(np.radians(lat)) * np.cos(dec) * np.cos(ha)
    return np.degrees(np.arcsin(np.clip(s, -1, 1)))


def night_irradiance(sid, df, lat, lon, cfg: Config, interval: int):
    """Sunlight reported while the sun is well below the horizon. df must be on clock-corrected UTC."""
    if pd.isna(lat) or pd.isna(lon):
        return []
    mid = df.index - pd.Timedelta(minutes=interval / 2)
    night = solar_elevation(mid, float(lat), float(lon)) < cfg.ghi_night_elevation_deg
    g = df["ghi_wm2"]
    bad = night & (g > cfg.ghi_night_max).fillna(False).values
    if not bad.any():
        return []
    blocks = []                                                  # one block per night
    for t in df.index[bad]:
        if blocks and t - blocks[-1][-1] <= pd.Timedelta(hours=12):
            blocks[-1].append(t)
        else:
            blocks.append([t])
    groups = []                                                  # consecutive nights
    for b in blocks:
        if groups and b[0] - groups[-1][-1][-1] <= pd.Timedelta(hours=36):
            groups[-1].append(b)
        else:
            groups.append([b])
    out = []
    for grp in groups:
        persistent = len(grp) >= cfg.ghi_night_persistent_nights
        for chunk in ([sum(grp, [])] if persistent else grp):
            s, e = chunk[0], chunk[-1]
            v = g.loc[chunk]
            note = (f"{len(chunk)} night sample(s) read {v.min():g} to {v.max():g} W/m2 with the sun more than {-cfg.ghi_night_elevation_deg:g} degrees below the horizon"
                    + (f" on {len(grp)} consecutive nights, which points to a sensor offset that also affects the days in between" if persistent else ""))
            out.append(Finding(sid, "ghi_wm2", s, e, "sunlight reported at night", "exclude", note, kind="night_ghi",
                               confidence="high" if persistent else "medium", evidence={"samples": len(chunk), "max": float(v.max())},
                               alternative="artificial light near the sensor, or a logger clock or position error", window_samples=len(chunk)))
    return out
