"""Cycling power week by week, drawn as smooth curves, with an FTP estimate, a zone 2
target, and a couple of tips.

Pure functions. Three weekly series:
- Power at zone 2 heart rate and at zone 3+ heart rate: mean power over every
  pedalling second in that heart-rate range, across the week's rides, so a long
  ride counts for more than a short one. Comparing power at the same heart rate
  is how aerobic fitness shows up.
- Weighted power: the week's rides pooled by time (the fourth-power mean, so it's
  the same as one long ride's weighted power).

The curves are smoothed by pooling neighbouring weeks with a Gaussian kernel,
which lets weeks with more riding count for more. They never extend past the data
and only bridge short gaps. The real number for each week is reported alongside.

The projection fits a straight line through the best 20-minute power of each
week (last 12 weeks, at least 4 weeks with an effort) and extends it 6 weeks;
FTP ≈ 95% of that. It is a trend, not a prediction, and it isn't shown when the
trend is flat, falling, or implausibly steep.

The tips are product heuristics, not reviewed by a coach.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from math import exp

from . import ftp_estimate, next_workout, ride_analysis, thresholds
from .progress import week_of

CALCULATION_VERSION = "cycling-trend-2"
RANGE_WEEKS = {"3m": 13, "6m": 26, "1y": 52}
RANGE_LABELS = {"3m": "last 3 months", "6m": "last 6 months", "1y": "last year"}
SERIES_LABELS = {"zone2": "At zone 2 HR", "zone3": "At zone 3+ HR", "weighted": "Weighted"}
MIN_SECONDS = {"zone2": 10 * 60, "zone3": 5 * 60, "weighted": 10 * 60}  # below this, a week has no value
SMOOTHING_WEEKS = 1.25  # the Gaussian kernel's standard deviation
# The most empty weeks a curve crosses. Hard riding is sparse by design (often
# every few weeks), so its curve reaches further.
BRIDGE_WEEKS = {"zone2": 2, "zone3": 4, "weighted": 2}
MIN_WEEKS_FOR_CHANGE = 4
SAME_WITHIN_WATTS = 2

FIT_WEEKS = 12
PROJECT_WEEKS = 6
MIN_WEEKS = 4
MAX_GAIN = 0.08  # a projected gain above 8% in 6 weeks isn't shown as a number


@dataclass(frozen=True)
class Ride:
    activity_id: int
    local_date: date
    name: str
    minutes: float | None = None
    best_20min: float | None = None
    weighted: float | None = None
    power_seconds: float | None = None
    # bpm → (pedalling seconds, watt-seconds), as stored by ride_analysis.power_by_heart_rate
    power_by_hr: dict[int, tuple[float, float]] = field(default_factory=dict)
    category: str = "unknown"  # next_workout.classify


def parse_power_by_hr(summary: dict | None) -> dict[int, tuple[float, float]]:
    return {int(bpm): (entry[0], entry[1]) for bpm, entry in ((summary or {}).get("power_by_hr") or {}).items()}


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
    projected = ftp_estimate.FROM_20MIN * (intercept + slope * (now_week + PROJECT_WEEKS))
    estimate_now = ftp_estimate.FROM_20MIN * fitted_now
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
        "per_week": round(slope * ftp_estimate.FROM_20MIN, 1),
        "text": f"If the trend holds, about {round(projected)} W by {_short(by)} "
                f"({'+' if projected >= base else ''}{round(projected - base)} W).",
    }


def zone_bounds(threshold_hr: float) -> tuple[float, float]:
    """Heart rates from the bottom of zone 2 to the top of zone 2 (the bottom of zone 3)."""
    return ride_analysis.HR_ZONES[0][2] * threshold_hr, ride_analysis.HR_ZONES[1][2] * threshold_hr


def _weekly_totals(rides: list[Ride], week_start: int, threshold_hr: float | None) -> dict[str, dict[date, tuple[float, float]]]:
    """For each series and week, (seconds, amount), where amount ÷ seconds is the
    pooled mean: of watts, or of watts⁴ for weighted power."""
    totals: dict[str, dict[date, tuple[float, float]]] = {key: {} for key in SERIES_LABELS}

    def add(key: str, week: date, seconds: float, amount: float) -> None:
        old = totals[key].get(week, (0.0, 0.0))
        totals[key][week] = (old[0] + seconds, old[1] + amount)

    for ride in rides:
        week = week_of(ride.local_date, week_start)
        if ride.weighted and ride.power_seconds:
            add("weighted", week, ride.power_seconds, ride.power_seconds * ride.weighted ** 4)
        if threshold_hr:
            low, high = zone_bounds(threshold_hr)
            for bpm, (seconds, watt_seconds) in ride.power_by_hr.items():
                if low <= bpm < high:
                    add("zone2", week, seconds, watt_seconds)
                elif bpm >= high:
                    add("zone3", week, seconds, watt_seconds)
    return totals


def _watts(key: str, seconds: float, amount: float) -> float:
    mean = amount / seconds
    return mean ** 0.25 if key == "weighted" else mean


def _covered(week: date, weeks_with_data: list[date], bridge_weeks: int) -> bool:
    """Has data, or sits in a gap short enough to bridge: a gap is crossed whole or
    not at all, and a curve never runs past the first or last week with data."""
    if week in weeks_with_data:
        return True
    before = [d for d in weeks_with_data if d < week]
    after = [d for d in weeks_with_data if d > week]
    if not before or not after:
        return False
    empty_weeks = (min(after) - max(before)).days // 7 - 1
    return empty_weeks <= bridge_weeks


def _smoothed(key: str, data: dict[date, tuple[float, float]], week: date) -> float | None:
    """The week's value with its neighbours pooled in by a Gaussian kernel."""
    if not _covered(week, list(data), BRIDGE_WEEKS[key]):
        return None
    seconds = amount = 0.0
    for other, (s, a) in data.items():
        distance = (other - week).days / 7
        weight = exp(-(distance ** 2) / (2 * SMOOTHING_WEEKS ** 2))
        seconds += weight * s
        amount += weight * a
    return _watts(key, seconds, amount)


