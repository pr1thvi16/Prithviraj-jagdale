"""Orchestration: load -> time -> gaps -> local checks -> network checks -> classify -> outputs."""
from __future__ import annotations
import numpy as np
import pandas as pd
from .config import Config, CHANNELS, SENTINELS
from .loader import load_pack
from .gps import GpsLog, position_findings
from . import temporal, physical, sensors, crossval, classify, maintenance
from .network import Network
from .flags import Finding

LOCAL_MASK_KINDS = {"range", "spike", "missing", "stuck", "rh_pinned", "night_ghi", "duplicate"}


class Result:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def run(root: str, cfg: Config | None = None) -> Result:
    cfg = cfg or Config()
    pack = load_pack(root, cfg)
    warnings = list(pack.warnings)
    intervals = pack.stations.logger_interval_min
    interval = int(intervals.loc[sorted(pack.data)].mode().iloc[0])
    if intervals.nunique() > 1:
        warnings.append(f"stations log at different intervals {sorted(intervals.unique().tolist())}; using {interval} min for cross-station checks")

    findings, frames, gpsl, tinfo = [], {}, {}, {}
    elev = pack.stations["elevation_m"].astype(float).to_dict()
    for sid in sorted(pack.data):
        lines = pack.gps_lines.get(sid)
        gl = GpsLog(lines, cfg) if lines else None
        gpsl[sid] = gl
        d, f_time, info = temporal.validate_and_correct(sid, pack.data[sid], gl, interval, cfg)
        clean, f_gap, info_g = temporal.dedupe_and_gaps(sid, d, interval)
        info.update(info_g)
        info["raw_rows"] = int(len(pack.data[sid]))
        steps = np.diff(clean.index.values).astype("timedelta64[s]").astype(float) / 60
        info["median_interval_min"] = float(np.median(steps)) if len(steps) else None
        if len(steps) and info["median_interval_min"] != interval:
            warnings.append(f"{sid}: typical spacing is {info['median_interval_min']:g} min, not the {interval} min used for checks")
        tinfo[sid] = info
        frame = clean[CHANNELS]
        frames[sid] = frame
        findings += f_time + f_gap
        if gl is not None:
            pf = position_findings(sid, pack.stations.loc[sid], gl, cfg)
            findings += pf
            for f in pf:
                if f.kind == "elevation" and f.confidence in ("medium", "high"):
                    elev[sid] = f.correction["value"]       # use the receiver's altitude for pressure reduction
        findings += physical.check(sid, frame, pack.stations.loc[sid], cfg, interval)
        findings += physical.rain_resolution(sid, frame, cfg, interval)
        lat, lon = pack.stations.loc[sid, "lat"], pack.stations.loc[sid, "lon"]
        if gl is not None and len(gl.valid_pos) >= 20:                      # the receiver beats the install sheet
            lat, lon = gl.valid_pos.lat.median(), gl.valid_pos.lon.median()
        findings += physical.night_irradiance(sid, frame, lat, lon, cfg, interval)
        findings += sensors.spikes(sid, frame, cfg, SENTINELS)

    net_raw = Network(frames, interval)
    enough = len(net_raw.stations) >= cfg.min_network_stations
    if not enough:
        warnings.append(f"only {len(net_raw.stations)} stations: cross-station checks (pressure steps, wind, temperature bias, rain, sunshine, outliers, extremes) are skipped")
    for sid in net_raw.stations:
        findings += sensors.flatlines(sid, net_raw.station(sid), net_raw, cfg)

    net = net_raw.copy()                                    # mask samples already known to be bad so they do not distort neighbours
    for f in findings:
        if f.kind in LOCAL_MASK_KINDS and f.action == "exclude":
            net.mask(f.station_id, f.channel, f.start, f.end)
    keeps = []
    if enough:
        for sid in net.stations:
            findings += crossval.pressure_steps(sid, net, elev, cfg, interval)
            findings += crossval.wind_scale(sid, net, cfg, interval)
            findings += crossval.radiation_bias(sid, net, cfg, interval)
            findings += crossval.rain_clog(sid, net, cfg, interval)
            findings += crossval.sunlight_dark(sid, net, cfg, interval)
        # mask what is now explained, so the remaining comparisons are not distorted by it
        for f in findings:
            if f.kind in ("rain_clog", "pressure_step", "wind_scale", "radiation_bias") and f.station_id in net.stations:
                net.mask(f.station_id, f.channel, f.start, f.end)
        for sid in net.stations:
            findings += crossval.rain_silent(sid, net, cfg, interval)
            findings += crossval.vane_shift(sid, net, cfg, interval)
            findings += crossval.abrupt_changes(sid, net, cfg, interval)
            findings += crossval.contextual_outliers(sid, net, cfg, interval)
            keeps += [x[1] for x in sorted(crossval.extremes(sid, net, cfg), key=lambda x: -x[0])]
    # at most N per channel, most prominent first
    chosen, seen = [], {}
    for f in keeps:
        n = seen.get(f.channel, 0)
        if n < cfg.keep_max_per_channel:
            chosen.append(f)
            seen[f.channel] = n + 1
    findings += chosen

    # solar-noon clock cross-check: only when GPS cannot size the offset
    solar = {}
    for sid in net_raw.stations:
        lon = pack.stations.loc[sid, "lon"] if sid in pack.stations.index else np.nan
        dev = crossval.solar_noon_deviation(net_raw.station(sid), lon)
        solar[sid] = None if dev is None else round(dev, 1)
        gl = gpsl[sid]
        has_clock = any(f.station_id == sid and f.kind == "clock" for f in findings)
        if dev is not None and abs(dev) > cfg.solar_clock_flag_min and (gl is None or len(gl.valid_rmc) < cfg.clock_min_fixes) and not has_clock:
            fr = net_raw.station(sid)
            findings.append(Finding(sid, "all", fr.index.min(), fr.index.max(), "clock suspect from solar noon (no GPS to confirm)", "exclude",
                                    f"sunlight peaks {dev:+.0f} min from astronomical solar noon at this longitude and no valid GPS fixes are available to size the offset",
                                    kind="clock_solar", confidence="low", alternative="a station with a systematic cloud pattern or wrong longitude"))
    for sid, why in sorted(pack.unusable.items()):
        findings.append(Finding(sid, "all", net_raw.grid.min(), net_raw.grid.max(), "data file unusable", "exclude",
                                f"the station file could not be used ({why}); the period shown is that of the other stations", kind="unusable", confidence="high"))
    final = classify.finalize(findings, cfg, pack.log, interval)
    tz = maintenance.infer_utc_offset(final, pack.log)
    return Result(pack=pack, cfg=cfg, findings=final, frames=frames, net=net_raw, gps=gpsl, tinfo=tinfo,
                  warnings=warnings, solar=solar, tz=tz, interval=interval, elev=elev)
