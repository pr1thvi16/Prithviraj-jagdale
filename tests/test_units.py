"""Unit tests for individual modules (no data pack needed)."""
import numpy as np
import pandas as pd
import pytest
from src.config import Config
from src import gps, temporal, physical, sensors, classify, maintenance, stats
from src.flags import Finding, write_flags, validate
from src.network import Network
from tests.synthetic import nmea

CFG = Config()
T = lambda s: pd.Timestamp(s)


def frame(vals, start="2025-01-01 00:00", col="temp_c"):
    idx = pd.date_range(start, periods=len(vals), freq="10min")
    df = pd.DataFrame(np.nan, index=idx, columns=["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"])
    df[col] = vals
    return df


# ---- GPS
def test_checksum_valid_and_invalid():
    good = nmea("GPRMC,000000.00,A,3953.6752,N,10533.8904,W,0.0,0.0,010325,,,A")
    assert gps.checksum_ok(good) is True
    assert gps.checksum_ok(good[:-1] + ("0" if good[-1] != "0" else "1")) is False
    assert gps.checksum_ok("$GPRMC,no,checksum") is None


def test_gps_parse_validity_and_offset():
    ok = nmea("GPRMC,120000.00,A,3953.6752,N,10533.8904,W,0.0,0.0,010325,,,A")
    void = nmea("GPRMC,130000.00,V,,,,,,,010325,,,N")
    badsum = ok[:-1] + ("0" if ok[-1] != "0" else "1")
    gga = nmea("GPGGA,120000.00,3953.6752,N,10533.8904,W,1,7,1.4,2910.0,M,-17.0,M,,")
    gl = gps.GpsLog([f"2025-03-01 12:00:01,{ok}", f"2025-03-01 13:00:01,{void}", f"2025-03-01 14:00:01,{badsum}", f"2025-03-01 12:00:01,{gga}", "garbage"])
    s = gl.summary()
    assert s["rmc"] == 3 and s["rmc_void"] == 1 and s["valid_fixes"] == 1 and s["checksum_failures"] == 1 and s["malformed"] == 1
    assert s["fix_quality_counts"] == {"1": 1} and s["satellites"]["median"] == 7
    assert gl.valid_rmc.off_min.iloc[0] == 0
    assert abs(gl.valid_rmc.lat.iloc[0] - (39 + 53.6752 / 60)) < 1e-9 and gl.valid_rmc.lon.iloc[0] < 0


def test_position_finding_only_when_far():
    lines = []
    for h in range(30):
        lines.append(f"2025-03-01 {h % 24:02d}:00:01,{nmea(f'GPRMC,{h % 24:02d}0000.00,A,4000.0000,N,10500.0000,W,0.0,0.0,010325,,,A')}")
    gl = gps.GpsLog(lines)
    near = pd.Series({"lat": 40.0, "lon": -105.0, "elevation_m": 1000.0})
    far = pd.Series({"lat": 40.2, "lon": -105.0, "elevation_m": 1000.0})
    assert gps.position_findings("S", near, gl, CFG) == []
    f = gps.position_findings("S", far, gl, CFG)
    assert len(f) == 1 and f[0].channel == "metadata" and f[0].action == "correct"


# ---- clock
def test_clock_step_back_is_corrected_from_gps():
    # logger stamps 10:00..12:00 then reboots 6 h behind: 06:10..
    t = list(pd.date_range("2025-03-01 10:00", periods=13, freq="10min")) + list(pd.date_range("2025-03-01 06:10", periods=20, freq="10min"))
    d = pd.DataFrame({"t": t, "file_row": np.arange(len(t)) + 2, "_ts_missing": False})
    lines = []
    for k in range(7):   # fixes before the reboot: offset 0 (logger 10:00.. true 10:00..)
        lines.append(f"2025-03-01 {10 + k % 3:02d}:{k * 10 % 60:02d}:01,{nmea('GPRMC,%s00.00,A,4000.0000,N,10500.0000,W,0.0,0.0,010325,,,A' % ('1%d' % (0 + k % 3) + '%02d' % (k * 10 % 60)))}")
    # fixes after the reboot: logger 06:xx, true time 12:xx -> offset -360
    for k in range(8):
        lines.append(f"2025-03-01 06:{k * 10 % 60:02d}:01,{nmea('GPRMC,12%02d00.00,A,4000.0000,N,10500.0000,W,0.0,0.0,010325,,,A' % (k * 10 % 60))}")
    gl = gps.GpsLog(lines)
    off, used, n = temporal.row_offsets(d.t, gl, 10, CFG)
    assert used and set(off[:13]) == {0.0} and set(off[13:]) == {-360.0}