def _series(key: str, totals: dict[date, tuple[float, float]], visible: list[date], *, needs_hr: bool, threshold_hr: float | None) -> dict:
    enough = {week: t for week, t in totals.items() if t[0] >= MIN_SECONDS[key]}
    points = []
    for week in visible:
        entry = enough.get(week)
        value = _watts(key, *entry) if entry else None
        trend = _smoothed(key, enough, week) if enough else None
        points.append({
            "start": week.isoformat(),
            "value": None if value is None else round(value, 1),
            "display": None if value is None else f"{round(value)} W",
            "trend": None if trend is None else round(trend, 1),
            "minutes": round(entry[0] / 60) if entry else None,
        })
    valued = [p for p in points if p["value"] is not None]
    trended = [p for p in points if p["trend"] is not None]
    latest = valued[-1] if valued else None
    change_watts = change = None
    if len(valued) >= MIN_WEEKS_FOR_CHANGE:
        change_watts = round(trended[-1]["trend"] - trended[0]["trend"])
        since = date.fromisoformat(trended[0]["start"])
        change = (f"Same since {_short(since)}" if abs(change_watts) < SAME_WITHIN_WATTS
                  else f"{'+' if change_watts > 0 else '−'}{abs(change_watts)} W since {_short(since)}")
    reason = None
    if needs_hr and not threshold_hr:
        reason = "Needs your threshold heart rate."
    elif not valued:
        reason = "Not enough riding with power at this effort in this range."
    return {
        "key": key,
        "label": SERIES_LABELS[key],
        "available": bool(valued),
        "reason": reason,
        "points": points,
        "latest_display": latest["display"] if latest else None,
        "latest_week": latest["start"] if latest else None,
        "change": change,
        "change_watts": change_watts,
    }


def improvement_tips(rides: list[Ride], today: date, *, threshold_hr: float | None, ftp: int | None,
                     estimate: dict | None, zone2_range: str | None, zone2_change: int | None) -> list[dict]:
    """Up to two short tips, most useful first. Each comes from the athlete's own
    last few weeks. Heuristics, not physiology: see docs/METRICS.md."""
    month = [r for r in rides if 0 <= (today - r.local_date).days < 28]
    fortnight = [r for r in month if (today - r.local_date).days < 14]
    known = [r for r in fortnight if r.category != "unknown"]
    hard = [r for r in known if r.category in next_workout.HARD]
    tips: list[dict] = []

    def add(tip_id: str, text: str) -> None:
        tips.append({"id": tip_id, "text": text})

    if not month:
        add("restart", "No rides in the last 4 weeks. Start back with two easy rides a week.")
    elif len(month) < 6:
        add("ride-more-often", f"You rode {len(month)} time{'s' if len(month) != 1 else ''} in 4 weeks. "
                               "Two or three rides a week builds power fastest.")
    if len(known) >= 3 and len(hard) / len(known) > 0.5:
        add("too-hard", f"{len(hard)} of your last {len(known)} rides were hard. "
                        "Keep hard days to two a week so you absorb them.")
    elif len(known) >= 2 and not hard:
        target = f"at {round(ftp * 0.88)}–{round(ftp * 0.92)} W" if ftp else "at sweet spot"
        add("add-quality", f"No hard ride in 2 weeks. Add 3 × 10 minutes {target} once a week.")
    if threshold_hr and month:
        low, high = zone_bounds(threshold_hr)
        seconds = sum(s for r in month for bpm, (s, _) in r.power_by_hr.items() if low <= bpm < high)
        hours = seconds / 3600 / 4
        if hours < 2:
            where = f"at {zone2_range}" if zone2_range else "at an easy effort"
            add("more-zone2", f"Only {hours:.1f} h a week at zone 2 heart rate. Add a 90-minute ride {where}.")
    if ftp and estimate and abs(estimate["value"] - ftp) / ftp >= 0.05:
        if estimate["value"] > ftp:
            add("update-ftp", f"Your rides suggest about {estimate['value']} W, above your {ftp} W setting. "
                              "Update it so your zones fit.")
        else:
            add("check-ftp", f"Your rides suggest about {estimate['value']} W, below your {ftp} W setting. "
                             "A 20-minute test would settle it.")
    if zone2_change is not None and zone2_change <= -5:
        add("zone2-falling", f"Zone 2 power is down {abs(zone2_change)} W. Fatigue or heat can do that; "
                             "try an easier week before judging it.")
    elif zone2_change is not None and zone2_change >= 3:
        add("zone2-rising", f"Zone 2 power is up {zone2_change} W. Keep your easy rides easy; it's working.")
    add("keep-going", "Keep two easy rides and one hard ride a week. Steady, repeated weeks build power most.")
    return tips[:2]


