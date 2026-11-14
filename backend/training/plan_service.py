"""Saved goals and plans: the database side of planner.py. Every query starts from
the signed-in athlete's own rows."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Profile

from . import cycling_trend, goal_progress, plan_checks, plan_templates, planner, planning, running, schedule, strength
from .exercises import EXERCISES
from .models import (Activity, FtpRecord, PlannedSession, ScheduleAvailability, ScheduleConstraint, TrainingGoal, TrainingPlan,
                     TrainingSetup, WeeklySession)
from .progress import local_date, week_of
from .views_strength import exercise_sessions

RECENT_WINDOW_DAYS = 28
LONGEST_WINDOW_DAYS = 30  # running.long_run: the cohort compared each run with the longest of the past 30 days
TRAINING_SPORTS = ("cycling", "running", "swimming", "strength")

GOAL_OPTIONS = [
    {"sport": "running", "kind": "further", "label": "Run further"},
    {"sport": "running", "kind": "faster", "label": "Run faster"},
    {"sport": "cycling", "kind": "further", "label": "Ride further"},
    {"sport": "cycling", "kind": "faster", "label": "Ride stronger"},
    {"sport": "strength", "kind": "stronger", "label": "Get stronger"},
]
GOAL_KINDS = {"running": {"further", "faster"}, "cycling": {"further", "faster"}, "strength": {"stronger"}}
MAINTAIN_LABELS = {"running": "Keep running", "cycling": "Keep riding", "strength": "Keep lifting"}


class PlanNotPossible(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def goal_label(goal: TrainingGoal) -> str:
    if goal.role == TrainingGoal.Role.MAINTAIN:
        return MAINTAIN_LABELS[goal.sport]
    return next(o["label"] for o in GOAL_OPTIONS if o["sport"] == goal.sport and o["kind"] == goal.kind)


# Setup -----------------------------------------------------------------------

def recorded_sessions_per_week(user) -> int | None:
    """How often this athlete actually trained lately. None when nothing is recorded."""
    since = timezone.now() - timedelta(days=RECENT_WINDOW_DAYS)
    count = Activity.objects.filter(owner=user, sport__in=TRAINING_SPORTS, started_at__gte=since).count()
    return round(count / (RECENT_WINDOW_DAYS / 7)) if count else None


def longest_recent(user) -> dict[str, int]:
    """Each sport's longest recorded session in the last 30 days, in minutes. Only real recordings count."""
    since = timezone.now() - timedelta(days=LONGEST_WINDOW_DAYS)
    longest: dict[str, int] = {}
    for sport, seconds in Activity.objects.filter(owner=user, sport__in=plan_templates.PLANNABLE_SPORTS, started_at__gte=since,
                                                  timer_seconds__isnull=False).values_list("sport", "timer_seconds"):
        longest[sport] = max(longest.get(sport, 0), round(seconds / 60))
    return {sport: minutes for sport, minutes in longest.items() if minutes > 0}


def _suggested_goals(profile) -> list[dict]:
    """A starting point from the sports already chosen. Nothing is saved until the athlete confirms."""
    chosen = [profile.primary_sport, *profile.additional_sports]
    sports: list[str] = []
    for sport in chosen:
        for each in (("running", "cycling") if sport == "triathlon" else (sport,)):
            if each in plan_templates.PLANNABLE_SPORTS and each not in sports:
                sports.append(each)
    return [{"sport": sport, "role": "primary" if i == 0 else "maintain",
             "kind": ("stronger" if sport == "strength" else "further") if i == 0 else "", "target_date": None}
            for i, sport in enumerate(sports)]


