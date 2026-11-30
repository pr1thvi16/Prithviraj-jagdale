"""Damaged and missing files, GPS quality, duplicates, and the newer checks."""
import shutil
import numpy as np
import pandas as pd
import pytest
from src import pipeline, physical, temporal, gps, classify, crossval, analysis, flags as flagmod
from src.config import Config, CHANNELS
from src.flags import Finding
from src.loader import load_pack, PackError
from src.network import Network
from tests.synthetic import nmea

CFG = Config()
HEAD = "timestamp_utc," + ",".join(CHANNELS)


def idx(n):
    return pd.date_range("2025-06-01", periods=n, freq="10min")


def frame(n, **kw):
    base = dict(temp_c=5.0, rh_pct=50.0, pressure_hpa=900.0, wind_kmh=10.0, wind_dir_deg=100.0, rain_mm=0.0, ghi_wm2=0.0)
    base.update(kw)
    return pd.DataFrame(base, index=idx(n))


@pytest.fixture
def copy_pack(syn_pack, tmp_path):
    p = tmp_path / "pack"
    shutil.copytree(syn_pack[0], p)
    return p


def full_run(pack, tmp_path):
    res = pipeline.run(str(pack))
    out = tmp_path / "flags.csv"
    flagmod.write_flags(res.findings, out)
    analysis.write(analysis.build(res, str(out)), tmp_path / "analysis.json")
    return res


def test_optional_files_missing(copy_pack, tmp_path):
    shutil.rmtree(copy_pack / "gps")
    (copy_pack / "stations.csv").unlink()
    (copy_pack / "maintenance_log.md").unlink()
    res = full_run(copy_pack, tmp_path)
    assert any("stations.csv" in w for w in res.warnings) and any("no GPS" in w for w in res.warnings)
    assert not any(f.kind in ("clock", "position") for f in res.findings)


@pytest.mark.parametrize("content", [b"", HEAD.encode() + b"\n", b"a,b\n1,2\n", b"\x00\xff\xfe garbage", (HEAD + "\nbad,1,1,1,1,1,1,1\n").encode()])
def test_one_unusable_station_does_not_stop_the_run(copy_pack, tmp_path, content):
    (copy_pack / "data" / "N7.csv").write_bytes(content)
    res = full_run(copy_pack, tmp_path)
    assert [f.action for f in res.findings if f.station_id == "N7" and f.kind == "unusable"] == ["exclude"]
    assert any(f.station_id == "N2" for f in res.findings)


def test_damaged_rows_gps_and_sheet_survive(copy_pack, tmp_path):
    p = copy_pack / "data" / "N7.csv"
    lines = p.read_text().splitlines()
    lines[5] += ",extra,fields"
    lines[6] = lines[6].split(",")[0]
    lines[7] = '"' + lines[7]
    lines[8] = "2125-01-01 00:00,1,1,1,1,1,1,1"
    lines[9] = lines[9].split(",")[0] + ",inf,NaN,x,,,,"
    p.write_text("\n".join(lines))
    (copy_pack / "gps" / "N7.nmea").write_bytes(b"\x00\x01nonsense\n,$GPRMC\n2025-05-10 00:00:00,$GPGGA,*00\n")
    (copy_pack / "stations.csv").write_text("station_id,name,lat,lon\nN1,a,999,x\nN2,b\n")
    res = full_run(copy_pack, tmp_path)
    assert len(res.pack.bad_rows["N7"]) >= 4
    assert (res.net.grid.max() - res.net.grid.min()).days < 40
    assert any(f.station_id == "N7" and f.kind == "missing" for f in res.findings)


def test_all_stations_unusable_is_a_clear_error(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "A.csv").write_text("")
    with pytest.raises(PackError):
        load_pack(str(tmp_path))


def test_empty_channel_does_not_crash(copy_pack, tmp_path):
    p = copy_pack / "data" / "N7.csv"
    d = pd.read_csv(p)
    d["temp_c"] = np.nan
    d.to_csv(p, index=False)
    res = full_run(copy_pack, tmp_path)
    assert any(f.station_id == "N7" and f.channel == "temp_c" and f.kind == "missing" for f in res.findings)


def rmc(hhmm, true_hhmm):
    return f"2025-03-01 {hhmm}:00,{nmea(f'GPRMC,{true_hhmm}00.00,A,4000.0000,N,10500.0000,W,0.0,0.0,010325,,,A')}"


def test_poor_quality_fix_is_rejected():
    gga = nmea("GPGGA,100000.00,4000.0000,N,10500.0000,W,1,2,9.0,1000.0,M,-17.0,M,,")
    gl = gps.GpsLog([rmc("10:00", "1000"), f"2025-03-01 10:00:00,{gga}", rmc("11:00", "1100")])
    assert len(gl.valid_rmc) == 1 and len(gl.valid_gga) == 0


