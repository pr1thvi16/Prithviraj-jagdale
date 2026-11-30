"""NMEA parsing and validation (checksum, RMC status, GGA fix quality, satellites, HDOP) and position check."""
from __future__ import annotations
import math
import numpy as np
import pandas as pd
from .config import Config
from .flags import Finding


def checksum_ok(sentence: str):
    """True/False, or None when the line has no checksum field."""
    s = sentence.strip()
    if not s.startswith("$") or "*" not in s:
        return None
    body, cs = s[1:].split("*", 1)
    x = 0
    for ch in body:
        x ^= ord(ch)
    return f"{x:02X}" == cs.strip()[:2].upper()


def _ll(v, hemi):
    v = float(v)
    d = int(v // 100)
    x = d + (v - d * 100) / 60.0
    return -x if hemi in ("S", "W") else x


class GpsLog:
    def __init__(self, lines, cfg: Config | None = None):
        self.cfg = cfg or Config()
        self.n_lines = len(lines)
        self.malformed = 0
        rmc, gga = [], []
        for ln, l in enumerate(lines, 1):
            if "," not in l:
                self.malformed += 1
                continue
            ts, sent = l.split(",", 1)
            try:
                lt = pd.Timestamp(ts)
            except Exception:
                self.malformed += 1
                continue
            ok = checksum_ok(sent)
            f = sent.split("*")[0].split(",")
            try:
                if f[0].endswith("RMC"):
                    gt = pd.to_datetime(f[9] + f[1][:6], format="%d%m%y%H%M%S", errors="coerce") if f[9] and f[1] else pd.NaT
                    rmc.append(dict(ln=ln, ts=lt, ok=ok, status=f[2], gps=gt, mode=f[12] if len(f) > 12 else "",
                                    lat=_ll(f[3], f[4]) if f[3] else np.nan, lon=_ll(f[5], f[6]) if f[5] else np.nan))
                elif f[0].endswith("GGA"):
                    gga.append(dict(ln=ln, ts=lt, ok=ok, fix=int(f[6]) if f[6] else 0, sats=int(f[7]) if f[7] else 0,
                                    hdop=float(f[8]) if f[8] else np.nan, alt=float(f[9]) if f[9] else np.nan))
            except Exception:
                self.malformed += 1
        self.rmc = pd.DataFrame(rmc, columns=["ln", "ts", "ok", "status", "gps", "mode", "lat", "lon"])
        self.gga = pd.DataFrame(gga, columns=["ln", "ts", "ok", "fix", "sats", "hdop", "alt"])
        if len(self.rmc):
            self.rmc["off_min"] = ((self.rmc.ts - self.rmc.gps).dt.total_seconds() / 60).round()
        else:
            self.rmc["off_min"] = []

    @property
    def _active(self):
        r = self.rmc
        return r[(r.ok == True) & (r.status == "A") & (r["mode"] != "N") & r.gps.notna()]  # noqa: E712

    @property
    def poor_times(self):
        """Logger stamps whose GGA sentence reports no fix, too few satellites or a high HDOP."""
        g = self.gga[self.gga.ok == True]  # noqa: E712
        bad = (g.fix < 1) | (g.sats < self.cfg.gps_min_satellites) | (g.hdop > self.cfg.gps_max_hdop)
        return set(g.ts[bad])

    @property
    def valid_rmc(self):
        """Usable clock/position fixes: active, checksum verified, no poor-quality GGA at the same stamp, plausible date."""
        r = self._active
        return r[~r.ts.isin(self.poor_times) & (r.off_min.abs() <= self.cfg.gps_max_offset_days * 1440)]

    @property
    def valid_pos(self):
        v = self.valid_rmc
        return v[(v.lat.abs() <= 90) & (v.lon.abs() <= 180) & ~((v.lat.abs() < 0.01) & (v.lon.abs() < 0.01))]

    @property
    def valid_gga(self):
        g = self.gga
        return g[(g.ok == True) & (g.fix >= 1) & (g.sats >= self.cfg.gps_min_satellites) & (g.hdop <= self.cfg.gps_max_hdop)]  # noqa: E712

    def summary(self):
        r, g, v, p = self.rmc, self.gga, self.valid_rmc, self.valid_pos
        return {
            "lines": self.n_lines, "malformed": self.malformed,
            "rmc": len(r), "rmc_active": int((r.status == "A").sum()), "rmc_void": int((r.status == "V").sum()),
            "gga": len(g), "checksum_failures": int((r.ok != True).sum() + (g.ok != True).sum()),  # noqa: E712
            "valid_fixes": len(v), "rejected_for_quality_or_date": int(len(self._active) - len(v)),
            "fix_quality_counts": {str(k): int(n) for k, n in g.fix.value_counts().sort_index().items()},
            "satellites": _mm(g.sats), "hdop": _mm(g.hdop),
            "clock_offsets_min": {str(int(k)): int(n) for k, n in v.off_min.value_counts().sort_index().items()},
            "median_lat": _r(p.lat.median(), 5), "median_lon": _r(p.lon.median(), 5),
            "median_alt_m": _r(self.valid_gga.alt.median(), 1),
        }


def _r(x, n):
    return None if pd.isna(x) else round(float(x), n)


def _mm(s):
    s = s.dropna()
    return {"min": None, "median": None, "max": None} if not len(s) else {"min": _r(s.min(), 1), "median": _r(s.median(), 1), "max": _r(s.max(), 1)}


def position_findings(sid, row, gl: GpsLog, cfg: Config):
    """Install-sheet position or elevation disagreeing with the receiver."""
    out = []
    v = gl.valid_pos
    if len(v) < 20 or pd.isna(row.get("lat")) or pd.isna(row.get("lon")):
        return out
    lat, lon = v.lat.median(), v.lon.median()
    dkm = 111.195 * math.hypot(lat - row["lat"], (lon - row["lon"]) * math.cos(math.radians(lat)))
    spread_m = 111195 * math.hypot(v.lat.std(), v.lon.std() * math.cos(math.radians(lat)))
    alt = gl.valid_gga.alt.median() if len(gl.valid_gga) else np.nan
    t0, t1 = v.ts.min(), v.ts.max()
    far = np.hypot(v.lat - lat, (v.lon - lon) * math.cos(math.radians(lat))) * 111.195 > cfg.position_tolerance_km
    far_share = float(far.mean())
    if dkm > cfg.position_tolerance_km:
        agree = ""
        if not pd.isna(alt) and not pd.isna(row.get("elevation_m")):
            agree = f"; GPS altitude {alt:.0f} m vs sheet {row['elevation_m']:.0f} m, so the receiver is at the right station" if abs(alt - row["elevation_m"]) <= cfg.elevation_tolerance_m else ""
        out.append(Finding(sid, "metadata", t0, t1, "install-sheet position disagrees with GPS", "correct",
                           f"stations.csv says {row['lat']:.4f},{row['lon']:.4f} but {len(v)} valid GPS fixes (spread {spread_m:.0f} m) say {lat:.4f},{lon:.4f}, {dkm:.1f} km away; use the GPS position{agree}",
                           kind="position", confidence="high" if (len(v) >= 100 and far_share < 0.02) else "medium",
                           correction={"type": "position", "lat": round(lat, 5), "lon": round(lon, 5)},
                           evidence={"distance_km": round(dkm, 2), "fixes": len(v), "spread_m": round(spread_m, 1), "share_of_fixes_far_from_median": round(far_share, 3)},
                           alternative="the GPS could be wrong, but this many consistent fixes make that unlikely"))
    if not pd.isna(alt) and not pd.isna(row.get("elevation_m")) and abs(alt - row["elevation_m"]) > cfg.elevation_tolerance_m:
        out.append(Finding(sid, "metadata", t0, t1, "install-sheet elevation disagrees with GPS", "correct",
                           f"stations.csv says {row['elevation_m']:.0f} m but the GPS altitude median is {alt:.0f} m; pressure expectations depend on this",
                           kind="elevation", confidence="high" if (len(gl.valid_gga) >= 50 and abs(alt - row["elevation_m"]) > 2 * cfg.elevation_tolerance_m
                                                                     and (gl.valid_gga.alt - alt).abs().median() < 25) else "medium", correction={"type": "elevation", "value": round(float(alt), 1)},
                           evidence={"gps_alt_m": round(float(alt), 1), "sheet_m": float(row["elevation_m"])}))
    return out
