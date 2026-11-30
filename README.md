# Ridgeline Data-Quality Checker

**Name:** Prithviraj Jagdale  
**Email:** prithviraj.jagdale@mitwpu.edu.in  
**Demonstration Video:** https://github.com/user-attachments/assets/f6bb50fe-b31a-48f6-a859-ef9d771250d6

## 1. Project Overview

The Ridgeline Data-Quality Checker is a Python-based system designed to identify, evaluate and classify data-quality issues across a network of eight environmental monitoring stations.

It analyses station observations, GPS records, sensor behaviour, temporal consistency, physical measurements and cross-station relationships to identify potentially faulty readings.

Each detected issue receives one of three decisions:

- **Exclude:** Data is considered unusable based on sufficient evidence.
- **Correct:** Data can be repaired using a deterministic, high-confidence correction.
- **Keep:** Data is unusual but plausible, or the available evidence is insufficient to justify exclusion or correction.

The system generates two main outputs: `flags.csv` and `analysis.json`.

## 2. Dataset Location

The supplied dataset has been extracted locally at:

```text
/Users/prithvirajjagdale/Downloads/ridgeline_data_pack
```

The dataset contains:

```text
ridgeline_data_pack/
├── data/
│   ├── S01.csv
│   ├── S02.csv
│   ├── S03.csv
│   ├── S04.csv
│   ├── S05.csv
│   ├── S06.csv
│   ├── S07.csv
│   └── S08.csv
├── gps/
│   ├── S01.nmea
│   ├── S02.nmea
│   └── ...
├── maintenance_log.md
├── README.md
└── stations.csv
```

The pipeline reads the supplied dataset without modifying its contents.

## 3. Requirements

- Python 3.10 or newer
- pip
- macOS, Linux or another supported Python environment

Python dependencies are listed in `requirements.txt`.

## 4. Installation and Execution

### Clone the repository

```bash
git clone https://github.com/pr1thvi16/Prithviraj-jagdale.git
cd Prithviraj-jagdale
```

### Create and activate a virtual environment

For macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Run the complete pipeline

The dataset path used for this submission is:

```bash
python -m src.cli /Users/prithvirajjagdale/Downloads/ridgeline_data_pack
```

The command analyses all available station data and writes the following files into the current working directory:

```text
flags.csv
analysis.json
```

### Additional execution options

Run with a custom output directory:

```bash
python -m src.cli /Users/prithvirajjagdale/Downloads/ridgeline_data_pack --out DIR
```

Run GPS-corrections-only mode:

```bash
python -m src.cli /Users/prithvirajjagdale/Downloads/ridgeline_data_pack --gps-corrections-only
```

In GPS-corrections-only mode, pressure and wind faults are excluded rather than corrected. Exactly repeated rows are still removed.

**Note:** The absolute dataset path above is specific to my Mac. When running on another machine, replace it with the location of the extracted dataset.

## 5. Running Tests

The project uses pytest for automated testing.

Run:

```bash
python -m pytest -q tests
```

To include the supplied-dataset test:

```bash
PACK=/Users/prithvirajjagdale/Downloads/ridgeline_data_pack python -m pytest -q tests
```

### Local verification

The implementation was executed against the supplied dataset.

Recorded results:

- 8 monitoring stations analysed.
- 21 flags generated.
- 9 exclude decisions.
- 5 correct decisions.
- 7 keep decisions.
- 58 tests passed.
- 1 test skipped.

The test run completed successfully in approximately 34.74 seconds.

## 6. Project Structure

```text
Prithviraj-jagdale/
│
├── src/
│   ├── cli.py
│   ├── pipeline.py
│   ├── config.py
│   ├── loader.py
│   ├── schema.py
│   ├── temporal.py
│   ├── gps.py
│   ├── physical.py
│   ├── sensors.py
│   ├── crossval.py
│   ├── network.py
│   ├── maintenance.py
│   ├── classify.py
│   ├── flags.py
│   ├── analysis.py
│   └── stats.py
│
├── tests/
├── ai_logs/
├── web/
├── requirements.txt
├── README.md
├── DECISIONS.md
├── VALIDATION.md
├── flags.csv
└── analysis.json
```

### Main modules

| Module | Responsibility |
|---|---|
| cli.py | Command-line interface |
| pipeline.py | Coordinates the complete checking pipeline |
| config.py | Stores detection thresholds |
| loader.py | Discovers and loads station files |
| schema.py | Validates input data structure |
| temporal.py | Detects clock offsets, gaps and duplicates |
| gps.py | Processes NMEA GPS records |
| physical.py | Checks physical measurement constraints |
| sensors.py | Detects spikes, flatlines and saturation |
| crossval.py | Performs cross-station comparisons |
| network.py | Aligns stations on a common time grid |
| maintenance.py | Parses maintenance records |
| classify.py | Assigns final exclude, correct or keep decisions |
| flags.py | Generates the CSV output |
| analysis.py | Generates the JSON analysis report |
| stats.py | Analyses runs and change points |