def setup_payload(user) -> dict:
    setup = TrainingSetup.objects.filter(owner=user).first()
    recorded = recorded_sessions_per_week(user)
    profile = Profile.for_user(user)
    common = {
        "goal_options": GOAL_OPTIONS,
        "recorded_sessions_per_week": recorded,
        "has_swimming": Activity.objects.filter(owner=user, sport="swimming").exists() or profile.primary_sport == "triathlon",
    }
    if setup is None:
        usual_week = list(WeeklySession.objects.filter(owner=user, sport__in=plan_templates.PLANNABLE_SPORTS))
        days = sorted({s.weekday for s in usual_week}) or [0, 2, 4, 5]
        minutes = sum(s.minutes or 0 for s in usual_week)
        return {
            "saved": False, **common,
            "goals": _suggested_goals(profile),
            "experience": "some",
            "recent_sessions_per_week": recorded,
            "weekly_minutes": min(minutes, 600) if minutes >= 30 else 240,
            "longest_session_minutes": None,
            "equipment": TrainingSetup.Equipment.FULL_GYM,
            "days": [{"weekday": day, "time_of_day": ""} for day in days],
        }
    goals = TrainingGoal.objects.filter(owner=user, active=True).order_by("created_at")
    return {
        "saved": True, **common,
        "goals": [{"sport": g.sport, "role": g.role, "kind": g.kind, "target_date": g.target_date,
                   "label": goal_label(g)} for g in sorted(goals, key=lambda g: planner.ROLE_ORDER[g.role])],
        "experience": setup.experience,
        "recent_sessions_per_week": setup.recent_sessions_per_week,
        "weekly_minutes": setup.weekly_minutes,
        "longest_session_minutes": setup.longest_session_minutes,
        "equipment": setup.equipment,
        "days": [{"weekday": a.weekday, "time_of_day": a.time_of_day} for a in ScheduleAvailability.objects.filter(owner=user)],
    }


@transaction.atomic
def save_setup(user, data: dict) -> None:
    TrainingSetup.objects.update_or_create(owner=user, defaults={
        "experience": data["experience"],
        "recent_sessions_per_week": data.get("recent_sessions_per_week"),
        "weekly_minutes": data["weekly_minutes"],
        "longest_session_minutes": data.get("longest_session_minutes"),
        "equipment": data.get("equipment", TrainingSetup.Equipment.FULL_GYM),
    })
    wanted = {g["sport"]: g for g in data["goals"]}
    now = timezone.now()
    # A goal that changed is ended rather than edited, so earlier goals stay on record.
    kept = set()
    current = list(TrainingGoal.objects.filter(owner=user, active=True))
    for goal in current:
        new = wanted.get(goal.sport)
        if new and (new["role"], new.get("kind", ""), new.get("target_date")) == (goal.role, goal.kind, goal.target_date):
            kept.add(goal.sport)
        else:
            goal.active, goal.ended_at = False, now
            goal.save(update_fields=["active", "ended_at"])
    for sport, goal in wanted.items():
        if sport not in kept:
            TrainingGoal.objects.create(owner=user, sport=sport, role=goal["role"], kind=goal.get("kind", ""),
                                        target_date=goal.get("target_date"))
    ScheduleAvailability.objects.filter(owner=user).delete()
    ScheduleAvailability.objects.bulk_create([
        ScheduleAvailability(owner=user, weekday=d["weekday"], time_of_day=d.get("time_of_day", "")) for d in data["days"]])


def planner_setup(user) -> planner.Setup | None:
    """The saved setup as the planner reads it. None until there is one."""
    setup = TrainingSetup.objects.filter(owner=user).first()
    if setup is None:
        return None
    recent, source = setup.recent_sessions_per_week, "entered"
    if recent is None:
        recent = recorded_sessions_per_week(user)
        source = "recorded" if recent is not None else "assumed"
    return planner.Setup(
        goals=tuple(planner.Goal(g.sport, g.role, g.kind) for g in TrainingGoal.objects.filter(owner=user, active=True)),
        experience=setup.experience, weekly_minutes=setup.weekly_minutes,
        days=tuple(planner.Day(a.weekday, a.time_of_day) for a in ScheduleAvailability.objects.filter(owner=user)),
        equipment=setup.equipment, recent_sessions_per_week=recent, recent_source=source,
        longest_session_minutes=setup.longest_session_minutes,
        has_ftp=FtpRecord.objects.filter(owner=user).exists(),
        has_lifts=Activity.objects.filter(owner=user, sport="strength").exists(),
        longest_recent=longest_recent(user),
    )


# Plans -----------------------------------------------------------------------

def active_plan(user) -> TrainingPlan | None:
    return TrainingPlan.objects.filter(owner=user, status=TrainingPlan.Status.ACTIVE).first()


def _inputs(setup: planner.Setup) -> dict:
    return {"goals": [{"sport": g.sport, "role": g.role, "kind": g.kind} for g in setup.goals],
            "experience": setup.experience, "weekly_minutes": setup.weekly_minutes,
            "days": [{"weekday": d.weekday, "time_of_day": d.time_of_day} for d in setup.days],
            "equipment": setup.equipment, "recent_sessions_per_week": setup.recent_sessions_per_week,
            "recent_source": setup.recent_source, "longest_session_minutes": setup.longest_session_minutes,
            "has_ftp": setup.has_ftp, "has_lifts": setup.has_lifts, "longest_recent": setup.longest_recent}


