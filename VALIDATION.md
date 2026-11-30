# Validation (30 November 2026)

Environment: Python 3.13.18, pandas 3.0.5, numpy 2.5.3, scipy 1.18.1, pytest 9.1.1.

## Done
- `PACK=... python -m pytest tests`: 59 passed (unit, robustness, synthetic-pack end to end, supplied-pack).
- Supplied pack: 21 flags (9 exclude, 5 correct, 7 keep).
- Synthetic packs, seeds 1-6, 12 injected faults each: no unexplained exclude/correct flags. 71 of 72 faults met the
  start-time tolerance. The exception (seed 2) is the temperature bias: detected, but starting 72 h after the true
  onset (tolerance 48 h); the days before it carry a `keep` flag.
- See the end of this file for determinism, pack-integrity and hardcoding checks.

## Not established
- The synthetic generator shares assumptions with the checker, so these results overstate accuracy on real data.
- The temperature-bias onset rule and some thresholds were chosen after looking at the supplied pack.
- Not tested on any other real pack, on very large packs, or with mixed logging intervals.
- No independent review. The seven flags.csv columns and the exclude/correct/keep vocabulary were checked against the assignment text.
- Onsets for the temperature bias and rain blockage cannot be fixed exactly from the data.
- Rain tips, night irradiance, silent gauge and vane shift raised nothing on the supplied pack; they are exercised only by tests.

## Final checks
- Two runs from different folders: byte-identical flags.csv and analysis.json.
- Pack checksums unchanged after the runs.
- No supplied station ID or data date found in src/ (text search).