def build_trend(rides: list[Ride], *, today: date, range_key: str, week_start: int, threshold_hr: float | None,
                ftp_history: list[tuple[date, int, str]]) -> dict:
    """`ftp_history` is (effective date, watts, source label), oldest first."""
    current_week = week_of(today, week_start)
    first = current_week - timedelta(weeks=RANGE_WEEKS[range_key] - 1)
    visible = [first + timedelta(weeks=i) for i in range(RANGE_WEEKS[range_key])]
    ridden = [r for r in rides if r.local_date <= today]

    totals = _weekly_totals(ridden, week_start, threshold_hr)
    series = [_series(key, totals[key], visible, needs_hr=key != "weighted", threshold_hr=threshold_hr) for key in SERIES_LABELS]
    by_key = {s["key"]: s for s in series}

    weeks = []
    for week in visible:
        in_week = sorted((r for r in ridden if week_of(r.local_date, week_start) == week and r.weighted), key=lambda r: r.local_date)
        end = week + timedelta(days=6)
        weeks.append({
            "start": week.isoformat(),
            "period": f"{_short(week)}–{end.day if end.month == week.month else _short(end)}",
            "in_progress": week == current_week,
            "rides": [{"activity_id": r.activity_id, "label": _short(r.local_date), "name": r.name} for r in in_week],
        })

    setting = next((h for h in reversed(ftp_history) if h[0] <= today), ftp_history[-1] if ftp_history else None)
    ftp = setting[1] if setting else None
    estimate = ftp_estimate.estimate(
        [ftp_estimate.Evidence(r.activity_id, r.local_date, r.name, r.best_20min, r.power_by_hr) for r in ridden],
        today, threshold_hr)

    comparison = None
    if estimate and ftp:
        difference = estimate["value"] - ftp
        comparison = (f"Your setting: {ftp} W" if abs(difference) < 1
                      else f"{abs(difference)} W {'above' if difference > 0 else 'below'} your {ftp} W setting")
    basis = ftp or (estimate["value"] if estimate else None)
    zone2 = thresholds.power_zones(basis)[1] if basis else None
    trend_projection = projection(ridden, today, ftp)

    hr_note = ""
    if threshold_hr:
        hr_zones = thresholds.hr_zones(threshold_hr, None)
        hr_note = f" Zone 2 is {hr_zones[1]['range']}; zone 3+ is {hr_zones[2]['lower']} bpm and above."

    return {
        "range": range_key,
        "range_label": RANGE_LABELS[range_key],
        "ranges": [{"key": k, "label": v} for k, v in RANGE_LABELS.items()],
        "weeks": weeks,
        "series": series,
        "prompt": None if threshold_hr else "Set your threshold heart rate to split power by heart-rate zone.",
        "ftp": {
            "estimate": estimate,
            "comparison": comparison,
            "setting_watts": ftp,
            "projection": trend_projection["text"] if trend_projection["available"] else None,
        },
        "zone2_target": None if zone2 is None else {
            "range": zone2["range"],
            "share": zone2["of_threshold"],
            "basis": f"From your {basis} W FTP" if ftp else "From the estimate",
        },
        "tips": improvement_tips(ridden, today, threshold_hr=threshold_hr, ftp=ftp, estimate=estimate,
                                 zone2_range=zone2["range"] if zone2 else None,
                                 zone2_change=by_key["zone2"]["change_watts"]),
        "definition": (
            "Each week pools every pedalling second of your rides, so long rides count for more than short ones. "
            "The first two lines are your average power while your heart rate was in that range." + hr_note +
            " More power at the same heart rate means better aerobic fitness. Heart rate lags power, so the recovery "
            "straight after a hard effort counts toward zone 3+. Weighted is weighted power, pooled by time. Curves "
            "are smoothed across neighbouring weeks and don't extend past your data; tap the chart for a week's actual numbers."),
        "calculation_version": CALCULATION_VERSION,
    }