def test_single_clock_glitch_is_ignored():
    t = pd.Series(pd.date_range("2025-03-01 00:00", periods=60, freq="10min"))
    lines = [rmc(f"{h:02d}:00", f"{(h + 3 if h == 5 else h):02d}00") for h in range(10)]
    off, used, _ = temporal.row_offsets(t, gps.GpsLog(lines), 10, CFG)
    assert used and (off == 0).all()


@pytest.mark.parametrize("change,action", [(0.0, "correct"), (1.0, "exclude")])
def test_duplicate_action_depends_on_agreement(change, action):
    d = frame(20).rename_axis("tc").reset_index()
    rep = d.iloc[5:10].copy()
    rep["temp_c"] += change
    d = pd.concat([d, rep], ignore_index=True)
    d["file_row"] = np.arange(2, len(d) + 2)
    _, f, _ = temporal.dedupe_and_gaps("S", d, 10)
    assert [x.action for x in f] == [action]


def test_missing_run_does_not_bridge_a_gap():
    d = frame(20)
    d.iloc[8:12, 0] = np.nan
    d = d.drop(d.index[10])
    d = d.drop(d.index[10:13])
    runs = [f for f in physical.check("S", d, None, CFG, 10) if f.kind == "missing"]
    assert all(f.end < idx(20)[10] for f in runs)


def test_rain_resolution_is_kept_not_excluded():
    d = frame(30)
    d.iloc[3, 5], d.iloc[4, 5] = 0.4, 0.3
    f = physical.rain_resolution("S", d, CFG, 10)
    assert len(f) == 1 and f[0].action == "keep" and f[0].start == idx(30)[4]


@pytest.mark.parametrize("nights,findings", [(1, 1), (4, 1)])
def test_night_irradiance(nights, findings):
    d = frame(144 * 5)
    for k in range(nights):
        d.iloc[144 * k + 42:144 * k + 48, 6] = 200.0      # 07:00-08:00 UTC is local night at 105 W
    f = physical.night_irradiance("S", d, 40.0, -105.0, CFG, 10)
    assert len(f) == findings and f[0].action == "exclude"
    assert physical.night_irradiance("S", frame(144), 40.0, -105.0, CFG, 10) == []


def network(n, edit):
    rs = np.random.RandomState(3)
    frames = {s: frame(n) for s in "ABCDE"}
    for d in frames.values():
        d["temp_c"] += rs.normal(0, 0.2, n)
        d["wind_dir_deg"] = (100 + rs.normal(0, 5, n)) % 360
    edit(frames["A"])
    return Network(frames, 10)


def test_silent_gauge():
    net = network(300, lambda d: None)
    net.ch["rain_mm"].iloc[50:150, 1:] = 0.4
    f = crossval.rain_silent("A", net, CFG, 10)
    assert len(f) == 1 and f[0].window_samples == 100
    assert crossval.rain_silent("B", net, CFG, 10) == []


def test_vane_shift_is_kept():
    def edit(d):
        d.iloc[144 * 14:, 4] = 220.0
    f = crossval.vane_shift("A", network(144 * 21, edit), CFG, 10)
    assert len(f) == 1 and f[0].action == "keep" and f[0].start == idx(144 * 21)[144 * 14]


def test_abrupt_change_and_contextual_outlier():
    def edit(d):
        d.iloc[600:620, 0] += 15
    net = network(1000, edit)
    assert [x.start for x in crossval.abrupt_changes("A", net, CFG, 10)] == [idx(1000)[600], idx(1000)[620]]
    f = crossval.contextual_outliers("A", net, CFG, 10)
    assert len(f) == 1 and f[0].window_samples == 20 and f[0].action == "keep"
    short = network(1000, lambda d: d.__setitem__("temp_c", d.temp_c.where(d.index != d.index[600], 20.0)))
    assert crossval.contextual_outliers("A", short, CFG, 10) == []


def test_uncertain_position_is_not_corrected():
    f = Finding("S", "metadata", idx(2)[0], idx(2)[1], "x", "correct", "n", kind="position", confidence="medium", correction={})
    assert classify.finalize([f], CFG, [])[0].action == "keep"


def test_bias_onset_is_after_the_true_start(syn_result, syn_pack):
    truth = next(t for t in syn_pack[1] if t["kind"] == "radiation_bias")
    f = next(f for f in syn_result.findings if f.kind == "radiation_bias")
    assert pd.Timedelta(0) <= f.start - truth["start"] <= pd.Timedelta("96h")
