"""analysis.json: station-level and channel-level statistics for the report front end."""
from __future__ import annotations
import hashlib
import json
import numpy as np
import pandas as pd
from .config import CHANNELS, TS_FORMAT
from . import __version__, maintenance

LOCAL_ONLY = {"duplicate", "gap", "spike", "stuck", "rh_pinned", "rain_clog", "range", "missing"}


def _r(x, n=3):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def _mask(grid, f):
    return (grid >= f.start) & (grid <= f.end)


def build(res, flags_csv_path: str):
    pack, cfg, net = res.pack, res.cfg, res.net
    grid = net.grid
    expected = len(grid)
    findings = res.findings
    out = {
        "meta": {"tool": "ridgeline-checker", "version": __version__, "pack": pack.root.rstrip("/").split("/")[-1], "stations": len(net.stations),
                 "interval_min": res.interval, "period_start": grid.min().strftime(TS_FORMAT), "period_end": grid.max().strftime(TS_FORMAT), "expected_samples_per_station": expected},
        "config": cfg.as_dict(), "warnings": res.warnings, "utc_offset_inference": res.tz,
        "network": {"flags": len(findings), "by_action": {a: sum(f.action == a for f in findings) for a in ("exclude", "correct", "keep")},
                    "by_issue": dict(sorted(pd.Series([f.issue for f in findings]).value_counts().items()))},
        "stations": {},
    }
    for sid in net.stations:
        fr, info, gl = res.frames[sid], res.tinfo[sid], res.gps.get(sid)
        row = pack.stations.loc[sid] if sid in pack.stations.index else {}
        mine = [f for f in findings if f.station_id == sid]
        ch = {}
        for c in CHANNELS:
            x = fr[c]
            lost = np.zeros(len(grid), bool)
            fixed = np.zeros(len(grid), bool)
            for f in mine:
                if f.channel not in (c, "all") or f.action == "keep" or (f.kind == "duplicate" and f.action == "correct"):
                    continue
                m = np.asarray(_mask(grid, f))
                if f.action == "exclude":
                    lost |= m
                elif f.action == "correct":
                    fixed |= m
            ch[c] = {"n": int(x.notna().sum()), "missing_samples": int(expected - x.notna().sum()), "coverage_pct": round(100 * x.reindex(grid).notna().sum() / expected, 2), "min": _r(x.min()), "max": _r(x.max()), "mean": _r(x.mean()), "std": _r(x.std()),
                     "p01": _r(x.quantile(0.01)), "p99": _r(x.quantile(0.99)),
                     "excluded_samples": int(lost.sum()), "corrected_samples": int((fixed & ~lost).sum()),
                     "usable_pct": round(100 * (1 - lost.sum() / expected), 2), "flags": sum(f.channel == c for f in mine)}
        ongoing = [f for f in mine if f.action != "keep" and f.channel != "metadata" and f.kind not in LOCAL_ONLY and f.end >= grid.max() - pd.Timedelta(days=1)]
        temp_lost, rain_lost = ch["temp_c"]["excluded_samples"], ch["rain_mm"]["excluded_samples"]
        episodes = len({(f.kind, f.start) for f in mine if f.action != "keep" and f.channel != "metadata" and f.kind not in ("range", "missing")})
        evidence = [{"issue": f.issue, "channel": f.channel, "action": f.action, "confidence": f.confidence, "start_utc": f.row()["start_utc"], "end_utc": f.row()["end_utc"], "summary": f.note} for f in mine]
        out["stations"][sid] = {
            "evidence_summary": evidence,
            "bad_rows": [{"file_row": r, "reason": why} for r, why in pack.bad_rows.get(sid, [])[:200]],
            "name": str(row.get("name", sid)) if len(row) else sid,
            "sheet": {"lat": _r(row.get("lat"), 5) if len(row) else None, "lon": _r(row.get("lon"), 5) if len(row) else None, "elevation_m": _r(row.get("elevation_m"), 1) if len(row) else None},
            "rows": {"raw": info["raw_rows"], "unique_stamps": info["unique_stamps"], "expected": expected, "missing_stamps": expected - info["unique_stamps"],
                     "duplicate_rows": info["duplicate_rows"], "backward_steps": info["backward_steps"], "clock_offsets_min": info["clock_offsets_min"]},
            "gps": gl.summary() if gl is not None else None,
            "solar_noon_deviation_min": res.solar.get(sid),
            "channels": ch,
            "flag_counts": {a: sum(f.action == a for f in mine) for a in ("exclude", "correct", "keep")},
            "ongoing_at_end": [{"issue": f.issue, "channel": f.channel, "action": f.action} for f in ongoing],
            # inputs for a transparent technician-priority framework; deliberately NOT a decision
            "priority_inputs": {"ongoing": bool(ongoing), "uncorrectable_ongoing": any(f.action == "exclude" for f in ongoing),
                                "worsening": any(f.kind == "radiation_bias" for f in mine), "temp_lost_pct": round(100 * temp_lost / expected, 2),
                                "rain_lost_pct": round(100 * rain_lost / expected, 2), "episodes": episodes},
        }
    out["flags"] = [{**f.row(), "kind": f.kind, "confidence": f.confidence, "window_samples": f.window_samples, "alternative": f.alternative,
                     "correction": f.correction, "evidence": {k: (v.strftime(TS_FORMAT) if isinstance(v, pd.Timestamp) else v) for k, v in f.evidence.items()}} for f in findings]
    out["observations"] = {"raw_rows": sum(s["rows"]["raw"] for s in out["stations"].values()),
                           "unique_stamps": sum(s["rows"]["unique_stamps"] for s in out["stations"].values()),
                           "expected": expected * len(net.stations),
                           "missing_values_by_channel": {c: sum(s["channels"][c]["missing_samples"] for s in out["stations"].values()) for c in CHANNELS}}
    out["maintenance"] = maintenance.correlate(findings, pack.log)
    out["unusable_stations"] = pack.unusable
    with open(flags_csv_path, "rb") as fh:
        out["outputs"] = {"flags_csv_sha256": hashlib.sha256(fh.read()).hexdigest()}
    return out


def write(analysis, path):
    def default(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if np.isnan(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, pd.Timestamp):
            return o.strftime(TS_FORMAT)
        raise TypeError(type(o))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(analysis, fh, indent=2, default=default, allow_nan=False)
        fh.write("\n")
