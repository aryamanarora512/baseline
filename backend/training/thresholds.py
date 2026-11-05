"""Training-zone anchors (FTP, threshold heart rate, maximum heart rate) and the
ride markers that show how they're changing.

Pure functions: recorded samples and the athlete's settings go in, plain dicts
come out. Conventions (also in docs/METRICS.md):
- The athlete sets FTP, threshold heart rate, and maximum heart rate. Baseline
  never changes them. It can *suggest* an estimate from recent rides (for FTP, see
  ftp_estimate.py); it's saved only if the athlete chooses to use it.
- Markers are measured on rides with recorded samples. A ride without enough
  data for a marker is counted and left out, never drawn as 0.
- Heart rate of 0 is a dropout, not a heartbeat, and is treated as missing.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from . import ftp_estimate, ride_analysis

CALCULATION_VERSION = "thresholds-1"
RANGES = {"3m": 92, "6m": 183, "1y": 366, "all": None}
RANGE_LABELS = {"3m": "last 3 months", "6m": "last 6 months", "1y": "last year", "all": "all time"}
DEFAULT_RANGE = "6m"

POWER_AT_HR_DEFAULT = 160
POWER_AT_HR_BAND = 3  # ± bpm around the target
POWER_AT_HR_MIN_S = 5 * 60
ZONE2_MIN_S = 10 * 60
ESTIMATE_WINDOW_DAYS = {"ftp": ftp_estimate.WINDOW_DAYS, "threshold_hr": 42, "max_hr": 365}


@dataclass(frozen=True)
class Ride:
    activity_id: int
    local_date: date
    name: str
    offsets: list[float]
    power: list | None
    heart_rate: list | None


def _paired(p_seg, h_seg):
    """(power, heart rate) for every second where both were recorded and the rider pedalled."""
    return [(p, h) for ps, hs in zip(p_seg, h_seg) for p, h in zip(ps.values, hs.values)
            if p is not None and h is not None and p > 0]


def ride_markers(ride: Ride, *, hr_target: int, threshold_hr: int | None) -> dict[str, float | None]:
    """Every marker for one ride; None where the ride doesn't have the data."""
    heart_rate = [h if h else None for h in ride.heart_rate] if ride.heart_rate else None
    p_seg = ride_analysis.resample(ride.offsets, ride.power) if ride.power else None
    h_seg = ride_analysis.resample(ride.offsets, heart_rate) if heart_rate else None
    markers: dict[str, float | None] = {
        "best_20min": ride_analysis.peak(p_seg, 1200) if p_seg else None,
        "best_5min": ride_analysis.peak(p_seg, 300) if p_seg else None,
        "power_at_hr": None,
        "zone2_power": None,
        "hr_20min": ride_analysis.peak(h_seg, 1200) if h_seg else None,
        # A 5-second average, so a single spike from a strap losing contact doesn't count.
        "max_hr": ride_analysis.peak(h_seg, 5) if h_seg else None,
        "power_by_hr": ride_analysis.power_by_heart_rate(p_seg, h_seg) if p_seg and h_seg else {},
    }
    if p_seg and h_seg:
        pairs = _paired(p_seg, h_seg)
        near = [p for p, h in pairs if abs(h - hr_target) <= POWER_AT_HR_BAND]
        if len(near) >= POWER_AT_HR_MIN_S:
            markers["power_at_hr"] = sum(near) / len(near)
        if threshold_hr:
            low, high = ride_analysis.HR_ZONES[0][2] * threshold_hr, ride_analysis.HR_ZONES[1][2] * threshold_hr
            zone2 = [p for p, h in pairs if low <= h < high]
            if len(zone2) >= ZONE2_MIN_S:
                markers["zone2_power"] = sum(zone2) / len(zone2)
    return markers


@dataclass(frozen=True)
class Marker:
    key: str
    label: str
    unit: str
    definition: str
    missing: str  # why a ride has no value