# ---- gaps and duplicates
def test_gaps_and_duplicates():
    t = list(pd.date_range("2025-01-01", periods=10, freq="10min")) + list(pd.date_range("2025-01-01 03:00", periods=5, freq="10min")) + list(pd.date_range("2025-01-01 00:00", periods=3, freq="10min"))
    d = pd.DataFrame({"tc": t, "file_row": np.arange(len(t)) + 2})
    for c in ["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"]:
        d[c] = 1.0
    clean, f, info = temporal.dedupe_and_gaps("S", d, 10)
    kinds = {x.kind: x for x in f}
    assert info["duplicate_rows"] == 3 and kinds["duplicate"].evidence["identical"] is True
    assert kinds["gap"].start == T("2025-01-01 01:40") and kinds["gap"].end == T("2025-01-01 02:50")
    assert clean.index.is_unique


# ---- ranges
def test_ranges_flag_only_violations():
    df = frame([5.0, 5.2, 85.0, 5.1, 5.0, -80.0])
    df["rh_pct"] = [50, 101, 100, 99, 50, 50]
    f = physical.check("S", df, pd.Series({"elevation_m": 1000.0}), CFG, 10)
    got = {(x.channel, x.start) for x in f if x.kind == "range"}
    assert ("temp_c", df.index[2]) in got and ("temp_c", df.index[5]) in got and ("rh_pct", df.index[1]) in got
    assert ("rh_pct", df.index[2]) not in got                      # exactly 100 is legal


def test_pressure_range_uses_elevation():
    df = frame([900.0] * 5, col="pressure_hpa")
    assert any(x.channel == "pressure_hpa" for x in physical.check("S", df, pd.Series({"elevation_m": 3000.0}), CFG, 10))   # std ~700
    assert not any(x.channel == "pressure_hpa" for x in physical.check("S", df, pd.Series({"elevation_m": 1000.0}), CFG, 10))


def test_every_missing_run_is_reported_once():
    df = frame([1.0] * 20)
    df.iloc[3:10, 0] = np.nan                                       # 7 >= 6 -> flagged
    df.iloc[14:16, 0] = np.nan                                      # 2 -> ignored
    df[[c for c in df.columns if c != "temp_c"]] = 1.0
    f = [x for x in physical.check("S", df, None, CFG, 10) if x.kind == "missing" and x.channel == "temp_c"]
    assert [x.window_samples for x in f] == [7, 2]


# ---- spikes and flatlines
def test_spike_isolated_only_and_sentinel_labelled():
    v = np.full(40, 10.0); v[10] = -40.0; v[20:26] = 40.0          # single sample vs 6-sample plateau
    f = sensors.spikes("S", frame(v), CFG, {"temp_c": (-40.0, 85.0)})
    assert [x.start for x in f] == [frame(v).index[10]] and "error code" in f[0].note


def _net(n=300, stuck=None):
    rs = np.random.RandomState(0)
    base = 10 + 5 * np.sin(np.arange(n) / 20)
    frames = {}
    for i, s in enumerate(["A", "B", "C", "D", "E"]):
        d = frame(base + rs.normal(0, 0.1, n) + i)
        for c in d.columns[1:]:
            d[c] = 1.0
        frames[s] = d
    if stuck:
        frames["A"].iloc[stuck[0]:stuck[1], 0] = 3.3
    return Network(frames, 10)


def test_flatline_detects_stuck_only_when_neighbours_move():
    net = _net(stuck=(100, 160))
    f = sensors.flatlines("A", net.station("A"), net, CFG)
    assert any(x.kind == "stuck" and x.channel == "temp_c" and x.window_samples == 60 for x in f)
    assert not any(x.kind == "stuck" for x in sensors.flatlines("B", net.station("B"), net, CFG))


def test_flatline_ignores_flat_neighbours():
    frames = {s: frame(np.full(100, 7.0)) for s in "ABCDE"}
    for d in frames.values():
        for c in d.columns[1:]:
            d[c] = 1.0
    net = Network(frames, 10)
    assert sensors.flatlines("A", net.station("A"), net, CFG) == []


