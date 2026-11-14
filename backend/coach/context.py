"""One athlete's facts for one coach message. Everything starts from the signed-in
athlete, so nothing here can reach anyone else's data."""

import re
from dataclasses import replace
from datetime import date, timedelta

from django.utils import timezone

from accounts.models import Profile
from training import plan_changes, plan_service, plan_templates, planner, planning
from training.models import Activity, FtpRecord, PlannedSession, ScheduleAvailability, ScheduleConstraint, TrainingGoal
from training.progress import week_of
from training.views import settings_for

SKIPPED = PlannedSession.Status.SKIPPED


def describe(today: date, this_week: date, items, goals: list[str], usual_days: list[int]) -> str:
    """The facts a model is given up front. `items` is None when there's no plan."""
    tomorrow = today + timedelta(days=1)
    lines = [f"Today is {planner.WEEKDAYS[today.weekday()]} {today.isoformat()}. "
             f"Tomorrow is {planner.WEEKDAYS[tomorrow.weekday()]} {tomorrow.isoformat()}."]
    for label, start in (("This week", this_week), ("Next week", this_week + timedelta(days=7))):
        lines.append(f"{label}: " + ", ".join(f"{planner.WEEKDAYS[(start + timedelta(days=i)).weekday()]} "
                                              f"{(start + timedelta(days=i)).isoformat()}" for i in range(7)) + ".")
    if items is None:
        lines.append("The athlete has no training plan yet.")
        return "\n".join(lines)
    coming = [i for i in items if i.open]
    if coming:
        lines.append("Sessions still to come:")
        for item in coming:
            template = item.template
            effort = "hard" if template.intensity == "hard" else "long" if template.is_long else template.intensity
            lines.append(f"- id {item.id}: {planner.WEEKDAYS[item.date.weekday()]} {item.date.isoformat()}, "
                         f"{template.title}, {item.minutes} minutes, {item.sport}, {effort}")
    if goals:
        lines.append("Goals: " + "; ".join(goals) + ".")
    lines.append("Usual training days: " + ", ".join(planner.WEEKDAYS[d] for d in usual_days) + ".")
    return "\n".join(lines)


class CoachContext:
    def __init__(self, user, today: date | None = None, also_day: date | None = None):
        """Loads this week and next, plus the week holding `also_day` when asked."""
        self.user = user
        self.note = ""  # what they tapped to open the coach, if anything
        self.settings = settings_for(user)
        self.today = today or timezone.now().astimezone(self.settings.time_zone).date()
        self.plan = plan_service.active_plan(user)
        self.this_week = week_of(self.today, self.settings.week_start)
        self.rows: list[PlannedSession] = []
        self.states: dict[int, str] = {}
        self.payloads: dict[int, dict] = {}
        if self.plan:
            start, end = self.this_week, self.this_week + timedelta(days=13)
            if also_day:
                start = min(start, week_of(also_day, self.settings.week_start))
                end = max(end, week_of(also_day, self.settings.week_start) + timedelta(days=6))
            self.rows = sorted(plan_service.visible_sessions(user).filter(date__gte=start, date__lte=end),
                               key=lambda s: (s.date, s.id))
            facts = plan_service.Facts(user, self.settings, self.today, start, end)
            for row in self.rows:
                payload = plan_service.session_payload(row, facts)
                self.payloads[row.id] = payload
                self.states[row.id] = payload["state"]
        self.items = tuple(self._item(row) for row in self.rows if row.status != SKIPPED)

    def _item(self, row: PlannedSession) -> plan_changes.Item:
        is_open = self.states[row.id] in ("today", "upcoming")
        return plan_changes.Item(row.id, row.date, row.sport, row.template_key, row.minutes, open=is_open)

    def week_for(self, day: date) -> plan_changes.Week:
        """The plan week holding `day`, with everything plan_changes needs to respect."""
        start = week_of(day, self.settings.week_start)
        end = start + timedelta(days=6)
        constraints = ScheduleConstraint.objects.filter(owner=self.user, date__gte=start, date__lte=end)
        usual = {a.weekday for a in ScheduleAvailability.objects.filter(owner=self.user)}
        return plan_changes.Week(
            today=self.today, start=start, end=min(end, self.plan.end_date),
            items=tuple(i for i in self.items if start <= i.date <= end),
            usual_days=frozenset(usual),
            blocked=frozenset(c.date for c in constraints if c.max_minutes is None),
            limits={c.date: c.max_minutes for c in constraints if c.max_minutes is not None},
            budget_minutes=self.plan.weekly_minutes)

    # What a model is told up front ------------------------------------------------

    def summary(self) -> str:
        goals = TrainingGoal.objects.filter(owner=self.user, active=True)
        facts = describe(self.today, self.this_week, self.items if self.plan else None,
                         [f"{plan_service.goal_label(g)} ({g.role})" for g in goals],
                         sorted(a.weekday for a in ScheduleAvailability.objects.filter(owner=self.user)))
        return f"{facts}\nThey opened the coach from this line: {self.note}" if self.note else facts

    def personal_line(self, concept_id: str, text: str = "") -> str | None:
        """One line applying a knowledge entry to this athlete, from their own data. None when there's nothing to add."""
        if concept_id in ("cycling.aerobic_zone2", "cycling.power_zones", "cycling.ftp"):
            ftp = self.read_metric("ftp").get("ftp_watts")
            if not ftp:
                return None
            if concept_id == "cycling.aerobic_zone2":
                low, high = plan_templates.ZONE_2
                line = f"With your FTP of {ftp} W, Baseline sets easy riding at {round(low * ftp)}–{round(high * ftp)} W."
                asked = re.search(r"\b(\d{2,4})\s*(?:w|watts)\b", text.lower())
                if asked:
                    watts = int(asked.group(1))
                    where = ("inside that range" if round(low * ftp) <= watts <= round(high * ftp)
                             else "below that range" if watts < round(low * ftp) else "above that range")
                    line += f" {watts} W is {where}."
                return line
            return f"Your FTP in Baseline is {ftp} W."
        if concept_id in ("running.long_run", "running.weekly_volume"):
            longest = plan_service.longest_recent(self.user).get("running")
            if not longest:
                return None
            cap = planner.spike_cap("running", replace(planner.Setup((), "some", 0, ()), longest_recent={"running": longest}))
            return (f"Your longest run in the last 30 days was {planner.hours_label(longest)}, "
                    f"so Baseline keeps runs to {planner.hours_label(cap)} or less.")
        return None

    # Facts for answers from real data -----------------------------------------------

    def read_goals(self) -> dict:
        payload = plan_service.goals_payload(self.user, self.settings, self.today)
        return {"goals": [{"goal": g["goal_label"], "measure": g["title"], "value": g["value"], "caption": g["caption"],
                           "change": g["change"], "verdict": g["verdict_label"]} for g in payload["goals"]]}

    def read_metric(self, name) -> dict:
        if name == "ftp":
            record, _ = planning.ftp_on(list(FtpRecord.objects.filter(owner=self.user)), self.today)
            return {"ftp_watts": record.watts, "source": record.get_source_display()} if record else {"ftp_watts": None}
        if name == "threshold_heart_rate":
            return {"threshold_heart_rate_bpm": Profile.for_user(self.user).threshold_hr}
        if name == "weekly_hours":
            recent = Activity.objects.filter(owner=self.user, started_at__date__gte=self.today - timedelta(days=28)).exclude(sport="transition")
            seconds = sum(a.timer_seconds or 0 for a in recent)
            return {"average_hours_per_week_last_4_weeks": round(seconds / 3600 / 4, 1)}
        return {"error": "Unknown measure."}
