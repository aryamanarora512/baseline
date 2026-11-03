"""Average power ride by ride, the current FTP, and a projection.

Pure functions.
- Each point is one ride's average power (pedalling and coasting, pauses
  excluded), from rides with a power meter.
- The projection fits a straight line through the best 20-minute power of each
  week (last 12 weeks, at least 4 weeks with an effort) and extends it 6 weeks;
  FTP ≈ 95% of that. It is a trend, not a prediction: it's only as good as
  how hard those efforts were, and it isn't shown when the trend is flat or
  falling, or implausibly steep.
"""

from dataclasses import dataclass
from datetime import date, timedelta

CALCULATION_VERSION = "cycling-trend-1"
RANGES = {"3m": 91, "6m": 182, "1y": 365}
RANGE_LABELS = {"3m": "last 3 months", "6m": "last 6 months", "1y": "last year"}
FIT_WEEKS = 12
PROJECT_WEEKS = 6
MIN_WEEKS = 4
MAX_GAIN = 0.08  # a projected gain above 8% in 6 weeks isn't shown as a number
FTP_FROM_20MIN = 0.95


@dataclass(frozen=True)
class Ride:
    activity_id: int
    local_date: date
    name: str
    avg_power: float | None
    best_20min: float | None
    minutes: float | None


def _short(day: date) -> str:
    return f"{day:%b} {day.day}"


def _fit(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """Least-squares slope and intercept."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return slope, my - slope * mx


def projection(rides: list[Ride], today: date, current_ftp: int | None) -> dict:
    start = today - timedelta(weeks=FIT_WEEKS)
    weekly: dict[int, float] = {}
    for ride in rides:
        if ride.best_20min and start < ride.local_date <= today:
            week = (ride.local_date - start).days // 7
            weekly[week] = max(weekly.get(week, 0), ride.best_20min)
    if len(weekly) < MIN_WEEKS:
        return {"available": False,
                "text": f"Not enough hard 20-minute efforts to project yet; it needs {MIN_WEEKS} weeks with one."}
    weeks = sorted(weekly)
    slope, intercept = _fit([float(w) for w in weeks], [weekly[w] for w in weeks])
    now_week = (today - start).days / 7
    fitted_now = intercept + slope * now_week
    projected = FTP_FROM_20MIN * (intercept + slope * (now_week + PROJECT_WEEKS))
    estimate_now = FTP_FROM_20MIN * fitted_now
    by = today + timedelta(weeks=PROJECT_WEEKS)
    if slope <= 0.5:  # under ~0.5 W a week: flat or falling
        return {"available": False, "estimate_now": round(estimate_now),
                "text": "Your best 20-minute efforts have been flat or falling, so no gain is projected."}
    if projected > estimate_now * (1 + MAX_GAIN):
        return {"available": False, "estimate_now": round(estimate_now),
                "text": "Your efforts are rising faster than a trend can be trusted; a test would tell you more."}
    base = current_ftp or estimate_now
    return {
        "available": True,
        "watts": round(projected),
        "by": by.isoformat(),
        "by_label": _short(by),
        "gain": round(projected - base),
        "per_week": round(slope * FTP_FROM_20MIN, 1),
        "text": f"If the trend holds, about {round(projected)} W by {_short(by)} "
                f"({'+' if projected >= base else ''}{round(projected - base)} W).",
    }


def build_trend(rides: list[Ride], *, today: date, range_key: str, ftp_history: list[tuple[date, int, str]]) -> dict:
    """`ftp_history` is (effective date, watts, source label), oldest first."""
    days = RANGES[range_key]
    start = today - timedelta(days=days - 1)
    in_range = sorted((r for r in rides if start <= r.local_date <= today and r.avg_power), key=lambda r: r.local_date)
    points = [{"activity_id": r.activity_id, "date": r.local_date.isoformat(), "label": _short(r.local_date),
               "name": r.name, "value": round(r.avg_power), "display": f"{round(r.avg_power)} W",
               "minutes": round(r.minutes) if r.minutes else None} for r in in_range]
    current = next((h for h in reversed(ftp_history) if h[0] <= today), ftp_history[-1] if ftp_history else None)
    if current:
        ftp_text = f"FTP {current[1]} W, set {_short(current[0])} ({current[2].lower()})."
    else:
        ftp_text = "No FTP set yet; set one in Training zones to see intensity and zones."
    return {
        "range": range_key,
        "range_label": RANGE_LABELS[range_key],
        "ranges": [{"key": k, "label": v} for k, v in RANGE_LABELS.items()],
        "points": points,
        "ftp": None if current is None else {"watts": current[1], "since": current[0].isoformat()},
        "ftp_history": [{"date": d.isoformat(), "value": w} for d, w, _ in ftp_history],
        "ftp_text": ftp_text,
        "projection": projection(rides, today, current[1] if current else None),
        "definition": ("Each point is one ride's average power: every recorded second with power, coasting included, "
                       "pauses excluded. The projection extends the trend of your "
                       "best 20-minute effort each week over the last 12 weeks, and FTP is taken as 95% of it."),
        "calculation_version": CALCULATION_VERSION,
    }