def visible_sessions(user):
    """The active plan's sessions, plus anything finished under an earlier plan."""
    return PlannedSession.objects.filter(owner=user).filter(
        Q(plan__status=TrainingPlan.Status.ACTIVE) | Q(status=PlannedSession.Status.COMPLETED))


@transaction.atomic
def commit_plan(user, today: date, week_start: int) -> TrainingPlan:
    """Saves a new plan from the current setup. The old plan is kept, and sessions already done stay done."""
    setup = planner_setup(user)
    if setup is None:
        raise PlanNotPossible("Set your goals and available days first.")
    result = planner.build(setup)
    if result.status != "ready":
        raise PlanNotPossible(result.message)
    sessions = planner.expand(result, setup, today, week_start)
    broken = plan_checks.problems(setup, sessions)
    if broken:
        raise PlanNotPossible(f"This plan broke one of Baseline's rules, so it wasn't saved: {broken[0]}")
    old = list(TrainingPlan.objects.select_for_update().filter(owner=user, status=TrainingPlan.Status.ACTIVE))
    finished = set(PlannedSession.objects.filter(owner=user, status=PlannedSession.Status.COMPLETED, date__gte=today)
                   .values_list("date", "sport"))
    for plan in old:
        plan.status, plan.replaced_at = TrainingPlan.Status.REPLACED, timezone.now()
        plan.save(update_fields=["status", "replaced_at"])
    plan = TrainingPlan.objects.create(
        owner=user, start_date=today, end_date=planner.plan_end(today, week_start), planner_version=planner.VERSION,
        templates_version=plan_templates.LIBRARY_VERSION, weekly_minutes=setup.weekly_minutes,
        inputs=_inputs(setup), assumptions=list(result.assumptions), notes=list(result.notes))
    PlannedSession.objects.bulk_create([
        PlannedSession(plan=plan, owner=user, date=s.date, time_of_day=s.time_of_day, sport=s.template.sport,
                       template_key=s.template.key, title=s.template.title, focus=s.template.focus,
                       intensity=s.template.intensity, minutes=s.minutes, week_index=s.week_index,
                       recovery_week=s.recovery_week, structure=s.structure)
        for s in sessions if (s.date, s.template.sport) not in finished])
    return plan


# What the app shows ----------------------------------------------------------

class Facts:
    """What session payloads read, loaded once per request."""

    def __init__(self, user, settings, today: date, first: date, last: date):
        self.today, self.settings = today, settings
        records = list(FtpRecord.objects.filter(owner=user))
        current, _ = planning.ftp_on(records, today)
        self.ftp = current.watts if current else None
        self.lifts = None
        self.user = user
        # One recorded activity counts for one planned session of that sport on that day.
        self.activities: dict[tuple[date, str], list[int]] = defaultdict(list)
        zone = settings.time_zone
        since = datetime.combine(first, time.min, zone)
        until = datetime.combine(last + timedelta(days=1), time.min, zone)
        for activity in Activity.objects.filter(owner=user, sport__in=plan_templates.PLANNABLE_SPORTS,
                                                started_at__gte=since, started_at__lt=until).order_by("started_at"):
            self.activities[(local_date(activity, settings), activity.sport)].append(activity.id)

    def lift_sessions(self) -> dict:
        if self.lifts is None:
            self.lifts = exercise_sessions(self.user, self.settings)
        return self.lifts


def _power_label(power: list[float] | None, ftp: int | None) -> str | None:
    return f"{round(power[0] * ftp)}–{round(power[1] * ftp)} W" if power and ftp else None


# Sessions keep a copy of their structure, so a saved plan still holds the cue wording of the
# day it was built. These read older wordings as the current, shorter ones (13 Nov 2026) without
# rewriting what was saved. Deleting an entry shows the saved words again.
CUE_WORDING = {
    "Easy. You could hold a conversation. Walk breaks are fine.": plan_templates.TALK,
    "Slower than feels natural. Walk whenever you like.": "Slower than feels natural.",
    "4–6 relaxed 20-second pick-ups, walking back between. Quick, not sprinting.": "4–6 relaxed 20-second pick-ups. Quick, not sprinting.",
    "Steady and strong. Talking takes effort, but you're in control.": "Steady and strong. Talking takes effort.",
    "Hard but even: a pace you could hold for about 4 minutes and no longer.": "A pace you could hold for about 4 minutes.",
    "Very light pressure. You should finish fresher than you started.": "Very light pressure. Finish fresher than you started.",
    "Just below threshold: hard, steady, and sustainable.": "Just below threshold. Hard but sustainable.",
    "Hard but even: you could hold it for about 4 minutes and no longer.": "As hard as you could hold for about 4 minutes.",
    "30 seconds hard, 15 seconds easy, repeated for the whole set.": "30 seconds hard, 15 seconds easy, repeated.",
}


