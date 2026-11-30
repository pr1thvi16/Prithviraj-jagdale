"""Synthetic data pack in the Ridgeline format, with known injected faults.

Different station ids (N1..N7), different dates and a different fault mix from the supplied pack, so the checker
cannot succeed by memorising anything about it. N7 is deliberately clean (false-alarm control).
Ground truth is returned as a list of dicts (station, kind, start, end) in true UTC."""
from __future__ import annotations
import math
import os
import numpy as np
import pandas as pd

START = pd.Timestamp("2025-05-10 00:00")
DAYS = 21
N = DAYS * 144
STATIONS = {  # id: (name, lat, lon, elevation)
    "N1": ("Hill Hut", 39.90, -105.50, 2600), "N2": ("Mesa School", 40.03, -105.23, 1650), "N3": ("River Library", 40.17, -105.14, 1520),
    "N4": ("Orchard", 39.75, -105.00, 1760), "N5": ("Rec Centre", 39.60, -104.90, 1640), "N6": ("Fire Station", 39.40, -104.95, 1890),
    "N7": ("Clean Farm", 40.55, -105.02, 1530),
}


def _ar1(rs, n, phi, sigma):
    x = np.zeros(n)
    e = rs.normal(0, sigma, n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


def nmea(body):
    x = 0
    for c in body:
        x ^= ord(c)
    return f"${body}*{x:02X}"


def _dm(v, pos, neg):
    h = pos if v >= 0 else neg
    v = abs(v)
    d = int(v)
    return f"{d:02d}{(v - d) * 60:07.4f}" if pos == "N" else f"{d:03d}{(v - d) * 60:07.4f}", h


def make_pack(root, seed=11):
    rs = np.random.RandomState(seed)
    os.makedirs(os.path.join(root, "data"), exist_ok=True)
    os.makedirs(os.path.join(root, "gps"), exist_ok=True)
    t = pd.date_range(START, periods=N, freq="10min")
    td = np.arange(N) / 144.0
    cloud = np.clip(0.78 + 0.22 * _ar1(rs, N, 0.995, 0.03) * 4, 0.35, 1.0)
    syn_p = 6 * np.sin(2 * np.pi * td / 6.5) + _ar1(rs, N, 0.999, 0.05)
    syn_t = 2.5 * _ar1(rs, N, 0.998, 0.08)
    syn_rh = 6 * _ar1(rs, N, 0.997, 0.1)
    sh_w = np.abs(_ar1(rs, N, 0.99, 0.35)) + 0.5
    syn_dir = 40 * _ar1(rs, N, 0.995, 0.06)
    storm = ((td > 8.1) & (td < 8.6)) | ((td > 11.3) & (td < 11.9)) | ((td > 12.6) & (td < 12.8))
    fog = (td > 4.2) & (td < 4.35)
    truth, rows = [], {}
    wscale = {s: 0.85 + 0.07 * i for i, s in enumerate(STATIONS)}
    for i, (sid, (name, lat, lon, z)) in enumerate(STATIONS.items()):
        doy = t.dayofyear.values
        dec = np.radians(-23.44 * np.cos(2 * np.pi * (doy + 10) / 365))
        ha = np.radians((t.hour.values + t.minute.values / 60 + lon / 15 - 12) * 15)
        sin_el = np.sin(np.radians(lat)) * np.sin(dec) + np.cos(np.radians(lat)) * np.cos(dec) * np.cos(ha)
        ghi = np.clip(1000 * np.clip(sin_el, 0, None) ** 1.2 * cloud * (1 + 0.01 * rs.normal(size=N)), 0, None).round()
        base_p = 1013.25 * (1 - z / 44330.77) ** 5.25588 + rs.uniform(-0.6, 0.6)
        pres = base_p + 0.85 * syn_p + rs.normal(0, 0.08, N)
        hloc = t.hour.values + t.minute.values / 60 + lon / 15
        temp = 16 - 6.5 * (z - 1500) / 1000 + 5 * np.sin(2 * np.pi * (hloc - 9) / 24) + 0.006 * ghi + syn_t + rs.normal(0, 0.2, N)
        rh = np.clip(58 - 1.8 * (temp - temp.mean()) + syn_rh + rs.normal(0, 1.5, N), 12, 95)
        rh[fog] = np.clip(99 + rs.normal(0, 0.4, fog.sum()), 98, 100)
        wind = np.clip(wscale[sid] * (5 + 4 * sh_w) + rs.normal(0, 0.6, N), 0, None)
        wdir = np.mod(220 + syn_dir + rs.normal(0, 8, N), 360).round()
        rain = np.where(storm, 0.2 * rs.poisson(1.2 * (0.8 + 0.08 * i), N), 0.2 * rs.poisson(0.003, N))
        df = pd.DataFrame({"timestamp": t, "temp_c": temp, "rh_pct": rh, "pressure_hpa": pres, "wind_kmh": wind, "wind_dir_deg": wdir, "rain_mm": rain, "ghi_wm2": ghi})
        T = lambda d: START + pd.Timedelta(days=d)
        if sid == "N2":                                   # pressure board swap, not calibrated; wind logged in m/s afterwards
            m = df.timestamp >= T(9.5); df.loc[m, "pressure_hpa"] -= 5.0
            truth.append(dict(station="N2", kind="pressure_step", start=T(9.5), end=t[-1]))
            m = df.timestamp >= T(8.5); df.loc[m, "wind_kmh"] /= 3.6
            truth.append(dict(station="N2", kind="wind_scale", start=T(8.5), end=t[-1]))
        if sid == "N3":                                   # sun-linked warm bias that grows
            m = (df.timestamp >= T(8)).values
            ramp = np.clip(td - 8, 0, None) * 0.35
            df.loc[m, "temp_c"] += (ramp * ghi / 1000)[m]
            truth.append(dict(station="N3", kind="radiation_bias", start=T(8), end=t[-1]))
        if sid == "N4":                                   # frozen temperature, pinned humidity, error-code spike
            m = (df.timestamp >= T(5)) & (df.timestamp < T(5) + pd.Timedelta(hours=30)); df.loc[m, "temp_c"] = 4.0
            truth.append(dict(station="N4", kind="stuck", start=T(5), end=T(5) + pd.Timedelta(minutes=10 * (m.sum() - 1))))
            m = (df.timestamp >= T(13)) & (df.timestamp < T(16.5)); df.loc[m, "rh_pct"] = np.round(rs.uniform(99, 104, m.sum()))
            truth.append(dict(station="N4", kind="rh_pinned", start=T(13), end=T(16.5) - pd.Timedelta(minutes=10)))
            j = int(3.3 * 144); df.loc[j, "temp_c"] = 85.0
            truth.append(dict(station="N4", kind="spike", start=t[j], end=t[j]))
        if sid == "N5":                                   # wind level change that is not a unit factor
            m = df.timestamp >= T(12); df.loc[m, "wind_kmh"] *= 0.7
            truth.append(dict(station="N5", kind="wind_scale", start=T(12), end=t[-1]))
        if sid == "N6":                                   # blocked gauge then dump
            a, b = T(11.1), T(13.0)
            m = (df.timestamp >= a) & (df.timestamp < b); acc = float(df.loc[m, "rain_mm"].sum()); df.loc[m, "rain_mm"] = 0.0
            k = df.index[df.timestamp == b][0]
            part = round(acc / 4 / 0.2) * 0.2
            df.loc[k:k + 3, "rain_mm"] = part
            truth.append(dict(station="N6", kind="rain_clog", start=a, end=t[k + 3]))
        rows[sid] = df
    # structural faults applied last (they change the row set)
    d6 = rows["N6"]
    gap_a, gap_b = START + pd.Timedelta(days=10), START + pd.Timedelta(days=10, hours=5)
    d6 = d6[~((d6.timestamp >= gap_a) & (d6.timestamp < gap_b))]
    truth.append(dict(station="N6", kind="gap", start=gap_a, end=gap_b - pd.Timedelta(minutes=10)))
    dup = d6[(d6.timestamp >= START + pd.Timedelta(days=15)) & (d6.timestamp < START + pd.Timedelta(days=16))]
    d6 = pd.concat([d6, dup], ignore_index=True)
    truth.append(dict(station="N6", kind="duplicate", start=START + pd.Timedelta(days=15), end=START + pd.Timedelta(days=16) - pd.Timedelta(minutes=10)))
    rows["N6"] = d6
    shift_at = START + pd.Timedelta(days=6.5)
    d1 = rows["N1"].copy()
    m = d1.timestamp >= shift_at
    d1.loc[m, "timestamp"] = d1.loc[m, "timestamp"] + pd.Timedelta(hours=2)
    rows["N1"] = d1
    truth.append(dict(station="N1", kind="clock", start=shift_at, end=t[-1]))
    for sid, df in rows.items():
        out = df.copy()
        out["timestamp_utc"] = out.timestamp.dt.strftime("%Y-%m-%d %H:%M")
        out = out[["timestamp_utc", "temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"]]
        out[["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "rain_mm"]] = out[["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "rain_mm"]].round(1)
        out["wind_dir_deg"] = out["wind_dir_deg"].astype(int)
        out["ghi_wm2"] = out["ghi_wm2"].astype(int)
        out.to_csv(os.path.join(root, "data", f"{sid}.csv"), index=False)
        # GPS: hourly RMC, GGA every 6th hour; ~2% void; ~1% bad checksum
        name, lat, lon, z = STATIONS[sid]
        lines = []
        for h in range(0, N // 6):
            tt = START + pd.Timedelta(hours=h)
            off = pd.Timedelta(hours=2) if (sid == "N1" and tt >= shift_at) else pd.Timedelta(0)
            lts = (tt + off + pd.Timedelta(seconds=int(rs.randint(0, 3)))).strftime("%Y-%m-%d %H:%M:%S")
            hh = tt.strftime("%H%M%S.00"); dd = tt.strftime("%d%m%y")
            la, lh = _dm(lat + rs.normal(0, 3e-5), "N", "S"); lo, loh = _dm(lon + rs.normal(0, 3e-5), "E", "W")
            if rs.rand() < 0.02:
                s = nmea(f"GPRMC,{hh},V,,,,,,,{dd},,,N")
            else:
                s = nmea(f"GPRMC,{hh},A,{la},{lh},{lo},{loh},0.0,0.0,{dd},,,A")
            if rs.rand() < 0.01:
                s = s[:-1] + ("0" if s[-1] != "0" else "1")
            lines.append(f"{lts},{s}")
            if h % 6 == 0:
                lines.append(f"{lts},{nmea(f'GPGGA,{hh},{la},{lh},{lo},{loh},1,{int(rs.randint(5, 12))},1.{int(rs.randint(0, 9))},{z + rs.normal(0, 4):.1f},M,-17.0,M,,')}")
        open(os.path.join(root, "gps", f"{sid}.nmea"), "w").write("\n".join(lines) + "\n")
    sheet = []
    for sid, (name, lat, lon, z) in STATIONS.items():
        sheet.append(dict(station_id=sid, name=name, lat=lat + (0.2 if sid == "N5" else 0), lon=lon, elevation_m=z, installed="2023-01-01", logger_interval_min=10))
    truth.append(dict(station="N5", kind="position", start=START, end=t[-1]))
    pd.DataFrame(sheet).to_csv(os.path.join(root, "stations.csv"), index=False)
    d = lambda x: (START + pd.Timedelta(days=x)).strftime("%Y-%m-%d")
    open(os.path.join(root, "maintenance_log.md"), "w").write(
        "# Synthetic log\n\n"
        f"{d(6.5)}  N1  Swapped the battery, logger restarted. Screen looked fine.\n"
        f"{d(9.5)}  N2  Replaced the pressure board with a spare around 9 am. Did not calibrate.\n"
        f"{d(13.0)}  N6  Cleaned leaves out of the rain gauge funnel around 8.\n")
    return truth
