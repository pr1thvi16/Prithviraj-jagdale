"""Evidence-based action classification: the one place where a proposed action becomes a final action.

Policy (conservative):
  * A value is corrected only when the evidence is strong (confidence 'high'): GPS-measured clock offset,
    GPS-measured position, a pressure step whose trusted side agrees with the neighbours after elevation
    reduction, or a wind change matching a known unit factor with an unchanged shape.
  * Anything weaker is downgraded to 'exclude', never silently corrected.
  * 'keep' is only used for extremes that most neighbours confirm, and is dropped if it sits inside a bad window.
  * A narrower flag that sits entirely inside a stronger explanation of the same channel is merged away.
"""
from __future__ import annotations
import pandas as pd
from .config import Config
from .flags import Finding, validate
from . import maintenance

CORRECT_KINDS = {"clock", "pressure_step", "wind_scale", "position", "elevation", "duplicate"}
# higher number wins when two exclusions describe the same window
RANK = {"rh_pinned": 9, "stuck": 9, "rain_clog": 9, "radiation_bias": 9, "clock": 8, "clock_unsized": 8, "clock_solar": 6,
        "pressure_step": 8, "wind_scale": 8, "gap": 7, "duplicate": 7, "spike": 6, "ghi_dark": 5, "ghi_low": 5,
        "rain_silent": 7, "night_ghi": 5, "unusable": 10, "range": 3, "missing": 2, "offgrid": 2, "timestamp": 2, "position": 5, "elevation": 5, "extreme": 1, "outlier": 0, "abrupt": 0, "rain_tip": 0, "vane_shift": 0, "bias_uncertain": 0}


def _decide(f: Finding, cfg: Config):
    if f.action != "correct" or f.kind not in CORRECT_KINDS:
        return
    if f.kind in ("position", "elevation"):              # sheet corrections change no data values, so nothing to exclude
        if f.confidence != "high" or f.kind not in cfg.allowed_corrections:
            f.action, f.correction = "keep", None
            f.note += "; the sheet value is left unchanged until verified on site"
        return
    if f.kind not in cfg.allowed_corrections:
        why = "value corrections are switched off for this kind of fault"
    elif f.confidence != "high":
        why = "the evidence is not strong enough to change values automatically"
    else:
        return
    f.action, f.correction = "exclude", None
    f.note += f"; correction withheld because {why}"


def _contains(a: Finding, b: Finding):
    return a.start <= b.start and a.end >= b.end


def _covers(a: Finding, b: Finding):
    """a makes b redundant (same station, a's channel covers b's, a is at least as strong and no smaller)."""
    if a is b or a.station_id != b.station_id:
        return False
    if not (a.channel == b.channel or (a.channel == "all" and b.channel not in ("metadata",))):
        return False
    if a.action == "keep" or b.action == "keep":
        return False
    if a.kind == "duplicate" and a.action == "correct":       # removing repeated rows says nothing about the kept values
        return False
    if not _contains(a, b):
        return False
    if a.kind in ("gap", "duplicate") and a.channel == "all" and b.kind not in ("range", "missing", "spike"):
        return False
    wa, wb = a.end - a.start, b.end - b.start
    if wa > wb:
        return RANK.get(a.kind, 0) >= RANK.get(b.kind, 0) or b.kind in ("range", "missing")
    return RANK.get(a.kind, 0) > RANK.get(b.kind, 0)


def finalize(findings, cfg: Config, log, interval=10):
    fs = list(findings)
    for f in fs:
        _decide(f, cfg)
    keep_ids = set()
    for i, b in enumerate(fs):
        if any(_covers(a, b) for a in fs):
            continue
        keep_ids.add(i)
    fs = [f for i, f in enumerate(fs) if i in keep_ids]
    # a data 'keep' that overlaps a bad window of the same channel contradicts itself: drop it
    bad = [f for f in fs if f.action != "keep" and not (f.kind == "duplicate" and f.action == "correct")]
    fs = [f for f in fs if f.action != "keep" or f.channel == "metadata" or not any(
        g.station_id == f.station_id and (g.channel in (f.channel, "all")) and g.start <= f.end and g.end >= f.start for g in bad)]
    # several 'keep' observations about the same stretch of one channel: report the best-ranked one
    kept = []
    for f in sorted((f for f in fs if f.action == "keep"), key=lambda f: (-RANK.get(f.kind, 0), f.start, f.end)):
        if not any(g.station_id == f.station_id and g.channel == f.channel and g.start <= f.end and g.end >= f.start for g in kept):
            kept.append(f)
    fs = [f for f in fs if f.action != "keep"] + kept
    maintenance.annotate(fs, log)
    for f in fs:
        f.note = " ".join(f.note.split())
        if not f.note.endswith("."):
            f.note += "."
        if not f.window_samples:
            f.window_samples = int((f.end - f.start) / pd.Timedelta(minutes=interval)) + 1
        validate(f)
    fs.sort(key=lambda f: (f.station_id, f.start, f.channel, f.issue))
    return fs
