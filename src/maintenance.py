"""Maintenance-log parsing and correlation with findings. The log is context, never proof: it changes notes only."""
from __future__ import annotations
import re
from dataclasses import dataclass
import numpy as np
import pandas as pd

LINE = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})\s+(\S+)\s+(.*\S)\s*$")
HOUR = re.compile(r"(?:around|about|at|~)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", re.I)
HOUR2 = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.I)


@dataclass
class LogEntry:
    date: pd.Timestamp
    station_id: str
    text: str
    local_hour: float | None = None


def _hour(text):
    for rx in (HOUR2, HOUR):
        m = rx.search(text)
        if m:
            h = int(m.group(1)) % 24
            if h > 23:
                continue
            ap = (m.group(3) or "").lower()
            if ap == "pm" and h < 12:
                h += 12
            if ap == "am" and h == 12:
                h = 0
            return h + (int(m.group(2)) / 60 if m.group(2) else 0)
    return None


def parse_log(text, known_stations):
    out = []
    for line in text.splitlines():
        m = LINE.match(line)
        if m and m.group(2) in known_stations:
            day = pd.to_datetime(m.group(1), format="%Y-%m-%d", errors="coerce")
            if not pd.isna(day):
                out.append(LogEntry(day, m.group(2), m.group(3), _hour(m.group(3))))
    return out


def nearest(log, sid, start, end, days=2):
    """Closest entry for this station within +-days of the window, else None. Entries are date-only (local)."""
    best = None
    for e in log:
        if e.station_id != sid:
            continue
        if start.normalize() - pd.Timedelta(days=days) <= e.date <= end.normalize() + pd.Timedelta(days=days):
            gap = abs((e.date - start.normalize()).total_seconds())
            if best is None or gap < best[0]:
                best = (gap, e)
    return best[1] if best else None


def near_time(log, sid, t, days=1):
    return nearest(log, sid, pd.Timestamp(t), pd.Timestamp(t), days) is not None


def hint(entry):
    """First sentence of the note, shortened, so a flag's note stays one sentence."""
    t = re.split(r"(?<=[.!?])\s", entry.text.strip(), maxsplit=1)[0].rstrip(".!?").replace('"', "'")
    if len(t) > 70:
        t = t[:67].rstrip() + "..."
    return f"; volunteer note {entry.date.date()}: '{t}'"


def infer_utc_offset(findings, log):
    """Hours between a logged local clock time ('around 11 am') and the UTC time of the matching event."""
    est = []
    for f in findings:
        t = f.evidence.get("event_utc")
        if t is None:
            continue
        t = pd.Timestamp(t)
        e = nearest(log, f.station_id, t, t, days=1)
        if e is None or e.local_hour is None:
            continue
        off = (t.hour + t.minute / 60) - e.local_hour
        if off < -12:
            off += 24
        if off > 12:
            off -= 24
        est.append({"station_id": f.station_id, "event_utc": t.strftime("%Y-%m-%d %H:%M"), "local_hour": e.local_hour, "offset_h": round(off, 2)})
    med = float(np.median([x["offset_h"] for x in est])) if est else None
    return {"estimates": est, "median_offset_h": med, "note": "UTC minus local; positive means local clock is behind UTC"}


def annotate(findings, log, days=2):
    """Append the nearest note to each fault flag that starts (or has its event) within a few days of it."""
    for f in findings:
        if f.action == "keep" or f.channel == "metadata":
            continue
        t = pd.Timestamp(f.evidence.get("event_utc", f.start))
        e = nearest(log, f.station_id, t, t, days=days)
        if e is not None and "volunteer note" not in f.note:
            f.note = f.note.rstrip(". ") + hint(e)
            f.evidence["log_entry"] = f"{e.date.date()}: {e.text}"


def correlate(findings, log, days=2):
    """Every log entry with the flags of its station that overlap or start within `days` of it."""
    out = []
    pad = pd.Timedelta(days=days)
    for e in log:
        hits = [{"issue": f.issue, "channel": f.channel, "action": f.action, "start_utc": f.start.strftime("%Y-%m-%d %H:%M"),
                 "starts_within_days_of_note": bool(abs(f.start.normalize() - e.date) <= pad)}
                for f in findings if f.station_id == e.station_id and f.channel != "metadata" and f.start <= e.date + pad and f.end >= e.date - pad]
        out.append({"date": e.date.strftime("%Y-%m-%d"), "station_id": e.station_id, "text": e.text, "local_hour": e.local_hour, "flags_nearby": hits})
    return out