def _segments(structure: dict, facts: Facts) -> list[dict]:
    return [{"label": s["label"], "minutes": s["minutes"], "effort": s["effort"], "cue": CUE_WORDING.get(s["cue"], s["cue"]),
             "target": _power_label(s.get("power"), facts.ftp)} for s in structure.get("segments", [])]


def _exercises(structure: dict, facts: Facts) -> list[dict]:
    out = []
    for item in structure.get("exercises", []):
        exercise = EXERCISES[item["key"]]
        history = facts.lift_sessions().get(item["key"])
        target = None
        if history:
            target = strength.next_target(exercise, max(history, key=lambda s: s.started_at), facts.today, facts.settings.weight_unit,
                                          rep_range=tuple(item.get("rep_range") or strength.REP_RANGE))
        out.append({"key": item["key"], "name": exercise.name.split(" (")[0], "sets": item["sets"], "reps": item["reps"],
                    "target": target["display"] if target else None, "based_on": target["based_on"] if target else None})
    return out


def _headline(segments: list[dict], exercises: list[dict]) -> str | None:
    """The one thing to aim for: the main block's target or feel, or the first lift's numbers."""
    if exercises:
        return next((e["target"] for e in exercises if e["target"]), None)
    hardest = max(segments, key=lambda s: (s["effort"], s["minutes"]), default=None)
    return (hardest["target"] or hardest["cue"]) if hardest else None


def _described(*, sport, title, template_key, intensity, minutes, structure, time_of_day, facts) -> dict:
    segments, exercises = _segments(structure, facts), _exercises(structure, facts)
    return {"sport": sport, "title": title, "template_key": template_key, "intensity": intensity, "minutes": minutes,
            "duration": planner.hours_label(minutes), "purpose": plan_templates.TEMPLATES[template_key].purpose,
            "time_of_day": time_of_day, "segments": segments, "exercises": exercises, "cue": structure.get("cue"),
            "headline": _headline(segments, exercises)}


def _state(session: PlannedSession, activity_id: int | None, today: date) -> str:
    if session.status == PlannedSession.Status.SKIPPED:
        return "skipped"
    if activity_id or session.status == PlannedSession.Status.COMPLETED:
        return "completed"
    if session.date < today:
        return "missed"
    return "today" if session.date == today else "upcoming"


def session_payload(session: PlannedSession, facts: Facts) -> dict:
    activity_id = None
    if session.status != PlannedSession.Status.SKIPPED:
        recorded = facts.activities.get((session.date, session.sport))
        activity_id = recorded.pop(0) if recorded else None
    return {
        "id": session.id, "date": session.date.isoformat(), "weekday": session.date.weekday(),
        "day_label": schedule.when(session.date, facts.today), "week_index": session.week_index,
        "recovery_week": session.recovery_week, "state": _state(session, activity_id, facts.today),
        "marked_done": session.status == PlannedSession.Status.COMPLETED, "activity_id": activity_id,
        "change_note": session.change_note or None,
        **_described(sport=session.sport, title=session.title, template_key=session.template_key,
                     intensity=session.intensity, minutes=session.minutes, structure=session.structure,
                     time_of_day=session.time_of_day, facts=facts),
    }


def _ordered(sessions) -> list[PlannedSession]:
    return sorted(sessions, key=lambda s: (s.date, schedule.TIME_ORDER.get(s.time_of_day, 2), s.id))


def proposal_payload(user, settings, today: date) -> dict:
    """The week the planner would build, without saving anything."""
    setup = planner_setup(user)
    if setup is None:
        return {"status": "no_setup", "message": "Set your goals and available days first.", "days": [], "assumptions": [], "notes": []}
    return proposal_for(user, setup, settings, today)


