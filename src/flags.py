"""The Finding record every check produces, and the strict flags.csv writer."""
from __future__ import annotations
from dataclasses import dataclass, field
import csv
import pandas as pd
from .config import FLAG_COLUMNS, ACTIONS, TS_FORMAT


@dataclass
class Finding:
    station_id: str
    channel: str                    # a data column, "all" or "metadata"
    start: pd.Timestamp
    end: pd.Timestamp
    issue: str
    action: str                     # proposed; the classifier makes the final decision
    note: str                       # one sentence of evidence, no trailing full stop (added later)
    kind: str                       # internal tag used by the classifier
    confidence: str = "medium"      # low | medium | high
    correction: dict | None = None  # e.g. {"type": "offset", "value": -6.6}
    evidence: dict = field(default_factory=dict)
    alternative: str = ""
    window_samples: int = 0

    def row(self):
        return {"station_id": self.station_id, "channel": self.channel,
                "start_utc": pd.Timestamp(self.start).strftime(TS_FORMAT),
                "end_utc": pd.Timestamp(self.end).strftime(TS_FORMAT),
                "issue": self.issue, "action": self.action, "note": self.note}


def validate(f: Finding):
    """Raise if a finding would produce an invalid flags.csv row."""
    if f.action not in ACTIONS:
        raise ValueError(f"bad action {f.action!r}")
    if pd.Timestamp(f.end) < pd.Timestamp(f.start):
        raise ValueError(f"end before start for {f.station_id} {f.channel}")
    for s in (f.station_id, f.channel, f.issue, f.note):
        if "\n" in s or "\r" in s:
            raise ValueError("newline in flag text")


def write_flags(findings, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FLAG_COLUMNS, lineterminator="\n")
        w.writeheader()
        for f in findings:
            validate(f)
            w.writerow(f.row())