def markers_for(metric: str, hr_target: int, threshold_hr: int | None) -> list[Marker]:
    if metric == "ftp":
        return [
            Marker("best_20min", "Best 20-minute power", "W",
                   "Highest average power over any 20 minutes of continuous recording in the ride. FTP is often "
                   "estimated as 95% of an all-out 20 minutes, so this rising usually means FTP is too.",
                   "No 20 minutes of continuous power."),
            Marker("best_5min", "Best 5-minute power", "W",
                   "Highest average power over any 5 minutes: your top-end aerobic power (VO2max efforts).",
                   "No 5 minutes of continuous power."),
            Marker("power_at_hr", f"Power at {hr_target} bpm", "W",
                   f"Average power during every second your heart rate was within {POWER_AT_HR_BAND} bpm of "
                   f"{hr_target}, from rides with at least {POWER_AT_HR_MIN_S // 60} minutes there. More power for the "
                   "same heart rate means better aerobic fitness. Heat, fatigue, and caffeine shift it too, so "
                   "compare the trend, not single rides.",
                   f"Less than {POWER_AT_HR_MIN_S // 60} minutes near {hr_target} bpm with power."),
            Marker("zone2_power", "Zone 2 power", "W",
                   f"Average power while your heart rate was in zone 2 ({round(0.69 * threshold_hr)}–"
                   f"{round(0.84 * threshold_hr) - 1} bpm), from rides with at least {ZONE2_MIN_S // 60} minutes there."
                   if threshold_hr else "Average power while your heart rate was in zone 2. Needs your threshold heart rate.",
                   f"Less than {ZONE2_MIN_S // 60} minutes in zone 2 with power." if threshold_hr
                   else "Set your threshold heart rate to see this."),
        ]
    if metric == "threshold_hr":
        return [
            Marker("hr_20min", "Highest 20-minute heart rate", "bpm",
                   "Highest average heart rate over any 20 minutes of continuous recording. In a hard 30-minute solo "
                   "effort, the average of the last 20 minutes is a common estimate of threshold heart rate. On "
                   "easier rides it's simply lower, not a sign of lost fitness.",
                   "No 20 minutes of continuous heart rate."),
        ]
    return [
        Marker("max_hr", "Highest heart rate", "bpm",
               "Highest 5-second average heart rate in the ride. Your true maximum is at least the highest of these; "
               "most rides never get close to it.",
               "No heart rate recorded."),
    ]


def _short(day: date) -> str:
    return f"{day:%b} {day.day}"


def _display(value: float, unit: str) -> str:
    return f"{round(value)} {unit}"


def _series(marker: Marker, measured: list[tuple[Ride, dict]], start: date | None) -> dict:
    in_range = [(ride, values) for ride, values in measured if start is None or ride.local_date >= start]
    points = [{
        "activity_id": ride.activity_id,
        "date": ride.local_date.isoformat(),
        "label": _short(ride.local_date),
        "name": ride.name,
        "value": round(values[marker.key], 1),
        "display": _display(values[marker.key], marker.unit),
    } for ride, values in in_range if values[marker.key] is not None]
    missing = len(in_range) - len(points)
    summary = None
    if points:
        latest, first = points[-1], points[0]
        best = max(points, key=lambda p: p["value"])
        difference = round(latest["value"] - first["value"])
        summary = {
            "latest": f"{latest['display']} on {latest['label']}",
            "best": f"{best['display']} on {best['label']}",
            "change": None if len(points) < 2 else (
                f"Same as on {first['label']}" if difference == 0
                else f"{'Up' if difference > 0 else 'Down'} {abs(difference)} {marker.unit} from {first['label']}"),
        }
    return {
        "key": marker.key, "label": marker.label, "unit": marker.unit, "definition": marker.definition,
        "points": points, "summary": summary,
        "missing": missing, "missing_reason": marker.missing if missing else None,
    }


def _ftp_suggestion(measured: list[tuple[Ride, dict]], today: date, threshold_hr: int | None, current: int | None) -> dict | None:
    evidence = [ftp_estimate.Evidence(ride.activity_id, ride.local_date, ride.name, values["best_20min"],
                                      {int(bpm): tuple(entry) for bpm, entry in values["power_by_hr"].items()})
                for ride, values in measured]
    found = ftp_estimate.estimate(evidence, today, threshold_hr)
    if found is None:
        return None
    return _suggestion(found["value"], "W", found["explanation"], found["activity_id"], current)


def _suggestion(value: int, unit: str, explanation: str, activity_id: int | None, current: int | None) -> dict:
    difference = None if current is None else value - current
    return {
        "value": value, "display": f"{value} {unit}", "explanation": explanation,
        "comparison": None if difference is None else (
            "The same as your current setting." if difference == 0
            else f"{abs(difference)} {unit} {'above' if difference > 0 else 'below'} your current setting."),
        "activity_id": activity_id,
    }