def test_rh_saturation_real_fog_is_not_flagged():
    n = 120
    frames = {}
    for s in "ABCDE":
        d = frame(np.full(n, 8.0)); d["rh_pct"] = 60.0; d.iloc[20:80, 2 - 1] = 100.0   # everyone saturated together
        for c in ("pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"):
            d[c] = 1.0
        frames[s] = d
    net = Network(frames, 10)
    assert not any(x.kind == "rh_pinned" for x in sensors.flatlines("A", net.station("A"), net, CFG))
    net.ch["rh_pct"].iloc[20:80, 1:] = 50.0            # now only A is saturated
    assert any(x.kind == "rh_pinned" for x in sensors.flatlines("A", net.station("A"), net, CFG))


# ---- stats
def test_best_split_and_segments():
    x = np.r_[np.zeros(200), np.full(200, 5.0)] + np.random.RandomState(1).normal(0, .1, 400)
    k, delta, _ = stats.best_split(x, 50)
    assert abs(k - 200) <= 2 and abs(delta - 5) < .1
    assert len(stats.segments_by_shift(x, 50, 1.0)) == 2
    assert len(stats.segments_by_shift(np.random.RandomState(2).normal(0, .1, 400), 50, 1.0)) == 1


# ---- classifier
def F(**kw):
    d = dict(station_id="S", channel="temp_c", start=T("2025-01-01 00:00"), end=T("2025-01-01 02:00"), issue="x", action="exclude", note="n", kind="range")
    d.update(kw)
    return Finding(**d)


def test_classifier_downgrades_weak_corrections():
    weak = F(channel="wind_kmh", action="correct", kind="wind_scale", confidence="medium", correction={"type": "scale", "value": 3.6})
    strong = F(channel="pressure_hpa", action="correct", kind="pressure_step", confidence="high", correction={"type": "offset", "value": -5})
    out = classify.finalize([weak, strong], CFG, [])
    by = {f.kind: f for f in out}
    assert by["wind_scale"].action == "exclude" and "withheld" in by["wind_scale"].note and by["wind_scale"].correction is None
    assert by["pressure_step"].action == "correct"


def test_classifier_can_switch_value_corrections_off():
    cfg = Config(allowed_corrections=("clock", "position", "elevation"))
    strong = F(channel="pressure_hpa", action="correct", kind="pressure_step", confidence="high")
    assert classify.finalize([strong], cfg, [])[0].action == "exclude"


def test_classifier_merges_contained_and_drops_contradicting_keep():
    big = F(issue="stuck", kind="stuck", end=T("2025-01-01 10:00"))
    small = F(issue="range", kind="range", start=T("2025-01-01 03:00"), end=T("2025-01-01 03:00"))
    keep = F(issue="extreme", kind="extreme", action="keep", start=T("2025-01-01 04:00"), end=T("2025-01-01 05:00"))
    other = F(station_id="T", issue="range", kind="range", start=T("2025-01-01 03:00"), end=T("2025-01-01 03:00"))
    out = classify.finalize([big, small, keep, other], CFG, [])
    assert [(f.station_id, f.kind) for f in out] == [("S", "stuck"), ("T", "range")]


def test_classifier_identical_windows_prefers_stronger_explanation():
    a = F(kind="range", issue="range"); b = F(kind="spike", issue="spike")
    assert [f.kind for f in classify.finalize([a, b], CFG, [])] == ["spike"]


def test_notes_end_with_single_full_stop_and_no_newline():
    out = classify.finalize([F(note="one thing\nand another.")], CFG, [])
    assert out[0].note == "one thing and another." and "\n" not in out[0].note


# ---- schema
def test_flags_csv_schema(tmp_path):
    p = tmp_path / "flags.csv"
    write_flags([F(note='has, a comma and "quotes"')], p)
    d = pd.read_csv(p)
    assert list(d.columns) == ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
    assert d.start_utc.iloc[0] == "2025-01-01 00:00" and d.note.iloc[0] == 'has, a comma and "quotes"'


def test_invalid_findings_are_rejected():
    with pytest.raises(ValueError):
        validate(F(action="delete"))
    with pytest.raises(ValueError):
        validate(F(start=T("2025-01-02"), end=T("2025-01-01")))


# ---- maintenance log
def test_log_parse_hour_and_utc_offset():
    log = maintenance.parse_log("2025-03-21  S02  Swapped the board (around 11 am). Done.\nnot a line\n2025-03-22  ZZ  unknown station\n", {"S02"})
    assert len(log) == 1 and log[0].local_hour == 11
    f = F(station_id="S02", evidence={"event_utc": T("2025-03-21 17:20")})
    est = maintenance.infer_utc_offset([f], log)
    assert est["median_offset_h"] == pytest.approx(6.33, abs=0.01)
    assert maintenance.hint(log[0]).count(".") == 0 and "S02" not in maintenance.hint(log[0])
