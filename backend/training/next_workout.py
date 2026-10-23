"""Choosing the next cycling workout, and explaining why.

A deterministic, versioned set of rules rather than a trained model: there is
no labelled data yet to train one on. Every decision records the rule that
fired, the rides it looked at, and what the engine does not know. Decisions and
athlete responses are logged (models.Recommendation) so a model can be trained
on them later. See docs/NEXT_WORKOUT_ENGINE.md.

Thresholds below are product heuristics, not medical or coaching standards, and
should be reviewed with a qualified coach before wider use.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import ride_analysis, units
from .workouts import QUALITY_WORKOUT, WORKOUTS

ENGINE_VERSION = "next-1"
CLASSIFICATION_VERSION = "class-1"

HARD = {"threshold", "vo2max"}
CATEGORY_LABELS = {
    "recovery": "Recovery",
    "endurance": "Endurance",
    "sweet_spot": "Tempo / sweet spot",
    "threshold": "Threshold",
    "vo2max": "VO2max",
    "unknown": "Intensity unknown",
}


@dataclass
class RideFacts:
    activity_id: int
    name: str
    local_date: date
    seconds: float
    category: str
    basis: str  # "power", "heart rate", or "none"
    intensity: float | None = None
    detail: str = ""


def classify(summary: dict | None, ftp: float | None, threshold_hr: float | None, moving_s: float | None) -> tuple[str, str, float | None, str]:
    """(category, basis, intensity, explanation) for one recorded ride.

    Power is used when the ride has power and an FTP is known; otherwise heart
    rate if a threshold heart rate is set; otherwise the intensity is unknown.
    """
    power = (summary or {}).get("power")
    if power and power.get("weighted") and ftp:
        zones = ride_analysis.zone_seconds({int(k): v for k, v in power["histogram"].items()}, ftp, ride_analysis.POWER_ZONES)
        z = {row["zone"]: row["seconds"] for row in zones}
        above_threshold = z[4] + z[5] + z[6] + z[7]
        vo2_plus = z[5] + z[6] + z[7]
        value = power["weighted"] / ftp
        minutes = lambda s: round(s / 60)  # noqa: E731
        if vo2_plus >= 8 * 60:
            return "vo2max", "power", value, f"{minutes(vo2_plus)} min above 105% of FTP"
        if above_threshold >= 15 * 60 or value >= 0.88:
            return "threshold", "power", value, f"{minutes(above_threshold)} min at or above 91% of FTP, intensity {value:.2f}"
        if value >= 0.76 or z[3] >= 20 * 60:
            return "sweet_spot", "power", value, f"intensity {value:.2f}, {minutes(z[3])} min at tempo"
        if value >= 0.60:
            return "endurance", "power", value, f"intensity {value:.2f}"
        return "recovery", "power", value, f"intensity {value:.2f}"

    heart = (summary or {}).get("heart_rate")
    if heart and heart.get("average") and threshold_hr:
        zones = ride_analysis.zone_seconds({int(k): v for k, v in heart["histogram"].items()}, threshold_hr, ride_analysis.HR_ZONES)
        z = {row["zone"]: row["seconds"] for row in zones}
        ratio = heart["average"] / threshold_hr
        if z[5] >= 6 * 60:
            return "vo2max", "heart rate", None, f"{round(z[5] / 60)} min above 106% of threshold heart rate"
        if z[4] + z[5] >= 15 * 60:
            return "threshold", "heart rate", None, f"{round((z[4] + z[5]) / 60)} min at or above 95% of threshold heart rate"
        if ratio >= 0.84:
            return "sweet_spot", "heart rate", None, f"average heart rate {round(ratio * 100)}% of threshold"
        if ratio >= 0.69:
            return "endurance", "heart rate", None, f"average heart rate {round(ratio * 100)}% of threshold"
        return "recovery", "heart rate", None, f"average heart rate {round(ratio * 100)}% of threshold"

    reason = "no power or heart rate recorded"
    if power and not ftp:
        reason = "has power, but no FTP is set"
    elif heart and not threshold_hr:
        reason = "has heart rate, but no threshold heart rate is set"
    return "unknown", "none", None, reason


@dataclass
class Decision:
    rule_id: str
    rule_name: str
    workout_key: str
    alternatives: list[tuple[str, str]]  # (workout key, why you might choose it)
    headline: str
    reasons: list[str]
    evidence: list[RideFacts]
    limits: list[str] = field(default_factory=list)
    support: dict = field(default_factory=dict)


def _day(d: date, today: date) -> str:
    delta = (today - d).days
    if delta == 0:
        return "today"
    if delta == 1:
        return "yesterday"
    if delta < 7:
        return f"on {d:%A}"
    return f"on {d:%b} {d.day}"


def _support(rides: list[RideFacts], today: date) -> dict:
    """Published criteria: rides with a known intensity in the last 21 days."""
    known = [r for r in rides if r.category != "unknown" and (today - r.local_date).days < 21]
    n = len(known)
    level = "sufficient" if n >= 6 else "limited" if n >= 3 else "insufficient"
    return {
        "level": level,
        "detail": f"{n} {'ride' if n == 1 else 'rides'} with a known intensity in the last 21 days "
                  "(sufficient: 6 or more; limited: 3–5; insufficient: fewer than 3).",
    }


def recommend(rides: list[RideFacts], today: date) -> Decision:
    rides = sorted([r for r in rides if r.local_date <= today], key=lambda r: (r.local_date, r.activity_id), reverse=True)
    recent14 = [r for r in rides if (today - r.local_date).days < 14]
    evidence = [r for r in rides if (today - r.local_date).days < 10][:8]
    limits = [
        "Baseline doesn't yet know how you feel, how you slept, your goal event, or a coach's plan. "
        "If you're tired, sore or unwell, choose the easier option or rest.",
        "Pain or illness needs a qualified professional, not a training app.",
        "Only rides are considered so far; recent runs and swims aren't part of this decision yet.",
        "These rules are product heuristics and haven't yet been reviewed by a coach.",
    ]
    unknown = [r for r in evidence if r.category == "unknown"]
    if unknown:
        limits.insert(0, f"{len(unknown)} recent {'ride has' if len(unknown) == 1 else 'rides have'} no usable power "
                         "or heart rate, so how hard they were is unknown.")

    def decide(rule_id, rule_name, key, alternatives, headline, reasons):
        return Decision(rule_id, rule_name, key, alternatives, headline, reasons, evidence, limits, _support(rides, today))

    if len(recent14) < 2:
        return decide(
            "build-history", "Not enough recent rides", "endurance_60",
            [("recovery_30", "If you'd rather keep it very light."), ("endurance_90", "If you have more time.")],
            f"You've recorded {len(recent14)} {'ride' if len(recent14) == 1 else 'rides'} in the last 14 days, "
            "which isn't enough to judge how your training is going.",
            ["An easy endurance ride adds useful history without adding much fatigue.",
             "Once there are a few rides with power, Baseline can suggest harder sessions when you're due one."],
        )

    last = rides[0]
    days_since = (today - last.local_date).days
    hard = [r for r in rides if r.category in HARD]
    hard_recent = [r for r in hard if (today - r.local_date).days <= 2]

    if len(hard_recent) >= 2:
        return decide(
            "two-hard-sessions", "Two hard sessions close together", "recovery_30",
            [("endurance_60", "If you feel fresh and want a little more."), ("rest", "A full rest day is also a good choice.")],
            f"You've done {len(hard_recent)} hard sessions in the last three days.",
            [f"{r.name} {_day(r.local_date, today)} was {CATEGORY_LABELS[r.category].lower()} work ({r.detail})." for r in hard_recent]
            + ["Hard days are usually separated by easy ones so the training can be absorbed; a recovery spin keeps you moving without adding to it."],
        )

    if last.category in HARD and days_since <= 1:
        key = "recovery_30" if days_since == 0 else "endurance_60"
        return decide(
            "after-hard-session", "Recover after a hard session", key,
            [("endurance_60" if key == "recovery_30" else "recovery_30", "A slightly different easy option."),
             ("rest", "A full rest day is also a good choice.")],
            f"Your last ride, {last.name} {_day(last.local_date, today)}, was a {CATEGORY_LABELS[last.category].lower()} session ({last.detail}).",
            ["Hard sessions are usually followed by an easier day so you can absorb them and be ready for the next one.",
             "An easy ride keeps you moving; your next hard session is better a day or two away."],
        )

    if last.category == "unknown" and days_since <= 1:
        return decide(
            "unknown-last-ride", "Last ride's intensity unknown", "endurance_60",
            [("recovery_30", "If that ride was hard."), ("sweet_spot_3x10", "If that ride was easy and you feel fresh.")],
            f"Baseline can't tell how hard your last ride, {last.name} {_day(last.local_date, today)}, was ({last.detail}).",
            ["When the last session is unknown, an endurance ride is the safe middle choice.",
             "Setting an FTP or a threshold heart rate lets Baseline judge rides like this one."],
        )

    if days_since >= 7:
        return decide(
            "returning", "Easing back in", "endurance_60",
            [("recovery_30", "If you'd like to start very gently."), ("endurance_90", "If you've been training elsewhere and feel fresh.")],
            f"Your last recorded ride was {days_since} days ago.",
            ["After a break, an endurance ride is a gentle way back before harder sessions.",
             "If you've been riding without recording it here, importing those rides will improve this suggestion."],
        )

    last_hard = hard[0] if hard else None
    days_since_hard = (today - last_hard.local_date).days if last_hard else None
    if last_hard is None or days_since_hard >= 2:
        done = {category: next((r.local_date for r in rides if r.category == category), None) for category in QUALITY_WORKOUT}
        order = ["sweet_spot", "threshold", "vo2max"]
        choice = min(order, key=lambda c: (done[c] or date.min, order.index(c)))
        others = [c for c in order if c != choice]
        since = (f"Your last hard session was {last_hard.name} {_day(last_hard.local_date, today)}"
                 f"{f' ({days_since_hard} days ago)' if days_since_hard and days_since_hard >= 7 else ''}."
                 if last_hard else "You haven't done a hard session in the rides Baseline can see.")
        easy_since = [r for r in rides if last_hard is None or r.local_date > last_hard.local_date]
        last_of_type = done[choice]
        return decide(
            "quality-due", "Ready for a quality session", QUALITY_WORKOUT[choice],
            [("endurance_60", "If you're tired or short on time."),
             (QUALITY_WORKOUT[others[0]], f"A different kind of quality session ({CATEGORY_LABELS[others[0]].lower()}).")],
            f"{since} Since then you've ridden {len(easy_since)} easier {'ride' if len(easy_since) == 1 else 'rides'}, so you're due a quality session.",
            [f"Of the three kinds of quality session (tempo/sweet spot, threshold, VO2max), "
             f"{CATEGORY_LABELS[choice].lower()} is the one you've done least recently"
             + (f" (last {_day(last_of_type, today)})." if last_of_type else " (none in the rides Baseline can see)."),
             "Rotating between them trains different parts of your fitness."],
        )

    return decide(
        "between-hard-sessions", "Easy day after recent hard work", "endurance_60",
        [("recovery_30", "If you feel tired."), ("endurance_90", "If you have more time and feel good.")],
        f"Your last hard session was {last_hard.name} {_day(last_hard.local_date, today)} ({last_hard.detail}).",
        ["One more easy day before the next hard session lets you absorb it."],
    )


def evidence_payload(rides: list[RideFacts], settings_distance_unit: str | None = None) -> list[dict]:
    return [{
        "activity_id": r.activity_id,
        "name": r.name,
        "date": r.local_date.isoformat(),
        "category": r.category,
        "category_label": CATEGORY_LABELS[r.category],
        "basis": r.basis,
        "intensity": f"{r.intensity:.2f}" if r.intensity is not None else None,
        "duration": units.format_duration(r.seconds) if r.seconds else None,
        "detail": r.detail,
    } for r in rides]


REST = {
    "key": "rest", "name": "Rest day", "category": "rest",
    "summary": "No training today.", "purpose": "Recovery happens when you rest.", "seconds": 0,
}


def workout_exists(key: str) -> bool:
    return key in WORKOUTS


def recent_window(today: date) -> date:
    return today - timedelta(days=42)
