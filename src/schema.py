"""Schema validation: turn possibly damaged files into well-formed tables, recording every problem found."""
from __future__ import annotations
import csv
import numpy as np
import pandas as pd
from .config import CHANNELS, TS_FORMAT, Config


class SchemaError(Exception):
    """The file cannot be used at all."""


def read_text(path):
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8-sig", errors="replace").replace("\x00", "")


def _split(text):
    """One record per physical line, so a stray quote cannot swallow the rest of the file."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            cells = next(csv.reader([line]))
        except (csv.Error, StopIteration):
            cells = [line]
        out.append((n, [c.strip() for c in cells]))
    return out


def parse_times(text: pd.Series):
    """Expected format first; ISO variants with seconds or a T separator are accepted and counted."""
    t = pd.to_datetime(text, format=TS_FORMAT, errors="coerce")
    other = 0
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%SZ"):
        m = t.isna()
        if not m.any():
            break
        alt = pd.to_datetime(text[m], format=fmt, errors="coerce")
        other += int(alt.notna().sum())
        t.loc[m] = alt
    return t, other


def station_table(sid, path, cfg: Config):
    """Returns (DataFrame in file order, problems [(file_row, reason)], warnings)."""
    try:
        recs = _split(read_text(path))
    except OSError as e:
        raise SchemaError(f"cannot read file ({e.strerror})")
    if not recs:
        raise SchemaError("file is empty")
    header = [h.lower() for h in recs[0][1]]
    if "timestamp_utc" not in header:
        raise SchemaError("no timestamp_utc column")
    if not any(c in header for c in CHANNELS):
        raise SchemaError("none of the expected channel columns")
    warnings, problems = [], []
    if len(set(header)) != len(header):
        warnings.append(f"{sid}: repeated column names; the first of each is used")
    pos = {}
    for i, h in enumerate(header):
        pos.setdefault(h, i)
    extra = sorted(set(header) - set(CHANNELS) - {"timestamp_utc"})
    if extra:
        warnings.append(f"{sid}: unexpected column(s) ignored: {', '.join(extra)}")
    cols = {c: [] for c in ["timestamp_utc", *CHANNELS]}
    rows = []
    for n, cells in recs[1:]:
        broken = len(cells) != len(header)
        if broken:
            problems.append((n, f"{len(cells)} fields instead of {len(header)}"))
        for c in cols:
            i = pos.get(c)
            v = cells[i] if i is not None and i < len(cells) else ""
            # a row with the wrong field count may be shifted sideways, so none of its measurements are trusted
            cols[c].append("" if broken and c != "timestamp_utc" else v)
        rows.append(n)
    if not rows:
        raise SchemaError("header only, no data rows")
    d = pd.DataFrame(cols, dtype=str)
    d["file_row"] = np.array(rows, int)
    d["t"], other = parse_times(d["timestamp_utc"])
    if other:
        warnings.append(f"{sid}: {other} timestamp(s) not in {TS_FORMAT} form were accepted")
    if d["t"].notna().any():
        med = d["t"].dropna().sort_values().iloc[int(d["t"].notna().sum() // 2)]
        far = (d["t"] - med).abs() > pd.Timedelta(days=cfg.timestamp_max_days_from_median)
        if far.any():
            problems += [(int(r), "timestamp implausibly far from the rest of the file") for r in d.file_row[far]]
            d.loc[far, "t"] = pd.NaT
    else:
        raise SchemaError("no readable timestamps")
    problems += [(int(r), "unparseable timestamp") for r in d.file_row[d.t.isna()]]
    for c in CHANNELS:
        if c not in pos:
            warnings.append(f"{sid}: channel {c} absent")
        raw = d[c]
        v = pd.to_numeric(raw, errors="coerce").astype(float)
        v[~np.isfinite(v)] = np.nan
        bad = v.isna() & (raw != "") & (raw.str.lower() != "nan")
        problems += [(int(r), f"non-numeric {c}") for r in d.file_row[bad]]
        d[c] = v
    d["_ts_missing"] = d["t"].isna()
    return d, problems, warnings


def stations_sheet(path, cfg: Config):
    """stations.csv indexed by station_id. Bad fields become blanks with a warning."""
    cols = ["name", "lat", "lon", "elevation_m", "logger_interval_min"]
    empty = pd.DataFrame(index=pd.Index([], name="station_id"), columns=cols)
    try:
        recs = _split(read_text(path))
    except OSError:
        return empty, ["stations.csv missing or unreadable: positions and elevations unavailable"]
    header = [h.lower() for h in recs[0][1]] if recs else []
    if "station_id" not in header:
        return empty, ["stations.csv has no station_id column: ignored"]
    warnings, rows = [], {}
    for n, cells in recs[1:]:
        if len(cells) != len(header):
            warnings.append(f"stations.csv row {n}: wrong number of fields, ignored")
            continue
        r = dict(zip(header, cells))
        sid = r["station_id"]
        if not sid or sid in rows:
            warnings.append(f"stations.csv row {n}: blank or repeated station_id, ignored")
            continue
        out = {"name": r.get("name") or sid}
        for c, lo, hi in (("lat", -90, 90), ("lon", -180, 180), ("elevation_m", -500, 9000), ("logger_interval_min", 1, 1440)):
            v = pd.to_numeric(r.get(c, ""), errors="coerce")
            if pd.isna(v) or not lo <= v <= hi:
                warnings.append(f"stations.csv {sid}: {c} missing or implausible")
                v = cfg.default_interval_min if c == "logger_interval_min" else np.nan
            out[c] = float(v)
        rows[sid] = out
    if not rows:
        return empty, warnings
    st = pd.DataFrame.from_dict(rows, orient="index", columns=cols)
    st.index.name = "station_id"
    return st, warnings