def _estimate(metric: str, measured: list[tuple[Ride, dict]], today: date, current: int | None,
              threshold_hr: int | None = None) -> dict | None:
    """A suggestion the athlete may accept. Never applied automatically."""
    if metric == "ftp":
        return _ftp_suggestion(measured, today, threshold_hr, current)
    window = ESTIMATE_WINDOW_DAYS[metric]
    recent = [(ride, values) for ride, values in measured if ride.local_date >= today - timedelta(days=window - 1)]
    key = {"threshold_hr": "hr_20min", "max_hr": "max_hr"}[metric]
    candidates = [(ride, values[key]) for ride, values in recent if values[key] is not None]
    if not candidates:
        return None
    ride, source = max(candidates, key=lambda pair: pair[1])
    when = f"{ride.name} on {_short(ride.local_date)}"
    if metric == "threshold_hr":
        value = round(source)
        explanation = (f"Your highest 20-minute heart rate in the last {window // 7} weeks ({when}). It estimates "
                       "threshold heart rate only if that was a hard, steady effort of about 30 minutes or more.")
        unit = "bpm"
    else:
        value = round(source)
        explanation = (f"The highest heart rate recorded in the last year ({when}). Your true maximum is at least "
                       "this; it's only reached in an all-out finish.")
        unit = "bpm"
    return _suggestion(value, unit, explanation, ride.activity_id, current)


def build_trends(metric: str, rides: list[Ride], *, range_key: str, today: date, hr_target: int,
                 threshold_hr: int | None, current: int | None) -> dict:
    """Markers over time for one setting, plus an optional estimate from recent rides."""
    measured = sorted(((ride, ride_markers(ride, hr_target=hr_target, threshold_hr=threshold_hr)) for ride in rides),
                      key=lambda pair: pair[0].local_date)
    days = RANGES[range_key]
    start = None if days is None else today - timedelta(days=days - 1)
    in_range = [ride for ride, _ in measured if start is None or ride.local_date >= start]
    return {
        "metric": metric,
        "range": range_key,
        "range_label": RANGE_LABELS[range_key],
        "ranges": [{"key": key, "label": label} for key, label in RANGE_LABELS.items()],
        "hr_target": hr_target,
        "markers": [_series(marker, measured, start) for marker in markers_for(metric, hr_target, threshold_hr)],
        "rides_in_range": len(in_range),
        "estimate": _estimate(metric, measured, today, current, threshold_hr),
        "calculation_version": CALCULATION_VERSION,
    }


def hr_zones(threshold_hr: int | None, max_hr: int | None) -> list[dict] | None:
    """Heart-rate zones from threshold heart rate (the ones every analysis uses),
    with each boundary also shown as a share of maximum heart rate when it's set."""
    if not threshold_hr:
        return None
    zones, lower = [], None
    for number, label, upper_fraction in ride_analysis.HR_ZONES:
        upper = round(upper_fraction * threshold_hr) - 1 if upper_fraction else None
        zones.append({
            "zone": number, "label": label, "lower": lower, "upper": upper,
            "range": (f"below {upper + 1}" if lower is None else f"{lower}+" if upper is None else f"{lower}–{upper}") + " bpm",
            "of_threshold": _share_label(lower, upper, threshold_hr, "threshold"),
            "of_max": _share_label(lower, upper, max_hr, "max") if max_hr else None,
        })
        lower = upper + 1 if upper is not None else None
    return zones


def power_zones(ftp: int | None) -> list[dict] | None:
    if not ftp:
        return None
    zones, lower = [], None
    for number, label, upper_fraction in ride_analysis.POWER_ZONES:
        upper = round(upper_fraction * ftp) - 1 if upper_fraction else None
        zones.append({
            "zone": number, "label": label, "lower": lower, "upper": upper,
            "range": (f"below {upper + 1}" if lower is None else f"{lower}+" if upper is None else f"{lower}–{upper}") + " W",
            "of_threshold": _share_label(lower, upper, ftp, "FTP"),
            "of_max": None,
        })
        lower = upper + 1 if upper is not None else None
    return zones


def _share_label(lower: int | None, upper: int | None, reference: int, name: str) -> str:
    def pct(value):
        return round(value / reference * 100)
    if lower is None:
        return f"below {pct(upper + 1)}% of {name}"
    if upper is None:
        return f"{pct(lower)}%+ of {name}"
    return f"{pct(lower)}–{pct(upper)}% of {name}"
