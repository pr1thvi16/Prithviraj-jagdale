"""Command line: python -m src.cli /path/to/data_pack   ->  flags.csv and analysis.json in the current folder."""
from __future__ import annotations
import argparse
import os
import sys
from .loader import PackError
from .config import Config
from . import pipeline, analysis, flags as flagmod


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m src.cli", description="Data-quality checker for a weather-station data pack.")
    ap.add_argument("pack", help="folder with stations.csv, data/, gps/ and (optionally) maintenance_log.md")
    ap.add_argument("--out", default=".", help="folder to write flags.csv and analysis.json into (default: current folder)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--gps-corrections-only", action="store_true",
                    help="only correct what the GPS proves (clock, position); exclude pressure and wind faults instead of correcting them")
    a = ap.parse_args(argv)
    pack, out = os.path.realpath(a.pack), os.path.realpath(a.out)
    if out == pack or out.startswith(pack + os.sep):
        sys.exit("refusing to write outputs inside the data pack; run from another folder or pass --out")
    os.makedirs(out, exist_ok=True)
    try:
        cfg = Config()
        if a.gps_corrections_only:
            cfg.allowed_corrections = ("clock", "position", "elevation", "duplicate")
        res = pipeline.run(pack, cfg)
    except PackError as e:
        sys.exit(f"error: {e}")
    fp = os.path.join(out, "flags.csv")
    flagmod.write_flags(res.findings, fp)
    an = analysis.build(res, fp)
    analysis.write(an, os.path.join(out, "analysis.json"))
    if not a.quiet:
        n = an["network"]
        print(f"{n['flags']} flags ({n['by_action']['exclude']} exclude, {n['by_action']['correct']} correct, {n['by_action']['keep']} keep) -> {fp}")
        for w in res.warnings:
            print("warning:", w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
