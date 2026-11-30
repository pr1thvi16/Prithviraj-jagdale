Name: Prithviraj Jagdale
Email: YOUR EMAIL
Video: YOUR UNLISTED VIDEO LINK
Run: python -m src.cli PATH_TO_PACK

# Ridgeline data-quality checker

## Run
    pip install -r requirements.txt
    python -m src.cli PATH_TO_PACK                 # writes flags.csv and analysis.json to the current folder
    python -m src.cli PATH_TO_PACK --out DIR
    python -m src.cli PATH_TO_PACK --gps-corrections-only   # exclude, rather than correct, pressure and wind faults
    python -m pytest -q tests                      # add PACK=PATH_TO_PACK to include the supplied-pack test

To run from another folder, set PYTHONPATH to the project folder. The pack is only read; writing inside it is refused.

Needs Python 3.10+ and `pip install -r requirements.txt` first. The command writes `flags.csv` (and `analysis.json`)
into the folder you run it from; set `PYTHONPATH` to the repo folder if you run it from somewhere else.

## Layout
    src/cli.py          command line
    src/pipeline.py     order of the checks
    src/config.py       every threshold (echoed into analysis.json)
    src/loader.py       file discovery
    src/schema.py       schema validation of damaged files
    src/temporal.py     clock offset, off-grid stamps, gaps, duplicates
    src/gps.py          NMEA RMC/GGA, fix quality, position and elevation
    src/physical.py     ranges, missing values, rain tips, night irradiance
    src/sensors.py      spikes, flatlines, saturated humidity
    src/crossval.py     pressure steps, wind scale/direction, temperature bias, rain, sunshine, outliers
    src/network.py      stations on a common time grid
    src/maintenance.py  log parsing and correlation
    src/classify.py     final exclude/correct/keep decision and de-duplication
    src/flags.py, analysis.py   the two outputs
    src/stats.py        runs and change points

## Outputs
flags.csv: `station_id,channel,start_utc,end_utc,issue,action,note`. channel is a data column, `all` or `metadata`.
Times are UTC after any clock correction; both ends are inclusive.
analysis.json: observation counts, coverage, missing data, flag summaries, station and channel metrics, evidence,
GPS statistics, bad rows, maintenance correlation, warnings and the thresholds used.
flags.csv does not carry numeric corrections separately; they are in each note and in analysis.json (`flags[].correction`).

## Decision rules
- exclude: values are unusable with adequate evidence.
- correct: only with high confidence and a deterministic fix: GPS-measured clock offset or position, a pressure step,
  a wind change matching a unit factor, or removal of exactly repeated rows. Weaker cases are excluded
  (data) or kept (station metadata).
- keep: unusual but plausible, or not enough evidence. Keeps are observations, not faults.
- Maintenance notes only annotate flags. They never decide an onset, a trusted side or an action.

## Handling bad input
An unusable station file gives an `exclude` flag on `all` and the run continues. Rows with the wrong field count lose
their measurements. Missing GPS, stations.csv or the log produce warnings and skip the checks that need them.
The run stops only if the pack, data/ or every station file is unusable.

## Limits
- Cross-station checks need at least 4 stations and assume most of them are healthy.
- Thresholds are engineering choices, not calibrated on labelled data.
- A slowly growing temperature bias is detected some days after it starts; its onset is uncertain.
- Without usable GPS a clock offset cannot be sized.
- One reporting interval (the most common) is used for all stations.
- The maintenance log must use `YYYY-MM-DD  STATION  text` lines.
- `--gps-corrections-only` still removes exactly repeated rows, since that changes no values.

## What each check does (short)
- Clock: GPS RMC time vs logger stamps gives a clock offset (corrected only when GPS confirms it); off-grid stamps, gaps, repeated rows.
- Position: median valid GPS fix vs stations.csv; GPS wins, receiver altitude confirms the right station.
- Physical: range limits, missing values, rain tip size, irradiance at night.
- Single sensor: isolated spikes (-40 / 85 style error codes), flat-lined values, humidity pinned at saturation.
- Against the network: pressure steps (after elevation reduction), wind scale/direction, slow sun-linked temperature bias,
  rain gauge blocked then dumped, extreme-but-real events (kept when neighbours show it too).
- Maintenance notes only annotate a flag. They never choose its start, side or action.

## Not done / honest limits
- The report (report.html / report.pdf) is a separate deliverable, see the report file at the repo root.
- Thresholds were set by looking at the supplied pack, not calibrated on labelled data. The synthetic packs share assumptions
  with the checker, so they flatter it. It has never seen a second real pack.
- Onsets of the slow temperature bias and of the rain blockage cannot be fixed exactly from the data.
- Mixed logging intervals and very large packs are untested.