def proposal_for(user, setup: planner.Setup, settings, today: date) -> dict:
    """A week from any setup, checked like a saved plan. Reads only."""
    result = planner.build(setup)
    facts = Facts(user, settings, today, today, today)
    days = []
    for slot in result.slots:
        template, minutes, built = planner.session_for(slot, setup, recovery=False)
        days.append({"weekday": slot.weekday, "name": planner.WEEKDAYS[slot.weekday], "session": _described(
            sport=slot.sport, title=template.title, template_key=template.key, intensity=template.intensity,
            minutes=minutes, structure=built, time_of_day=slot.time_of_day, facts=facts)})
    broken = plan_checks.problems(setup, planner.expand(result, setup, today, settings.week_start)) if result.status == "ready" else []
    return {"status": result.status if not broken else "not_possible", "message": result.message or (broken[0] if broken else None),
            "days": days, "planned_minutes": result.planned_minutes, "planned_label": planner.hours_label(result.planned_minutes),
            "budget_minutes": result.budget_minutes, "budget_label": planner.hours_label(result.budget_minutes),
            "weeks": planner.WEEKS, "assumptions": list(result.assumptions), "notes": list(result.notes),
            "planner_version": planner.VERSION, "templates_version": plan_templates.LIBRARY_VERSION}


def week_payload(user, settings, today: date, start: date | None) -> dict:
    plan = active_plan(user)
    if plan is None:
        return {"status": "no_plan", "plan": None, "week": None}
    first = week_of(start or today, settings.week_start)
    last = first + timedelta(days=6)
    rows = _ordered(visible_sessions(user).filter(date__gte=first, date__lte=last))
    facts = Facts(user, settings, today, first, last)
    sessions = [session_payload(s, facts) for s in rows if s.status != PlannedSession.Status.SKIPPED or s.change_note == ""]
    planned = sum(s["minutes"] for s in sessions if s["state"] != "skipped")
    constraints = {c.date: c.max_minutes for c in ScheduleConstraint.objects.filter(owner=user, date__gte=first, date__lte=last)}
    plan_first, plan_last = week_of(plan.start_date, settings.week_start), week_of(plan.end_date, settings.week_start)
    return {
        "status": "ready",
        "plan": {"id": plan.id, "start_date": plan.start_date.isoformat(), "end_date": plan.end_date.isoformat(),
                 "budget_minutes": plan.weekly_minutes, "budget_label": planner.hours_label(plan.weekly_minutes),
                 "assumptions": plan.assumptions, "notes": plan.notes, "planner_version": plan.planner_version},
        "week": {
            "start": first.isoformat(), "end": last.isoformat(), "title": _week_title(first, today, settings.week_start),
            "planned_minutes": planned, "planned_label": planner.hours_label(planned),
            "free_label": planner.hours_label(plan.weekly_minutes - planned) if plan.weekly_minutes - planned >= 5 else None,
            "previous": (first - timedelta(days=7)).isoformat() if first > plan_first else None,
            "next": (first + timedelta(days=7)).isoformat() if first < plan_last else None,
            "recovery_week": any(s["recovery_week"] for s in sessions),
            "days": [{"date": (first + timedelta(days=i)).isoformat(), "weekday": (first + timedelta(days=i)).weekday(),
                      "name": planner.WEEKDAYS[(first + timedelta(days=i)).weekday()],
                      "is_today": first + timedelta(days=i) == today,
                      "blocked": first + timedelta(days=i) in constraints and constraints[first + timedelta(days=i)] is None,
                      "limit_minutes": constraints.get(first + timedelta(days=i)),
                      "sessions": [s for s in sessions if s["date"] == (first + timedelta(days=i)).isoformat()]}
                     for i in range(7)],
        },
    }


def _week_title(first: date, today: date, week_start: int) -> str:
    this_week = week_of(today, week_start)
    if first == this_week:
        return "This week"
    if first == this_week + timedelta(days=7):
        return "Next week"
    return f"Week of {first:%b} {first.day}"


def _moon(states: list[str]) -> dict:
    """One week's progress. Dropped and skipped sessions don't count against it."""
    planned = [state for state in states if state != "skipped"]
    done = sum(state == "completed" for state in planned)
    return {"done": done, "planned": len(planned), "phase": round(done / len(planned), 3) if planned else 0.0}


