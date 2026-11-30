"""End-to-end tests: synthetic unseen pack with known faults, determinism, schema, read-only behaviour, CLI."""
import hashlib
import json
import os
import subprocess
import sys
import numpy as np
import pandas as pd
import pytest
from src import pipeline, analysis, flags as flagmod
from src.loader import load_pack, PackError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISSUE = {"clock": "clock wrong", "pressure_step": "pressure level", "wind_scale": "wind speed", "radiation_bias": "warm bias", "stuck": "stuck",
         "rh_pinned": "pinned", "spike": "spike", "gap": "gap in records", "duplicate": "repeated rows", "rain_clog": "rain gauge", "position": "position"}
TOL = {"clock": "20min", "pressure_step": "20min", "wind_scale": "3h", "stuck": "20min", "rh_pinned": "20min", "spike": "0min", "gap": "0min",
       "duplicate": "0min", "rain_clog": "36h", "radiation_bias": "48h", "position": "400D"}
WANT_ACTION = {"clock": "correct", "pressure_step": "correct", "position": "correct", "duplicate": "correct"}


def run_cli(pack, out, *extra, cwd=ROOT):
    return subprocess.run([sys.executable, "-m", "src.cli", pack, "--out", out, "--quiet", *extra], cwd=cwd, capture_output=True, text=True)


def tree_hash(root):
    h = hashlib.sha256()
    for dp, _, fs in sorted(os.walk(root)):
        for f in sorted(fs):
            p = os.path.join(dp, f)
            h.update(p.encode())
            h.update(open(p, "rb").read())
    return h.hexdigest()


# ---------------------------------------------------------------- ground truth on the unseen pack
def test_every_injected_fault_is_found_with_a_sensible_action(syn_result, syn_pack):
    _, truth = syn_pack
    fl = [f for f in syn_result.findings if f.action != "keep"]
    missed = []
    for t in truth:
        hits = [f for f in fl if f.station_id == t["station"] and ISSUE[t["kind"]] in f.issue.lower() and abs(f.start - t["start"]) <= pd.Timedelta(TOL[t["kind"]])]
        if not hits:
            missed.append(t["kind"] + "@" + t["station"])
            continue
        if t["kind"] in WANT_ACTION:
            assert hits[0].action == WANT_ACTION[t["kind"]], t
    assert not missed, f"missed: {missed}"


def test_non_unit_wind_change_is_excluded_not_corrected(syn_result):
    n5 = [f for f in syn_result.findings if f.station_id == "N5" and f.channel == "wind_kmh" and f.kind == "wind_scale"]
    assert n5 and all(f.action == "exclude" for f in n5)


def test_unit_wind_change_and_pressure_step_have_the_right_correction(syn_result):
    w = next(f for f in syn_result.findings if f.station_id == "N2" and f.kind == "wind_scale")
    p = next(f for f in syn_result.findings if f.station_id == "N2" and f.kind == "pressure_step")
    assert w.action == "correct" and w.correction["value"] == pytest.approx(3.6, abs=0.01)
    assert p.action == "correct" and p.correction["value"] == pytest.approx(5.0, abs=0.5)
    c = next(f for f in syn_result.findings if f.station_id == "N1" and f.kind == "clock")
    assert c.correction["value"] == -120 and "subtract 2.00 h" in c.note


def test_clean_station_raises_no_fault_flags(syn_result):
    assert [f for f in syn_result.findings if f.station_id == "N7" and f.action != "keep"] == []


def test_no_unexplained_flags_on_unseen_pack(syn_result, syn_pack):
    """Precision: every non-keep flag must correspond to an injected fault."""
    _, truth = syn_pack
    for f in syn_result.findings:
        if f.action == "keep":
            continue
        assert any(t["station"] == f.station_id and ISSUE[t["kind"]] in f.issue.lower() for t in truth), (f.station_id, f.issue, f.start)


def test_keep_flags_are_never_inside_a_bad_window(syn_result):
    bad = [f for f in syn_result.findings if f.action != "keep"]
    for k in (f for f in syn_result.findings if f.action == "keep"):
        assert not any(b.station_id == k.station_id and b.channel in (k.channel, "all") and b.start <= k.end and b.end >= k.start for b in bad)


