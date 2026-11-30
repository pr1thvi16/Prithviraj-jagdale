"""File discovery and loading. Read-only: the data pack is never modified."""
from __future__ import annotations
import os
from dataclasses import dataclass, field
import pandas as pd
from .config import Config
from .maintenance import parse_log
from . import schema


class PackError(Exception):
    pass


@dataclass
class Pack:
    root: str
    stations: pd.DataFrame                      # indexed by station_id; columns name, lat, lon, elevation_m, logger_interval_min
    data: dict                                  # station_id -> DataFrame (file order preserved, column 't' parsed)
    gps_lines: dict                             # station_id -> list[str] (raw lines) or None
    log: list                                   # list[LogEntry]
    warnings: list = field(default_factory=list)
    bad_rows: dict = field(default_factory=dict)   # station_id -> list[(file_row, reason)]
    unusable: dict = field(default_factory=dict)   # station_id -> why its data file could not be used


def _listing(folder, ext):
    """{station_id: path} for files with this extension (any letter case)."""
    out = {}
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            stem, e = os.path.splitext(name)
            p = os.path.join(folder, name)
            if e.lower() == ext and not name.startswith(".") and os.path.isfile(p):
                out.setdefault(stem, p)
    return out


def load_pack(root: str, cfg: Config | None = None) -> Pack:
    cfg = cfg or Config()
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise PackError(f"not a folder: {root}")
    data_dir = os.path.join(root, "data")
    if not os.path.isdir(data_dir):
        raise PackError(f"missing data/ folder in {root}")
    files = _listing(data_dir, ".csv")
    if not files:
        raise PackError("no station CSV files found in data/")
    st, warnings = schema.stations_sheet(os.path.join(root, "stations.csv"), cfg)

    data, bad_rows, unusable = {}, {}, {}
    for sid in sorted(files):
        try:
            d, problems, w = schema.station_table(sid, files[sid], cfg)
        except schema.SchemaError as e:
            unusable[sid] = str(e)
            warnings.append(f"{sid}: data file unusable: {e}")
            continue
        warnings += w
        data[sid] = d
        if problems:
            bad_rows[sid] = problems
            warnings.append(f"{sid}: {len(problems)} malformed cells/rows")
    if not data:
        raise PackError("no usable station data files: " + "; ".join(f"{k}: {v}" for k, v in unusable.items()))

    for sid in sorted(files):
        if sid not in st.index:
            warnings.append(f"{sid}: data file present but not listed in stations.csv")
            st.loc[sid] = {"name": sid, "lat": float("nan"), "lon": float("nan"), "elevation_m": float("nan"), "logger_interval_min": cfg.default_interval_min}
    for sid in list(st.index):
        if sid not in files:
            warnings.append(f"{sid}: listed in stations.csv but has no data file")
            st = st.drop(index=sid)
    st = st.sort_index()
    st["logger_interval_min"] = pd.to_numeric(st["logger_interval_min"], errors="coerce").fillna(cfg.default_interval_min).astype(int)

    gps_files = {k.upper(): v for k, v in _listing(os.path.join(root, "gps"), ".nmea").items()}
    gps_lines = {}
    for sid in data:
        gps_lines[sid] = None
        p = gps_files.get(sid.upper())
        if p:
            try:
                gps_lines[sid] = [l.strip() for l in schema.read_text(p).splitlines() if l.strip()]
            except OSError:
                pass
        if not gps_lines[sid]:
            warnings.append(f"{sid}: no GPS data")

    lp = os.path.join(root, "maintenance_log.md")
    log = []
    try:
        log = parse_log(schema.read_text(lp), set(st.index))
    except OSError:
        warnings.append("maintenance_log.md missing or unreadable")
    return Pack(root=root, stations=st, data=data, gps_lines=gps_lines, log=log, warnings=warnings, bad_rows=bad_rows, unusable=unusable)
