"""All thresholds in one place. They are written to analysis.json so every run is auditable."""
from dataclasses import dataclass, field, asdict

CHANNELS = ["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"]
TS_FORMAT = "%Y-%m-%d %H:%M"
ACTIONS = ("exclude", "correct", "keep")
FLAG_COLUMNS = ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]

# Values that instruments commonly emit as error codes (only flagged when the sample is also an outlier).
SENTINELS = {
    "temp_c": (-40.0, 85.0, -99.0, -127.0, 127.0, -999.0, 999.0, -9999.0, 9999.0),
    "rh_pct": (-99.0, -999.0, 999.0, 9999.0),
    "pressure_hpa": (0.0, -999.0, 999.0, 9999.0),
    "wind_kmh": (-99.0, -999.0, 999.0, 9999.0),
    "ghi_wm2": (-99.0, -999.0, 9999.0),
}
# (factor, meaning). Used to decide whether a wind-scale change is a recognisable unit change.
UNIT_FACTORS = ((3.6, "m/s logged as km/h"), (1 / 3.6, "km/h logged as m/s"),
                (1.609344, "mph logged as km/h"), (1 / 1.609344, "km/h logged as mph"),
                (1.852, "knots logged as km/h"), (1 / 1.852, "km/h logged as knots"))


@dataclass
class Config:
    default_interval_min: int = 10
    allowed_corrections: tuple = ("clock", "position", "elevation", "duplicate", "pressure_step", "wind_scale")
    min_network_stations: int = 4          # cross-station checks need at least this many stations
    # physical limits
    temp_limits: tuple = (-60.0, 60.0)
    rh_max: float = 100.0
    wind_max_kmh: float = 150.0
    rain_max_per_interval_mm: float = 30.0
    ghi_max: float = 1400.0
    pressure_window_hpa: float = 60.0      # allowed distance from standard atmosphere at the station elevation
    pressure_abs_limits: tuple = (300.0, 1100.0)
    missing_run_min_samples: int = 1
    rain_tip_mm: float = 0.2
    ghi_night_max: float = 25.0            # W/m2 allowed when the sun is well below the horizon
    ghi_night_elevation_deg: float = -6.0
    ghi_night_persistent_nights: int = 3
    timestamp_max_days_from_median: int = 400
    # spikes
    spike_thresholds: dict = field(default_factory=lambda: {"temp_c": 8.0, "pressure_hpa": 6.0, "rh_pct": 45.0})
    spike_max_len: int = 2
    # flatlines (samples)
    stuck_min_samples: dict = field(default_factory=lambda: {"temp_c": 36, "pressure_hpa": 36, "wind_dir_deg": 72, "wind_kmh": 24})
    rh_pinned_level: float = 99.0
    rh_pinned_min_samples: int = 36
    rh_neighbour_saturation_share: float = 0.35
    # GPS
    clock_tolerance_min: float = 2.0
    clock_min_fixes: int = 5
    clock_min_run_fixes: int = 3           # shorter runs of a different offset are treated as receiver glitches
    gps_min_satellites: int = 4
    gps_max_hdop: float = 5.0
    gps_max_offset_days: float = 7.0       # larger logger/GPS differences are treated as a bad GPS date
    position_tolerance_km: float = 1.0
    elevation_tolerance_m: float = 50.0
    # level shift / scale / bias
    shift_min_segment_samples: int = 144
    pressure_min_step_hpa: float = 1.5
    pressure_high_conf_step_hpa: float = 2.0
    scale_min_segment_samples: int = 432
    scale_min_log_delta: float = 0.3
    scale_unit_tolerance: float = 0.05
    scale_corr_tolerance: float = 0.15
    bias_min_effect_c_per_kwm2: float = 2.5
    bias_max_sse_ratio: float = 0.65
    bias_onset_window_days: int = 5
    bias_onset_floor_c: float = 1.0
    # rain
    clog_dump_floor_mm: float = 3.0
    clog_dump_factor: float = 3.0
    silent_min_neighbour_mm: float = 15.0
    silent_min_wet_samples: int = 24
    # contextual outliers / abrupt changes (reported as keep: unusual, not proven faulty)
    abrupt_thresholds: dict = field(default_factory=lambda: {"temp_c": 8.0, "pressure_hpa": 6.0})
    outlier_thresholds: dict = field(default_factory=lambda: {"temp_c": 10.0, "pressure_hpa": 5.0})
    outlier_min_z: float = 6.0
    outlier_min_samples: int = 3
    vane_min_shift_deg: float = 45.0
    vane_min_days: int = 5
    vane_min_wind_kmh: float = 5.0
    # sunlight
    ghi_dark_ratio: float = 0.2
    ghi_dark_min_samples: int = 12
    ghi_daily_ratio: float = 0.5
    ghi_daily_min_days: int = 3
    # keep (real extremes)
    keep_min_z: float = 3.0
    keep_neighbour_share: float = 0.75
    keep_max_per_channel: int = 2
    # solar-noon clock cross-check
    solar_clock_flag_min: float = 45.0

    def as_dict(self):
        return asdict(self)
