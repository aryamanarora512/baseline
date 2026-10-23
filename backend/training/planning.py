"""Database-facing glue for analysis and planning: FTP on a date, ride facts,
and the per-ride analysis payload. The calculations live in ride_analysis,
next_workout, and workouts."""

import hashlib
import json
from datetime import date

from accounts.models import Profile

from . import next_workout, ride_analysis, units
from .models import Activity, FtpRecord
from .progress import Settings, local_date


def ftp_on(records: list[FtpRecord], day: date) -> tuple[FtpRecord | None, str | None]:
    """The FTP in effect on `day`, and a note when an earlier one had to be assumed."""
    applicable = [r for r in records if r.effective_date <= day]
    if applicable:
        return max(applicable, key=lambda r: (r.effective_date, r.created_at)), None
    if records:
        first = min(records, key=lambda r: (r.effective_date, r.created_at))
        return first, f"No FTP was set for {day:%b} {day.day}, so your earliest FTP ({first.watts} W from {first.effective_date:%b} {first.effective_date.day}) is used."
    return None, None


def ftp_payload(record: FtpRecord | None) -> dict | None:
    if record is None:
        return None
    return {"id": record.id, "watts": record.watts, "effective_date": record.effective_date.isoformat(),
            "source": record.source, "source_label": record.get_source_display(), "note": record.note}


def ride_facts(user, settings: Settings, today: date) -> list[next_workout.RideFacts]:
    records = list(FtpRecord.objects.filter(owner=user))
    threshold_hr = Profile.for_user(user).threshold_hr
    rides = Activity.objects.filter(owner=user, sport="cycling", started_at__date__gte=next_workout.recent_window(today))
    facts = []
    for ride in rides.only("id", "name", "started_at", "timer_seconds", "elapsed_seconds", "analysis_summary"):
        day = local_date(ride, settings)
        ftp, _ = ftp_on(records, day)
        category, basis, value, detail = next_workout.classify(
            ride.analysis_summary, ftp.watts if ftp else None, threshold_hr, ride.timer_seconds)
        facts.append(next_workout.RideFacts(ride.id, ride.name, day, ride.timer_seconds or ride.elapsed_seconds or 0,
                                            category, basis, value, detail))
    return facts