def block_payload(user, settings, today: date, plan: TrainingPlan) -> dict:
    """Which week of the block this is, and one moon per week that fills as sessions get done."""
    first = week_of(plan.start_date, settings.week_start)
    last = week_of(plan.end_date, settings.week_start) + timedelta(days=6)
    facts = Facts(user, settings, today, first, last)
    payloads = [session_payload(s, facts) for s in _ordered(visible_sessions(user).filter(date__gte=first, date__lte=last))]
    current = week_of(today, settings.week_start)
    weeks = []
    for index in range((last - first).days // 7 + 1):
        start = first + timedelta(weeks=index)
        in_week = [p for p in payloads if start.isoformat() <= p["date"] <= (start + timedelta(days=6)).isoformat()]
        weeks.append({**_moon([p["state"] for p in in_week]), "number": index + 1, "current": start == current,
                      "recovery": any(p["recovery_week"] for p in in_week)})
    number = max(1, min(len(weeks), (current - first).days // 7 + 1))
    return {"week": number, "of": len(weeks), "weeks": weeks, "done": sum(w["done"] for w in weeks),
            "planned": sum(w["planned"] for w in weeks)}


PATH_EFFORT = {"easy": 1.0, "moderate": 1.15, "hard": 1.5}
PATH_LOWEST = 0.28  # the height of the smallest session, so it's clearly above a rest day
PATH_STATE_ORDER = ("today", "upcoming", "missed", "completed", "skipped")
PATH_LABELS = {"today": "Planned for today", "upcoming": "Upcoming", "missed": "Missed", "completed": "Done", "skipped": "Skipped",
               "rest": "Rest day", "before_plan": "Before this plan"}


def _path_day(day: date, first: date, today: date, plan: TrainingPlan, sessions: list[dict], recorded: list[Activity], settings) -> dict:
    """One day on the training path: what was planned, and what really happened."""
    # A dropped or skipped session only speaks for the day if nothing else is on it.
    active = [p for p in sessions if p["state"] != "skipped"] or sessions
    state = next((s for s in PATH_STATE_ORDER if s in {p["state"] for p in active}), None)
    title = sport = activity_id = session = None
    minutes, effort = 0, 1.0
    if active:
        session = active[0]
        title = " + ".join(p["title"] for p in active)
        minutes = sum(p["minutes"] for p in active)
        sport, activity_id = session["sport"], session["activity_id"]
        effort = max(PATH_EFFORT.get(p["intensity"], 1.0) for p in active)
    elif recorded:  # training nobody planned still counts: it's real
        state = "completed"
        title = " + ".join(a.name for a in recorded)
        minutes = round(sum(a.timer_seconds or 0 for a in recorded) / 60)
        sport, activity_id = recorded[0].sport, recorded[0].id
    else:
        state = "before_plan" if day < plan.start_date else "rest"
    label = PATH_LABELS[state]
    if recorded and not sessions:
        label = "Recorded"
    elif state == "skipped" and any(p["change_note"] for p in active):
        label = "Dropped from this week"
    # Skipped and rest days carry no work, so the path dips. Everything else rises with its planned load.
    load = 0.0 if state in ("rest", "before_plan", "skipped") else minutes * effort
    return {"date": day.isoformat(), "date_label": f"{day:%a, %b} {day.day}", "letter": planner.WEEKDAYS[day.weekday()][0], "number": day.day,
            "week": (day - first).days // 7 + 1, "is_today": day == today, "state": state, "status_label": label, "planned": bool(active),
            "sport": sport, "title": title, "duration": planner.hours_label(minutes) if minutes else None,
            "recovery": any(p["recovery_week"] for p in active), "load": load, "session": session, "activity_id": activity_id}


def training_path(user, settings, today: date, plan: TrainingPlan) -> list[dict]:
    """Every day of the block, from real sessions and recordings. Height is planned work and
    nothing else: there's no fitness score in it, and it isn't a judgement of the athlete."""
    first = week_of(plan.start_date, settings.week_start)
    last = week_of(plan.end_date, settings.week_start) + timedelta(days=6)
    facts = Facts(user, settings, today, first, last)
    by_date: dict[str, list[dict]] = defaultdict(list)
    for row in _ordered(visible_sessions(user).filter(date__gte=first, date__lte=last)):
        payload = session_payload(row, facts)
        by_date[payload["date"]].append(payload)
    used = {p["activity_id"] for sessions in by_date.values() for p in sessions}
    zone = settings.time_zone
    recorded: dict[str, list[Activity]] = defaultdict(list)
    for activity in Activity.objects.filter(owner=user, started_at__gte=datetime.combine(first, time.min, zone),
                                            started_at__lt=datetime.combine(last + timedelta(days=1), time.min, zone)
                                            ).exclude(sport="transition").order_by("started_at"):
        if activity.id not in used:
            recorded[local_date(activity, settings).isoformat()].append(activity)
    days = [_path_day(first + timedelta(days=n), first, today, plan, by_date.get((first + timedelta(days=n)).isoformat(), []),
                      recorded.get((first + timedelta(days=n)).isoformat(), []), settings) for n in range((last - first).days + 1)]
    heaviest = max((d["load"] for d in days), default=0) or 1
    for day in days:
        load = day.pop("load")
        # A session with no recorded duration, such as a lift, still stands above the line.
        day["height"] = round(PATH_LOWEST + (1 - PATH_LOWEST) * load / heaviest, 3) if load else PATH_LOWEST if day["state"] == "completed" else 0.0
    return days


def goal_insight(user, settings, today: date) -> dict | None:
    """One short line about the athlete's own goals, most important first. Never anything else."""
    goals = goals_payload(user, settings, today)["goals"]
    if not goals:
        return None
    goal = next((g for g in goals if g["value"]), goals[0])
    return {"text": goal_progress.insight(goal), "goal_label": goal["goal_label"], "sport": goal["sport"],
            "suggestions": ["How am I doing?", "What's next?"]}


def today_sessions(user, settings, today: date) -> dict:
    """Today's sessions, what's next, and how this week is going."""
    plan = active_plan(user)
    date_label = f"{planner.WEEKDAYS[today.weekday()]}, {today:%B} {today.day}"
    if plan is None:
        return {"status": "no_plan", "date_label": date_label, "mode": "night", "sessions": [], "upcoming": [], "week": None,
                "block": None, "path": [], "primary_goal": None}
    first = week_of(today, settings.week_start)
    horizon = today + timedelta(days=14)
    last = max(first + timedelta(days=6), horizon)
    facts = Facts(user, settings, today, first, last)
    rows = _ordered(visible_sessions(user).filter(date__gte=first, date__lte=last))
    payloads = [session_payload(s, facts) for s in rows]
    this_week = [p for p in payloads if p["date"] <= (first + timedelta(days=6)).isoformat()]
    later = [p for p in payloads if p["date"] > today.isoformat() and p["state"] == "upcoming"]
    sessions = [p for p in payloads if p["date"] == today.isoformat() and not (p["state"] == "skipped" and p["change_note"])]
    left = sum(p["minutes"] for p in this_week if p["state"] in ("today", "upcoming"))
    finished = today > plan.end_date
    return {
        "status": "finished" if finished else "ready",
        "date_label": date_label,
        # Day while there's still training to do today. Night once it's done, or on a rest day.
        "mode": "day" if any(p["state"] == "today" for p in sessions) else "night",
        "sessions": sessions,
        "upcoming": later[:3],
        "week": {**_moon([p["state"] for p in this_week]), "left_label": planner.hours_label(left) if left else None},
        "block": block_payload(user, settings, today, plan),
        "path": training_path(user, settings, today, plan),
        "primary_goal": next(({"label": goal_label(g), "sport": g.sport} for g in TrainingGoal.objects.filter(
            owner=user, active=True, role=TrainingGoal.Role.PRIMARY)), None),
    }


def goals_payload(user, settings, today: date) -> dict:
    """Every active goal, most important first, each with the measure that answers it."""
    goals = sorted(TrainingGoal.objects.filter(owner=user, active=True), key=lambda g: planner.ROLE_ORDER[g.role])
    plan = active_plan(user)
    if not goals:
        return {"status": "no_goals", "goals": [], "block": None, "calculation_version": goal_progress.CALCULATION_VERSION}
    activities = list(Activity.objects.filter(owner=user, sport__in=plan_templates.PLANNABLE_SPORTS))
    recorded = {sport: [goal_progress.Recorded(local_date(a, settings), a.timer_seconds / 60 if a.timer_seconds else None, a.distance_m)
                        for a in activities if a.sport == sport] for sport in plan_templates.PLANNABLE_SPORTS}
    out = []
    for goal in goals:
        out.append({"sport": goal.sport, "role": goal.role, "kind": goal.kind, "goal_label": goal_label(goal),
                    "role_label": f"{goal.get_role_display()} · {_SPORT_LABELS[goal.sport]}",
                    **_goal_measure(user, settings, today, goal, activities, recorded)})
    return {"status": "ready", "goals": out, "block": block_payload(user, settings, today, plan) if plan else None,
            "calculation_version": goal_progress.CALCULATION_VERSION}


_SPORT_LABELS = {"running": "Running", "cycling": "Cycling", "strength": "Weightlifting"}


def _goal_measure(user, settings, today, goal, activities, recorded) -> dict:
    maintain = goal.role == TrainingGoal.Role.MAINTAIN
    common = {"today": today, "week_start": settings.week_start}
    if goal.sport == "strength":
        lifts = exercise_sessions(user, settings)
        if maintain:
            return goal_progress.lift_maintained(lifts, EXERCISES, today=today, unit=settings.weight_unit)
        return goal_progress.lift_strength(lifts, EXERCISES, unit=settings.weight_unit, **common)
    if maintain:
        return goal_progress.time_kept_up(recorded[goal.sport], noun={"running": "Running", "cycling": "Riding"}[goal.sport], **common)
    if goal.sport == "running":
        if goal.kind == "faster":
            runs = [running.Run(a.id, local_date(a, settings), a.name, a.distance_m, a.timer_seconds, a.elapsed_seconds,
                                ((a.analysis_summary or {}).get("heart_rate") or {}).get("average"))
                    for a in activities if a.sport == "running"]
            return goal_progress.pace_at_effort(runs, unit=settings.distance_unit, **common)
        return goal_progress.longest_run(recorded["running"], unit=settings.distance_unit, **common)
    if goal.kind == "faster":
        rides = []
        for a in activities:
            if a.sport == "cycling":
                summary = a.analysis_summary or {}
                power = summary.get("power") or {}
                rides.append(cycling_trend.Ride(a.id, local_date(a, settings), a.name, a.timer_seconds / 60 if a.timer_seconds else None,
                                                (power.get("curve") or {}).get("1200"), power.get("weighted"), power.get("known_s"),
                                                cycling_trend.parse_power_by_hr(summary)))
        profile = Profile.for_user(user)
        trend = cycling_trend.build_trend(rides, today=today, range_key="3m", week_start=settings.week_start,
                                          threshold_hr=profile.threshold_hr, ftp_history=[])
        return goal_progress.power_at_effort(trend)
    return goal_progress.longest_ride(recorded["cycling"], **common)


def upcoming_planned(user, today: date, done_today, days: int = 8) -> list[tuple[date, schedule.Planned]] | None:
    """The plan's next sessions in the form the overview reads, so it can't disagree
    with Today. None without an active plan: the usual week still applies then."""
    if active_plan(user) is None:
        return None
    rows = _ordered(PlannedSession.objects.filter(
        owner=user, plan__status=TrainingPlan.Status.ACTIVE, status=PlannedSession.Status.PLANNED,
        date__gte=today, date__lt=today + timedelta(days=days)))
    remaining = done_today.copy()
    out = []
    for row in rows:
        if row.date == today and remaining[row.sport] > 0:
            remaining[row.sport] -= 1
            continue
        out.append((row.date, schedule.Planned(row.date.weekday(), 0, row.sport, row.focus, row.minutes, row.time_of_day)))
    return out


def export_payload(user) -> dict:
    """The plan side of the account export."""
    setup = TrainingSetup.objects.filter(owner=user).values(
        "experience", "recent_sessions_per_week", "weekly_minutes", "longest_session_minutes", "equipment", "updated_at").first()
    return {
        "training_setup": setup,
        "goals": list(TrainingGoal.objects.filter(owner=user).order_by("created_at").values(
            "sport", "role", "kind", "target_date", "active", "created_at", "ended_at")),
        "availability": list(ScheduleAvailability.objects.filter(owner=user).values("weekday", "time_of_day")),
        "schedule_constraints": list(ScheduleConstraint.objects.filter(owner=user).values("date", "max_minutes", "created_at")),
        "coach_changes": list(user.coach_proposals.order_by("created_at").values(
            "status", "source", "request_text", "explanation", "created_at", "decided_at")),
        "training_plans": [{
            "status": plan.status, "start_date": plan.start_date, "end_date": plan.end_date,
            "planner_version": plan.planner_version, "templates_version": plan.templates_version,
            "weekly_minutes": plan.weekly_minutes, "inputs": plan.inputs, "assumptions": plan.assumptions, "notes": plan.notes,
            "created_at": plan.created_at, "replaced_at": plan.replaced_at,
            "sessions": list(plan.sessions.order_by("date", "id").values(
                "date", "time_of_day", "sport", "template_key", "title", "intensity", "minutes", "week_index",
                "recovery_week", "structure", "status", "status_changed_at", "change_note")),
        } for plan in TrainingPlan.objects.filter(owner=user).order_by("created_at")],
    }