# ---------------------------------------------------------------- outputs
def test_flags_csv_and_analysis_schema(syn_pack, tmp_path):
    r = run_cli(syn_pack[0], str(tmp_path))
    assert r.returncode == 0, r.stderr
    d = pd.read_csv(tmp_path / "flags.csv", keep_default_na=False)
    assert list(d.columns) == ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
    assert set(d.action) <= {"exclude", "correct", "keep"}
    ok_ch = {"temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2", "all", "metadata"}
    assert set(d.channel) <= ok_ch
    ts = pd.to_datetime(d.start_utc, format="%Y-%m-%d %H:%M"), pd.to_datetime(d.end_utc, format="%Y-%m-%d %H:%M")
    assert (ts[1] >= ts[0]).all()
    assert d.note.str.len().gt(0).all() and not d.note.str.contains("\n").any()
    a = json.load(open(tmp_path / "analysis.json"))                  # allow_nan=False in the writer: valid strict JSON
    assert set(a) >= {"meta", "config", "warnings", "network", "stations", "flags", "outputs", "utc_offset_inference"}
    assert a["meta"]["stations"] == 7 and set(a["stations"]) == {f"N{i}" for i in range(1, 8)}
    st = a["stations"]["N6"]
    assert st["rows"]["missing_stamps"] == 30 and st["rows"]["duplicate_rows"] == 144
    assert set(st["channels"]) == {"temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"}
    assert all(0 <= c["usable_pct"] <= 100 for s in a["stations"].values() for c in s["channels"].values())
    assert a["stations"]["N7"]["channels"]["temp_c"]["usable_pct"] == 100.0
    assert a["outputs"]["flags_csv_sha256"] == hashlib.sha256((tmp_path / "flags.csv").read_bytes()).hexdigest()
    assert len(a["flags"]) == len(d) and all("confidence" in f for f in a["flags"])


def test_output_is_deterministic(syn_pack, tmp_path):
    outs = []
    for i in range(2):
        o = tmp_path / f"run{i}"
        assert run_cli(syn_pack[0], str(o)).returncode == 0
        outs.append(((o / "flags.csv").read_bytes(), (o / "analysis.json").read_bytes()))
    assert outs[0] == outs[1]


def test_supplied_data_is_never_modified(syn_pack, tmp_path):
    before = tree_hash(syn_pack[0])
    assert run_cli(syn_pack[0], str(tmp_path)).returncode == 0
    assert tree_hash(syn_pack[0]) == before


def test_cli_refuses_to_write_inside_the_pack(syn_pack):
    r = subprocess.run([sys.executable, "-m", "src.cli", syn_pack[0], "--out", os.path.join(syn_pack[0], "data")], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "refusing" in r.stderr


def test_cli_writes_to_current_directory_by_default(syn_pack, tmp_path):
    r = subprocess.run([sys.executable, "-m", "src.cli", syn_pack[0], "--quiet"], cwd=tmp_path, capture_output=True, text=True, env={**os.environ, "PYTHONPATH": ROOT})
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "flags.csv").exists() and (tmp_path / "analysis.json").exists()


def test_gps_corrections_only_mode(syn_pack, tmp_path):
    assert run_cli(syn_pack[0], str(tmp_path), "--gps-corrections-only").returncode == 0
    d = pd.read_csv(tmp_path / "flags.csv")
    assert set(d[d.action == "correct"].issue) == {"logger clock wrong", "install-sheet position disagrees with GPS", "repeated rows"}
    assert (d[d.issue.isin(["pressure level shifted", "wind speed scale changed"])].action == "exclude").all()


# ---------------------------------------------------------------- loader edge cases
def test_missing_data_folder_is_a_clear_error(tmp_path):
    pack = tmp_path / "pack"
    pack.mkdir()
    with pytest.raises(PackError):
        load_pack(str(pack))
    r = run_cli(str(pack), str(tmp_path / "out"))
    assert r.returncode != 0 and "error" in r.stderr


def test_station_files_are_discovered_dynamically(tmp_path):
    (tmp_path / "data").mkdir()
    rows = "timestamp_utc,temp_c,rh_pct,pressure_hpa,wind_kmh,wind_dir_deg,rain_mm,ghi_wm2\n" + "".join(
        f"2025-01-01 {h:02d}:{m:02d},5,50,900,3,100,0,0\n" for h in range(2) for m in range(0, 60, 10))
    (tmp_path / "data" / "ZZ9.csv").write_text(rows)
    (tmp_path / "stations.csv").write_text("station_id,name,lat,lon,elevation_m\nQQ1,ghost,40,-105,1000\n")
    p = load_pack(str(tmp_path))
    assert list(p.data) == ["ZZ9"] and any("not listed" in w for w in p.warnings) and any("no data file" in w for w in p.warnings)