def inputs_digest(decision: next_workout.Decision, today: date) -> str:
    """Identifies the situation a decision was made in, so the log has one row per situation."""
    state = {
        "engine": next_workout.ENGINE_VERSION,
        "today": today.isoformat(),
        "rule": decision.rule_id,
        "workout": decision.workout_key,
        "evidence": [(r.activity_id, r.category) for r in decision.evidence],
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _minutes(seconds: float) -> str:
    return units.format_duration(seconds)


def analysis_payload(activity: Activity, settings: Settings, records: list[FtpRecord], threshold_hr: int | None) -> dict:
    summary = activity.analysis_summary
    if not summary or not hasattr(activity, "stream"):
        return {
            "available": False,
            "reason": "Logged manually, so there are no recorded samples to analyse." if activity.source == "manual"
            else "This file has no power, heart rate, or cadence samples.",
        }
    day = local_date(activity, settings)
    ftp, ftp_note = ftp_on(records, day)
    power, heart, cadence = summary.get("power"), summary.get("heart_rate"), summary.get("cadence")
    limits, metrics = [], []

    def metric(key, label, display, definition):
        metrics.append({"key": key, "label": label, "display": display, "definition": definition})

    if power:
        metric("average_power", "Average power", f"{round(power['average'])} W",
               "Mean over recorded seconds with power, including coasting at 0 W; pauses and missing samples excluded.")
        if power.get("weighted"):
            metric("weighted_power", "Weighted power", f"{round(power['weighted'])} W",
                   "Fourth-root of the mean fourth power of 30-second rolling averages. Reflects how hard a variable ride felt.")
        metric("max_power", "Max power", f"{round(power['maximum'])} W", "Highest single-second power.")
        metric("work", "Work", f"{round(power['work_kj']):,} kJ", "Total energy delivered to the pedals.")
        if ftp and power.get("weighted"):
            metric("intensity", "Intensity", f"{ride_analysis.intensity(power['weighted'], ftp.watts):.2f}",
                   f"Weighted power ÷ FTP ({ftp.watts} W on this date).")
            metric("load", "Training load",
                   f"{round(ride_analysis.load(power['known_s'], power['weighted'], ftp.watts))}",
                   "Hours × intensity² × 100. One hour at FTP is 100.")
        if ftp_note:
            limits.append(ftp_note)
        if not ftp:
            limits.append("Set your FTP to see intensity, training load, and power zones.")
    else:
        limits.append("No power was recorded, so power metrics aren't available.")

    if heart:
        metric("average_hr", "Average heart rate", f"{round(heart['average'])} bpm", "Mean over recorded seconds with heart rate.")
        metric("max_hr", "Max heart rate", f"{round(heart['maximum'])} bpm", "Highest recorded heart rate.")
        if not threshold_hr:
            limits.append("Set your threshold heart rate (Analyze → Training zones) to see heart-rate zones.")
    if summary.get("efficiency"):
        metric("efficiency", "Power per heartbeat", f"{summary['efficiency']:.2f} W/bpm",
               "Weighted power ÷ average heart rate. Compare it only between similar rides.")
    if cadence:
        metric("cadence", "Cadence", f"{round(cadence['average_pedalling'])} rpm", "Average while pedalling; coasting excluded.")

    decoupling = summary.get("decoupling") or {}
    decoupling_payload = {"available": False, "reason": decoupling.get("reason", "")}
    if decoupling.get("available"):
        decoupling_payload = {
            "available": True,
            "display": f"{decoupling['percent']:+.1f}%",
            "explanation": "How much your power per heartbeat dropped from the first half of the ride to the second. "
                           "Under about 5% on a long steady ride usually means the effort was well within your aerobic "
                           "capacity; heat, fatigue, and hydration also affect it. It doesn't diagnose anything.",
        }

    def zones(hist, threshold, table, unit):
        rows = ride_analysis.zone_seconds({int(k): v for k, v in hist.items()}, threshold, table)
        for row in rows:
            row["range"] = (f"under {row['upper']} {unit}" if row["lower"] is None
                            else f"{row['lower']}+ {unit}" if row["upper"] is None
                            else f"{row['lower']}–{row['upper'] - 1} {unit}")
            row["display"] = _minutes(row["seconds"]) if row["seconds"] else "—"
        return rows

    category, basis, value, detail = next_workout.classify(summary, ftp.watts if ftp else None, threshold_hr, activity.timer_seconds)
    stream = activity.stream
    return {
        "available": True,
        "calculation_version": summary.get("version"),
        "classification_version": next_workout.CLASSIFICATION_VERSION,
        "ftp": ftp_payload(ftp),
        "threshold_hr": threshold_hr,
        "recorded": _minutes(summary.get("recorded_s", 0)),
        "metrics": metrics,
        "peaks": [{"label": label, "display": f"{round(power['peaks'][key])} W"}
                  for key, label in (("5", "5 s"), ("60", "1 min"), ("300", "5 min"), ("1200", "20 min"))
                  if power and power["peaks"].get(key)] if power else [],
        "power_zones": zones(power["histogram"], ftp.watts, ride_analysis.POWER_ZONES, "W") if power and ftp else None,
        "hr_zones": zones(heart["histogram"], threshold_hr, ride_analysis.HR_ZONES, "bpm") if heart and threshold_hr else None,
        "decoupling": decoupling_payload,
        "classification": {"category": category, "label": next_workout.CATEGORY_LABELS[category], "basis": basis, "detail": detail},
        "series": ride_analysis.chart_series(stream.offsets, {"power": stream.power, "heart_rate": stream.heart_rate, "cadence": stream.cadence}),
        "limits": limits,
    }