## 7. Data-Quality Checks

The checker uses several complementary methods.

### Temporal validation

- Detects incorrect logger clock offsets.
- Identifies off-grid timestamps.
- Detects missing observation periods.
- Identifies repeated records.

### GPS validation

- Parses NMEA RMC and GGA records.
- Checks GPS fix quality.
- Compares GPS-derived position with station metadata.
- Uses GPS altitude as supporting evidence for station identification.
- Determines logger clock offsets when GPS evidence is sufficient.

### Physical validation

- Checks measurement ranges.
- Identifies missing values.
- Validates rain gauge tip sizes.
- Detects irradiance measurements recorded at night.

### Individual sensor validation

- Detects isolated sensor spikes.
- Identifies flat-lined sensor readings.
- Detects humidity values pinned at saturation.

### Cross-station validation

- Detects pressure-level shifts.
- Identifies wind speed scaling and direction issues.
- Detects gradual sunshine-linked temperature bias.
- Identifies blocked rain gauges followed by sudden dumping.
- Distinguishes extreme but genuine weather events from sensor faults using neighbouring stations.

### Maintenance correlation

Maintenance records are used to annotate relevant findings.

They do not independently determine fault onset, trusted measurements or final classification decisions.

## 8. Output Files

### flags.csv

Contains the final data-quality decisions.

Columns:

```text
station_id,channel,start_utc,end_utc,issue,action,note
```

The channel identifies the affected measurement, `all` or `metadata`.

Start and end timestamps are expressed in UTC after any clock correction. Both endpoints are inclusive.

### analysis.json

Contains detailed analysis information, including:

- Observation counts.
- Data coverage.
- Missing data statistics.
- Flag summaries.
- Station-level and channel-level metrics.
- Supporting evidence.
- GPS statistics.
- Invalid rows.
- Maintenance correlations.
- Warnings.
- Detection thresholds.

Numeric corrections are recorded in the flag notes and in `analysis.json` under `flags[].correction`. They are not provided as separate numeric columns in `flags.csv`.

## 9. Decision Rules

The classification system follows three main principles.

**Exclude**

Used when measurements are considered unusable and sufficient evidence supports exclusion.

**Correct**

Used only when a deterministic, high-confidence correction is available, including:

- GPS-confirmed logger clock offsets.
- GPS-confirmed station positions.
- Confirmed pressure-level shifts.
- Wind scaling consistent with a known unit conversion.
- Removal of exactly repeated rows.

**Keep**

Used when observations are unusual but plausible, or when the available evidence is insufficient to justify a correction or exclusion.

Maintenance notes only provide supporting context. They do not determine classification decisions.

## 10. Handling Invalid or Missing Input

The system is designed to handle damaged or incomplete input files.

- An unusable station file receives an `exclude` flag for `all`, while the pipeline continues.
- Rows with an incorrect number of fields lose their measurements.
- Missing GPS data produces warnings and skips GPS-dependent checks.
- Missing `stations.csv` produces warnings and skips dependent checks.
- Missing maintenance logs produce warnings and skip maintenance correlation.
- Execution stops only when the dataset, its `data/` directory or all station files are unusable.

## 11. Limitations and Assumptions

The following limitations apply to the current implementation:

1. Cross-station checks require at least four stations and assume that most stations are healthy.
2. Detection thresholds are engineering choices and have not been calibrated using labelled fault data.
3. Slowly increasing temperature bias can be detected several days after it begins, so the exact onset remains uncertain.
4. Clock offsets cannot be reliably sized without usable GPS information.
5. The most common reporting interval is used as the common interval across stations.
6. Maintenance logs must follow the `YYYY-MM-DD  STATION  text` format.
7. Mixed logging intervals and very large datasets have not been fully tested.
8. The supplied synthetic packs share assumptions with the checker and therefore do not establish independent real-world generalisation.
9. The implementation has not yet been validated against a second independent real-world dataset.

## 12. Additional Deliverables

The repository also contains:

- `DECISIONS.md` – decision rationale and operational recommendations.
- `VALIDATION.md` – validation information.
- `flags.csv` – generated data-quality flags.
- `analysis.json` – detailed analysis output.

The report (`report.html` or `report.pdf`) is a separate deliverable.

---

**Submission:** Prithviraj Jagdale  
**Email:** prithviraj.jagdale@mitwpu.edu.in  
**Video Demonstration:** https://github.com/user-attachments/assets/f6bb50fe-b31a-48f6-a859-ef9d771250d6
