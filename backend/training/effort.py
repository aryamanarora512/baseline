"""Effort points: one number for how much training a session (or a day) was,
across sports and intensities, so a day's colour on the training calendar means
the same thing whether it was a long easy ride or a short hard swim.

How a session is scored (first rule that applies):

1. Power and an FTP: training load, hours × intensity² × 100, the same formula
   used for every ride (one hour at FTP = 100). Intensity is weighted power ÷ FTP,
   so a 2-hour recovery ride (intensity ~0.55) scores ~60, a 2-hour zone 2 ride
   (~0.68) ~92, and a 1.5-hour VO2max session (~0.85) ~108.
2. Heart rate and a threshold heart rate: time in each heart-rate zone, at points
   per hour chosen to match the power formula at each zone's middle
   (25, 45, 70, 95, 125 per hour for zones 1–5).
3. Neither: the session's timer time at an assumed endurance effort (45 per hour),
   and the session says so.
4. Weightlifting: 3 points per set (a 20-set session ≈ 60), because a logged
   session has no duration.

Then a sport weight, because an hour of each sport isn't equally demanding:
swimming × 2, running × 1.5, cycling and weightlifting × 1. These weights and
the per-set points are product choices, named and versioned, not physiology.
A day's effort is the sum of its sessions.
"""

from dataclasses import dataclass
from datetime import date

from . import next_workout, ride_analysis

CALCULATION_VERSION = "effort-1"
SPORT_WEIGHTS = {"cycling": 1.0, "running": 1.5, "swimming": 2.0, "strength": 1.0}
HR_ZONE_POINTS_PER_HOUR = {1: 25, 2: 45, 3: 70, 4: 95, 5: 125}
ASSUMED_POINTS_PER_HOUR = 45  # zone 2: an endurance effort
POINTS_PER_SET = 3
INTENSITY_RANK = {"recovery": 1, "endurance": 2, "sweet_spot": 3, "threshold": 4, "vo2max": 5}
INTENSITY_LABELS = {"recovery": "Recovery", "endurance": "Endurance", "sweet_spot": "Tempo",
                    "threshold": "Threshold", "vo2max": "VO2max", "unknown": "Not measured",
                    "strength": "Strength"}
SPORT_NOUNS = {"cycling": "Ride", "running": "Run", "swimming": "Swim", "strength": "Lift"}


@dataclass(frozen=True)
class SessionInput:
    activity_id: int
    sport: str
    name: str
    local_date: date
    timer_s: float | None
    summary: dict | None
    ftp: float | None
    threshold_hr: float | None
    sets: int = 0


def _hr_points(summary: dict, threshold_hr: float) -> float | None:
    heart = summary.get("heart_rate") or {}
    histogram = heart.get("histogram")
    if not histogram:
        return None
    zones = ride_analysis.zone_seconds({int(k): v for k, v in histogram.items()}, threshold_hr, ride_analysis.HR_ZONES)
    return sum(row["seconds"] / 3600 * HR_ZONE_POINTS_PER_HOUR[row["zone"]] for row in zones)


def session_effort(s: SessionInput) -> dict:
    """Points before and after the sport weight, how they were measured, and the intensity."""
    weight = SPORT_WEIGHTS.get(s.sport, 1.0)
    summary = s.summary or {}
    power = summary.get("power") or {}
    category, intensity, base, basis, detail = "unknown", None, None, "none", ""

    if s.sport == "strength":
        category, basis = "strength", "sets"
        base = s.sets * POINTS_PER_SET
        detail = f"{s.sets} set{'s' if s.sets != 1 else ''} × {POINTS_PER_SET} points"
    elif power.get("weighted") and s.ftp:
        category, _, intensity, detail = next_workout.classify(summary, s.ftp, s.threshold_hr, s.timer_s)
        base = ride_analysis.load(power["known_s"], power["weighted"], s.ftp)
        basis = "power"
    elif s.threshold_hr and (points := _hr_points(summary, s.threshold_hr)) is not None:
        category, _, _, detail = next_workout.classify({"heart_rate": summary["heart_rate"]}, None, s.threshold_hr, s.timer_s)
        base, basis = points, "heart rate"
    elif s.timer_s:
        base, basis = s.timer_s / 3600 * ASSUMED_POINTS_PER_HOUR, "assumed"
        detail = ("no power or heart rate recorded" if not (power or summary.get("heart_rate"))
                  else "no FTP or threshold heart rate set")
        detail += ", so an endurance effort is assumed"
    else:
        detail = "no recorded time, so it can't be scored"

    points = None if base is None else base * weight
    return {
        "activity_id": s.activity_id,
        "sport": s.sport,
        "name": s.name,
        "minutes": round(s.timer_s / 60) if s.timer_s else None,
        "points": None if points is None else round(points),
        "base_points": None if base is None else round(base),
        "weight": weight,
        "basis": basis,
        "intensity": category,
        "intensity_label": INTENSITY_LABELS.get(category, category),
        "intensity_rank": INTENSITY_RANK.get(category),
        "detail": detail,
    }


# Days ----------------------------------------------------------------------

SHADE_CAP = 180  # points at which a day reaches full colour (4 h of endurance riding is ~170)
SHADE_GAMMA = 0.75  # lifts the low end so light days stay visible
SHADE_FLOOR = 0.12  # any day with a session is visibly different from an empty one
LEVELS = (40, 90, 150)  # level 1 below 40 points, 2 below 90, 3 below 150, 4 from 150


def shade(points: float, sessions: int) -> float:
    if sessions == 0:
        return 0.0
    return round(max(SHADE_FLOOR, min(1.0, (points / SHADE_CAP) ** SHADE_GAMMA)), 3)


def level(points: float, sessions: int) -> int:
    if sessions == 0:
        return 0
    return 1 + sum(points >= threshold for threshold in LEVELS)