def test_malformed_cells_and_few_stations_do_not_crash(tmp_path):
    root, tmp_path = tmp_path, tmp_path / "pack"
    tmp_path.mkdir()
    (tmp_path / "data").mkdir()
    lines = ["timestamp_utc,temp_c,rh_pct,pressure_hpa,wind_kmh,wind_dir_deg,rain_mm,ghi_wm2"]
    for i in range(60):
        t = pd.Timestamp("2025-01-01") + pd.Timedelta(minutes=10 * i)
        lines.append(f"{t:%Y-%m-%d %H:%M},5,50,900,3,100,0,0")
    lines[10] = "not-a-time,5,50,900,3,100,0,0"
    lines[20] = lines[20].replace(",5,50,", ",abc,50,", 1)
    (tmp_path / "data" / "A1.csv").write_text("\n".join(lines) + "\n")
    (tmp_path / "stations.csv").write_text("station_id,name,lat,lon,elevation_m,logger_interval_min\nA1,x,40,-105,1000,10\n")
    out = root / "out"
    assert run_cli(str(tmp_path), str(out)).returncode == 0
    d = pd.read_csv(out / "flags.csv")
    assert (d.issue == "unparseable timestamp").any()
    a = json.load(open(out / "analysis.json"))
    assert any("cross-station checks" in w for w in a["warnings"]) and any("malformed" in w for w in a["warnings"])


# ---------------------------------------------------------------- supplied Ridgeline pack (skipped unless PACK is set)
PACK = os.environ.get("PACK")


@pytest.mark.skipif(not PACK, reason="set PACK=/path/to/ridgeline_data_pack to run")
def test_supplied_pack_findings(tmp_path):
    before = tree_hash(PACK)
    assert run_cli(PACK, str(tmp_path)).returncode == 0
    assert tree_hash(PACK) == before
    d = pd.read_csv(tmp_path / "flags.csv")
    g = lambda s, ch, issue: d[(d.station_id == s) & (d.channel == ch) & d.issue.str.contains(issue)]
    r = g("S06", "all", "clock").iloc[0];            assert (r.start_utc, r.end_utc, r.action) == ("2025-03-24 16:10", "2025-04-11 23:50", "correct")
    r = g("S02", "pressure_hpa", "shifted").iloc[0]; assert r.start_utc == "2025-03-21 17:20" and r.action == "correct"
    r = g("S07", "wind_kmh", "scale").iloc[0];       assert r.start_utc == "2025-03-26 15:40" and "multiply by 3.6" in r.note
    r = g("S05", "rh_pct", "pinned").iloc[0];        assert (r.start_utc, r.end_utc, r.action) == ("2025-03-07 12:00", "2025-03-11 00:00", "exclude")
    r = g("S03", "temp_c", "stuck").iloc[0];         assert (r.start_utc, r.end_utc) == ("2025-03-18 06:00", "2025-03-21 14:00")
    assert sorted(g("S03", "temp_c", "spike").start_utc) == ["2025-03-05 14:20", "2025-03-12 03:40", "2025-04-02 22:10", "2025-04-08 09:50"]
    r = g("S08", "all", "gap").iloc[0];              assert (r.start_utc, r.end_utc) == ("2025-03-16 14:00", "2025-03-18 01:30")
    r = g("S08", "all", "repeated rows").iloc[0];        assert (r.start_utc, r.end_utc) == ("2025-04-05 00:00", "2025-04-05 23:50")
    r = g("S04", "rain_mm", "rain gauge").iloc[0];   assert r.end_utc == "2025-04-02 16:30" and r.action == "exclude"
    r = g("S04", "temp_c", "daytime warm bias").iloc[0];     assert r.action == "exclude" and r.end_utc == "2025-04-11 23:50"
    assert len(g("S05", "metadata", "position")) == 1
    assert (d[d.station_id == "S01"].action == "keep").all()          # the ridge-top station has no fault flags
    assert not ((d.station_id == "S06") & (d.channel == "all") & d.issue.str.contains("duplicate|gap")).any()   # clock step is not 'duplicates'
