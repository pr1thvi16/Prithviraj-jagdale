"""Cross-station view: every station's cleaned series on one common time grid."""
import numpy as np
import pandas as pd
from .config import CHANNELS


class Network:
    def __init__(self, frames, interval_min):
        self.interval = interval_min
        lo = min(f.index.min() for f in frames.values())
        hi = max(f.index.max() for f in frames.values())
        self.grid = pd.date_range(lo, hi, freq=f"{interval_min}min")
        self.stations = sorted(frames)
        self.ch = {c: pd.DataFrame({s: frames[s][c].reindex(self.grid) for s in self.stations}) for c in CHANNELS}

    def copy(self):
        n = object.__new__(Network)
        n.interval, n.grid, n.stations = self.interval, self.grid, self.stations
        n.ch = {c: df.copy() for c, df in self.ch.items()}
        return n

    def mask(self, sid, channel, start, end):
        cols = CHANNELS if channel == "all" else ([channel] if channel in self.ch else [])
        for c in cols:
            self.ch[c].loc[start:end, sid] = np.nan

    def others_median(self, c, sid):
        """Median of the other stations, each taken about its own typical level (so dropouts do not move it)."""
        X = self.ch[c].drop(columns=sid)
        return (X - X.median()).median(axis=1)

    def station(self, sid):
        return pd.DataFrame({c: self.ch[c][sid] for c in CHANNELS})
