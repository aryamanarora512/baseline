"""The training planner: pure rules, then the journey through the API."""

import json
from datetime import date, datetime, time, timedelta, timezone

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone as dj_timezone

from training import plan_templates, planner
from training.exercises import EXERCISES
from training.models import Activity, PlannedSession, ScheduleAvailability, StrengthSet, TrainingGoal, TrainingPlan, WeeklySession
from training.planner import Day, Goal, Setup
from training.tests.test_planning_api import client_for, days_ago, make_user, post_json

MONDAY = date(2026, 11, 2)
RUN_AND_LIFT = (Goal("running", "primary", "further"), Goal("strength", "secondary", "stronger"))
ALL_THREE = (Goal("cycling", "primary", "faster"), Goal("running", "secondary", "further"), Goal("strength", "maintain"))


def days(*weekdays, time_of_day="morning"):
    return tuple(Day(d, time_of_day) for d in weekdays)


def setup(goals=RUN_AND_LIFT, experience="some", minutes=300, on=(0, 1, 3, 5, 6), recent=3, **extra):
    return Setup(goals, experience, minutes, days(*on), recent_sessions_per_week=recent,
                 recent_source="entered" if recent is not None else "assumed", **extra)


def hard_slots(result):
    return [s for s in result.slots if plan_templates.TEMPLATES[s.template_key].intensity == "hard"]


class BudgetTests(SimpleTestCase):
    def test_run_and_lift_at_five_hours_stays_within_budget(self):
        """The roadmap's acceptance case for the planner."""
        result = planner.build(setup())
        self.assertEqual(result.status, "ready")
        self.assertLessEqual(result.planned_minutes, 300)
        self.assertEqual({s.sport for s in result.slots}, {"running", "strength"})

    def test_never_over_budget_across_many_setups(self):
        for experience in ("new", "some", "experienced"):
            for minutes in (30, 45, 60, 90, 150, 240, 300, 420, 600, 900, 1500):
                for recent in (None, 0, 2, 4, 8):
                    for goals in (RUN_AND_LIFT, ALL_THREE, (Goal("running", "primary", "faster"),), (Goal("strength", "primary", "stronger"),)):
                        for on in ((2,), (0, 1, 2), (0, 2, 4, 5), (0, 1, 2, 3, 4, 5, 6)):
                            result = planner.build(setup(goals, experience, minutes, on, recent))
                            self.assertEqual(result.status, "ready")
                            self.assertLessEqual(result.planned_minutes, minutes)
                            for week in (False, True):
                                total = sum(planner.session_for(s, setup(goals, experience, minutes, on, recent), recovery=week)[1]
                                            for s in result.slots)
                                self.assertLessEqual(total, minutes)

    def test_budget_is_a_limit_not_a_target(self):
        result = planner.build(setup(experience="new", minutes=900, recent=1))
        self.assertLess(result.planned_minutes, 300)
        self.assertTrue(any("stays free" in note for note in result.notes))

    def test_too_little_time_says_so_instead_of_inventing_a_session(self):
        result = planner.build(setup(minutes=15))
        self.assertEqual(result.status, "too_little_time")
        self.assertEqual(result.slots, ())

    def test_lowest_priority_sessions_go_first_when_time_is_short(self):
        result = planner.build(setup(minutes=45))
        self.assertEqual([s.sport for s in result.slots], ["running"])
        self.assertTrue(any("main goal" in note for note in result.notes))

    def test_longest_session_is_respected(self):
        result = planner.build(setup(goals=(Goal("running", "primary", "further"),), minutes=600, recent=6, longest_session_minutes=45))
        self.assertTrue(result.slots)
        self.assertTrue(all(s.minutes <= 45 for s in result.slots))

    def test_a_long_session_that_cannot_fit_becomes_an_easy_one(self):
        result = planner.build(setup(goals=(Goal("cycling", "primary", "further"),), minutes=600, recent=6, on=(0, 2, 5), longest_session_minutes=45))
        self.assertNotIn("ride_long", [s.template_key for s in result.slots])


class DayTests(SimpleTestCase):
    def test_only_available_days_are_used(self):
        result = planner.build(setup(on=(1, 4, 6)))
        self.assertTrue({s.weekday for s in result.slots} <= {1, 4, 6})

    def test_one_session_per_day(self):
        result = planner.build(setup(ALL_THREE, "experienced", 900, (0, 1, 2, 3, 4, 5, 6), 8))
        weekdays = [s.weekday for s in result.slots]
        self.assertEqual(len(weekdays), len(set(weekdays)))

    def test_hard_sessions_are_never_side_by_side(self):
        two_quality = (Goal("cycling", "primary", "faster"), Goal("running", "secondary", "faster"))
        for on in ((0, 1, 2, 3), (0, 1, 2, 3, 4), (3, 4, 5, 6), (0, 1, 5, 6), (0, 1, 2, 3, 4, 5, 6)):
            result = planner.build(setup(two_quality, "experienced", 900, on, 8))
            hard = hard_slots(result)
            self.assertEqual(len(hard), 2, on)
            self.assertNotIn((hard[0].weekday - hard[1].weekday) % 7, (1, 6), on)

    def test_long_session_prefers_the_weekend(self):
        result = planner.build(setup(on=(0, 1, 3, 5)))
        long = next(s for s in result.slots if s.template_key == "run_long")
        self.assertEqual(long.weekday, 5)

    def test_lifting_avoids_consecutive_days(self):
        result = planner.build(setup(on=(0, 1, 3, 5, 6)))
        lifts = [s.weekday for s in result.slots if s.sport == "strength"]
        self.assertEqual(len(lifts), 2)
        self.assertNotIn((lifts[0] - lifts[1]) % 7, (1, 6))

    def test_no_days_is_a_clear_answer(self):
        self.assertEqual(planner.build(setup(on=())).status, "no_days")

    def test_too_few_days_for_every_sport_says_which_was_left_out(self):
        result = planner.build(setup(ALL_THREE, on=(2,)))
        self.assertEqual([s.sport for s in result.slots], ["cycling"])
        self.assertTrue(any("running and lifting aren’t" in note for note in result.notes))


class ExperienceTests(SimpleTestCase):
    def test_beginners_get_no_hard_sessions_and_few_short_ones(self):
        for minutes in (120, 300, 900):
            result = planner.build(setup(ALL_THREE, "new", minutes, (0, 1, 2, 3, 4, 5, 6), None))
            self.assertEqual(hard_slots(result), [])
            self.assertLessEqual(len(result.slots), 3)
            self.assertTrue(all(s.minutes <= 70 for s in result.slots))

    def test_beginner_frequency_ignores_a_large_budget(self):
        self.assertEqual(len(planner.build(setup(experience="new", minutes=1500, recent=0)).slots), 2)

    def test_at_most_one_session_more_than_recent_training(self):
        result = planner.build(setup((Goal("running", "primary", "further"),), "experienced", 900, (0, 1, 2, 3, 4, 5, 6), 4))
        self.assertEqual(len(result.slots), 5)

    def test_every_chosen_sport_gets_a_session_when_days_allow(self):
        result = planner.build(setup(ALL_THREE, "new", 300, (0, 2, 4), 0))
        self.assertEqual({s.sport for s in result.slots}, {"cycling", "running", "strength"})

    def test_primary_goal_gets_at_least_as_many_sessions(self):
        result = planner.build(setup(ALL_THREE, "experienced", 900, (0, 1, 2, 3, 4, 5, 6), 8))
        count = {sport: sum(s.sport == sport for s in result.slots) for sport in ("cycling", "running", "strength")}
        self.assertGreaterEqual(count["cycling"], count["running"])
        self.assertEqual(count["strength"], 1)  # maintained, not built

    def test_goal_changes_the_week(self):
        further = planner.build(setup((Goal("running", "primary", "further"),), recent=1, on=(0, 5)))
        faster = planner.build(setup((Goal("running", "primary", "faster"),), recent=1, on=(0, 5)))
        self.assertEqual({s.template_key for s in further.slots}, {"run_easy", "run_long"})
        # Threshold running needs 3 sessions a week already, so this athlete gets its tempo alternative.
        self.assertEqual({s.template_key for s in faster.slots}, {"run_easy", "run_tempo"})

    def test_assumed_training_is_labelled(self):
        result = planner.build(setup(recent=None))
        self.assertTrue(any("assumption" in line for line in result.assumptions))

    def test_same_input_same_week(self):
        self.assertEqual(planner.build(setup(ALL_THREE)), planner.build(setup(ALL_THREE)))


class TemplateTests(SimpleTestCase):
    def test_every_template_fills_its_duration_at_any_length(self):
        for template in plan_templates.TEMPLATES.values():
            if template.build is None:
                continue
            for minutes in range(template.min_minutes, template.max_minutes + 1, 5):
                segments = template.build(minutes)
                self.assertEqual(sum(s.minutes for s in segments), minutes, (template.key, minutes))
                self.assertTrue(all(s.minutes > 0 for s in segments), (template.key, minutes))
                self.assertTrue(all(1 <= s.effort <= 5 for s in segments))

    def test_every_lift_is_in_the_catalog(self):
        for sessions in plan_templates.LIFTS.values():
            for keys in sessions.values():
                for key in keys:
                    self.assertIn(key, EXERCISES)

    def test_home_lifting_needs_no_barbell(self):
        for equipment, allowed in (("dumbbells", {"dumbbell", "bodyweight"}), ("bodyweight", {"bodyweight"})):
            for keys in plan_templates.LIFTS[equipment].values():
                self.assertTrue({EXERCISES[k].equipment for k in keys} <= allowed)


class WeeksTests(SimpleTestCase):
    def test_last_week_is_lighter_and_has_no_hard_sessions(self):
        chosen = setup((Goal("running", "primary", "faster"),), "experienced", 480, (0, 2, 4, 5), 5)
        result = planner.build(chosen)
        sessions = planner.expand(result, chosen, MONDAY, 0)
        by_week = {week: [s for s in sessions if s.week_index == week] for week in range(4)}
        self.assertEqual(len(by_week), 4)
        self.assertLess(sum(s.minutes for s in by_week[3]), sum(s.minutes for s in by_week[0]))
        self.assertTrue(any(s.template.intensity == "hard" for s in by_week[0]))
        self.assertFalse(any(s.template.intensity == "hard" for s in by_week[3]))

    def test_starting_midweek_keeps_only_what_is_left(self):
        chosen = setup()
        result = planner.build(chosen)
        thursday = MONDAY + timedelta(days=3)
        sessions = planner.expand(result, chosen, thursday, 0)
        self.assertTrue(all(s.date >= thursday for s in sessions))
        self.assertEqual({s.date.weekday() for s in sessions}, {x.weekday for x in result.slots})

    def test_sunday_week_start(self):
        chosen = setup()
        sunday = MONDAY - timedelta(days=1)
        sessions = planner.expand(planner.build(chosen), chosen, sunday, 6)
        self.assertLess(max(s.date for s in sessions), sunday + timedelta(days=28))
        self.assertEqual(planner.plan_end(sunday, 6), sunday + timedelta(days=27))


SETUP_BODY = {
    "goals": [{"sport": "running", "role": "primary", "kind": "further"},
              {"sport": "strength", "role": "secondary", "kind": "stronger"}],
    "experience": "some", "recent_sessions_per_week": 3, "weekly_minutes": 300, "equipment": "full_gym",
    "days": [{"weekday": d, "time_of_day": "morning"} for d in (0, 2, 3, 5, 6)],
}


def put_setup(client, body=None):
    return client.put("/api/training-setup/", json.dumps(body or SETUP_BODY), content_type="application/json")


def local_today():
    return dj_timezone.now().date()


def noon(day):
    return datetime.combine(day, time(12), timezone.utc)


class JourneyTests(TestCase):
    """Account → goals → availability → plan → today, against the real endpoints."""

    def setUp(self):
        self.user = make_user("plan@example.com")
        self.client = client_for(self.user)

    def test_the_whole_journey(self):
        today = self.client.get("/api/today/").json()
        self.assertEqual(today["status"], "no_plan")

        self.assertEqual(put_setup(self.client).status_code, 200)
        self.assertEqual(TrainingGoal.objects.filter(owner=self.user, active=True).count(), 2)
        self.assertEqual(ScheduleAvailability.objects.filter(owner=self.user).count(), 5)

        proposal = self.client.get("/api/plan/proposal/").json()
        self.assertEqual(proposal["status"], "ready")
        self.assertLessEqual(proposal["planned_minutes"], 300)
        self.assertFalse(TrainingPlan.objects.filter(owner=self.user).exists(), "a proposal must not save anything")

        created = self.client.post("/api/plan/")
        self.assertEqual(created.status_code, 201)
        plan = TrainingPlan.objects.get(owner=self.user)
        self.assertEqual(plan.status, "active")
        self.assertEqual(plan.inputs["weekly_minutes"], 300)
        self.assertTrue(plan.sessions.exists())

        week = self.client.get("/api/plan/").json()
        self.assertEqual(week["status"], "ready")
        self.assertEqual(len(week["week"]["days"]), 7)
        self.assertLessEqual(week["week"]["planned_minutes"], 300)

        today = self.client.get("/api/today/").json()
        self.assertEqual(today["status"], "ready")
        self.assertTrue(today["sessions"] or today["upcoming"])

    def test_proposal_matches_what_gets_saved(self):
        put_setup(self.client)
        proposed = self.client.get("/api/plan/proposal/").json()
        self.client.post("/api/plan/")
        plan = TrainingPlan.objects.get(owner=self.user)
        second_week = plan.sessions.filter(week_index=1).order_by("date")
        self.assertEqual([(s.date.weekday(), s.template_key, s.minutes) for s in second_week],
                         [(d["weekday"], d["session"]["template_key"], d["session"]["minutes"]) for d in proposed["days"]])

    def test_plan_needs_a_setup(self):
        response = self.client.post("/api/plan/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get("/api/plan/proposal/").json()["status"], "no_setup")
        self.assertEqual(self.client.get("/api/plan/").json()["status"], "no_plan")

    def test_unknown_or_malformed_week_is_refused(self):
        self.assertEqual(self.client.get("/api/plan/?start=soon").status_code, 400)


class SetupValidationTests(TestCase):
    def setUp(self):
        self.client = client_for(make_user("valid@example.com"))

    def _rejected(self, field, **changes):
        response = put_setup(self.client, {**SETUP_BODY, **changes})
        self.assertEqual(response.status_code, 400)
        self.assertIn(field, response.json())

    def test_swimming_is_not_plannable_yet(self):
        self._rejected("goals", goals=[{"sport": "swimming", "role": "primary", "kind": "further"}])

    def test_exactly_one_main_goal(self):
        self._rejected("goals", goals=[{"sport": "running", "role": "secondary", "kind": "further"}])
        self._rejected("goals", goals=[{"sport": "running", "role": "primary", "kind": "further"},
                                       {"sport": "cycling", "role": "primary", "kind": "further"}])

    def test_goal_must_suit_the_sport(self):
        self._rejected("goals", goals=[{"sport": "strength", "role": "primary", "kind": "faster"}])

    def test_days_and_budget(self):
        self._rejected("days", days=[])
        self._rejected("days", days=[{"weekday": 1}, {"weekday": 1}])
        self._rejected("days", days=[{"weekday": 7}])
        self._rejected("weekly_minutes", weekly_minutes=10)


class GoalHistoryTests(TestCase):
    def setUp(self):
        self.user = make_user("goals@example.com")
        self.client = client_for(self.user)

    def test_changing_a_goal_keeps_the_old_one(self):
        put_setup(self.client)
        put_setup(self.client, {**SETUP_BODY, "goals": [{"sport": "cycling", "role": "primary", "kind": "faster"}]})
        goals = TrainingGoal.objects.filter(owner=self.user)
        self.assertEqual(list(goals.filter(active=True).values_list("sport", flat=True)), ["cycling"])
        self.assertEqual(goals.filter(active=False).count(), 2)
        self.assertTrue(all(g.ended_at for g in goals.filter(active=False)))

    def test_saving_the_same_goals_changes_nothing(self):
        put_setup(self.client)
        before = set(TrainingGoal.objects.values_list("id", flat=True))
        put_setup(self.client)
        self.assertEqual(set(TrainingGoal.objects.values_list("id", flat=True)), before)

    def test_changing_goals_never_touches_recorded_training(self):
        Activity.objects.create(owner=self.user, sport="running", name="Run", started_at=days_ago(1), source="manual", timer_seconds=1800)
        put_setup(self.client)
        put_setup(self.client, {**SETUP_BODY, "goals": [{"sport": "cycling", "role": "primary", "kind": "faster"}]})
        self.assertEqual(Activity.objects.filter(owner=self.user).count(), 1)

    def test_only_one_primary_goal_at_the_database(self):
        TrainingGoal.objects.create(owner=self.user, sport="running", role="primary", kind="further")
        with self.assertRaises(IntegrityError), transaction.atomic():
            TrainingGoal.objects.create(owner=self.user, sport="cycling", role="primary", kind="further")


class PlanReplacementTests(TestCase):
    def setUp(self):
        self.user = make_user("replace@example.com")
        self.client = client_for(self.user)
        put_setup(self.client)
        self.client.post("/api/plan/")

    def test_a_new_plan_replaces_but_keeps_the_old_one(self):
        first = TrainingPlan.objects.get(owner=self.user)
        self.client.post("/api/plan/")
        first.refresh_from_db()
        self.assertEqual(first.status, "replaced")
        self.assertTrue(first.sessions.exists())
        self.assertEqual(TrainingPlan.objects.filter(owner=self.user, status="active").count(), 1)

    def test_two_active_plans_cannot_exist(self):
        plan = TrainingPlan.objects.get(owner=self.user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TrainingPlan.objects.create(owner=self.user, start_date=plan.start_date, end_date=plan.end_date, planner_version="x",
                                        templates_version="x", weekly_minutes=60, inputs={})

    def test_completed_sessions_survive_a_new_plan(self):
        session = PlannedSession.objects.filter(owner=self.user).order_by("date").first()
        session.status = "completed"
        session.save()
        self.client.post("/api/plan/")
        week = self.client.get(f"/api/plan/?start={session.date.isoformat()}").json()
        shown = [s for day in week["week"]["days"] for s in day["sessions"]]
        self.assertIn(session.id, [s["id"] for s in shown])
        same_day = [s for s in shown if s["date"] == session.date.isoformat() and s["sport"] == session.sport]
        self.assertEqual(len(same_day), 1, "the new plan must not repeat a session already done that day")

    def test_replacing_a_plan_keeps_recorded_training(self):
        Activity.objects.create(owner=self.user, sport="running", name="Run", started_at=days_ago(0), source="manual", timer_seconds=1800)
        self.client.post("/api/plan/")
        self.assertEqual(Activity.objects.filter(owner=self.user).count(), 1)


class SessionStateTests(TestCase):
    def setUp(self):
        self.user = make_user("state@example.com")
        self.client = client_for(self.user)
        every_day = {**SETUP_BODY, "days": [{"weekday": d, "time_of_day": ""} for d in range(7)], "recent_sessions_per_week": 6}
        put_setup(self.client, every_day)
        self.client.post("/api/plan/")
        self.first = PlannedSession.objects.filter(owner=self.user).order_by("date").first()

    def _set(self, session, value):
        return post_json(self.client, f"/api/plan/sessions/{session.id}/status/", {"status": value})

    def test_mark_done_and_undo(self):
        done = self._set(self.first, "completed").json()
        self.assertEqual(done["state"], "completed")
        self.assertTrue(done["marked_done"])
        self.assertFalse(Activity.objects.filter(owner=self.user).exists(), "marking done must not invent an activity")
        self.assertNotEqual(self._set(self.first, "planned").json()["state"], "completed")

    def test_skip(self):
        self.assertEqual(self._set(self.first, "skipped").json()["state"], "skipped")

    def test_bad_status_is_refused(self):
        self.assertEqual(self._set(self.first, "crushed").status_code, 400)

    def test_recorded_activity_completes_the_session(self):
        moved = PlannedSession.objects.filter(owner=self.user).order_by("date").first()
        Activity.objects.create(owner=self.user, sport=moved.sport, name="Done", source="manual", timer_seconds=1800,
                                started_at=noon(moved.date))
        week = self.client.get(f"/api/plan/?start={moved.date.isoformat()}").json()
        shown = next(s for day in week["week"]["days"] for s in day["sessions"] if s["id"] == moved.id)
        self.assertEqual(shown["state"], "completed")
        self.assertIsNotNone(shown["activity_id"])
        self.assertEqual(PlannedSession.objects.get(pk=moved.pk).status, "planned", "reading must not change anything")

    def test_past_sessions_become_missed_and_are_not_made_up(self):
        past = self.first
        past.date = local_today() - timedelta(days=2)
        past.save()
        before = {s.id: (s.date, s.minutes) for s in PlannedSession.objects.filter(owner=self.user).exclude(pk=past.pk)}
        week = self.client.get(f"/api/plan/?start={past.date.isoformat()}").json()
        shown = next((s for day in week["week"]["days"] for s in day["sessions"] if s["id"] == past.id), None)
        self.assertEqual(shown["state"], "missed")
        after = {s.id: (s.date, s.minutes) for s in PlannedSession.objects.filter(owner=self.user).exclude(pk=past.pk)}
        self.assertEqual(before, after)

    def test_finished_plan_says_so(self):
        plan = TrainingPlan.objects.get(owner=self.user)
        plan.end_date = local_today() - timedelta(days=1)
        plan.save()
        PlannedSession.objects.filter(plan=plan).update(date=local_today() - timedelta(days=3))
        self.assertEqual(self.client.get("/api/today/").json()["status"], "finished")


class IsolationTests(TestCase):
    def setUp(self):
        self.mine, self.theirs = make_user("mine@example.com"), make_user("theirs@example.com")
        self.my_client, self.their_client = client_for(self.mine), client_for(self.theirs)
        put_setup(self.their_client)
        self.their_client.post("/api/plan/")

    def test_nothing_of_theirs_is_visible(self):
        self.assertEqual(self.my_client.get("/api/plan/").json()["status"], "no_plan")
        self.assertEqual(self.my_client.get("/api/today/").json()["status"], "no_plan")
        self.assertFalse(self.my_client.get("/api/training-setup/").json()["saved"])

    def test_their_session_cannot_be_changed(self):
        session = PlannedSession.objects.filter(owner=self.theirs).first()
        response = post_json(self.my_client, f"/api/plan/sessions/{session.id}/status/", {"status": "completed"})
        self.assertEqual(response.status_code, 404)
        session.refresh_from_db()
        self.assertEqual(session.status, "planned")

    def test_their_activity_never_completes_my_session(self):
        put_setup(self.my_client)
        self.my_client.post("/api/plan/")
        mine = PlannedSession.objects.filter(owner=self.mine).order_by("date").first()
        Activity.objects.create(owner=self.theirs, sport=mine.sport, name="Theirs", source="manual", timer_seconds=1800,
                                started_at=noon(mine.date))
        week = self.my_client.get(f"/api/plan/?start={mine.date.isoformat()}").json()
        shown = next(s for day in week["week"]["days"] for s in day["sessions"] if s["id"] == mine.id)
        self.assertIsNone(shown["activity_id"])

    def test_signed_out_is_refused(self):
        from django.test import Client
        for path in ("/api/plan/", "/api/today/", "/api/training-setup/", "/api/plan/proposal/"):
            self.assertEqual(Client().get(path).status_code, 401)

    def test_deleting_an_account_removes_its_plan_only(self):
        self.theirs.delete()
        self.assertFalse(TrainingPlan.objects.exists())
        self.assertFalse(PlannedSession.objects.exists())


class SessionContentTests(TestCase):
    def setUp(self):
        self.user = make_user("content@example.com")
        self.client = client_for(self.user)
        self.user.profile.weight_unit = "lb"
        self.user.profile.save()

    def _proposal(self, sport, kind):
        put_setup(self.client, {**SETUP_BODY, "goals": [{"sport": sport, "role": "primary", "kind": kind}]})
        return self.client.get("/api/plan/proposal/").json()

    def test_rides_have_no_watts_without_an_ftp(self):
        proposal = self._proposal("cycling", "further")
        segments = proposal["days"][0]["session"]["segments"]
        self.assertTrue(all(s["target"] is None for s in segments))
        self.assertTrue(any("FTP" in line for line in proposal["assumptions"]))

    def test_rides_show_watts_with_an_ftp(self):
        self.user.ftp_records.create(watts=200, effective_date=local_today())
        session = self._proposal("cycling", "further")["days"][0]["session"]
        steady = next(s for s in session["segments"] if s["label"] == "Steady")
        self.assertEqual(steady["target"], "112–150 W")
        self.assertEqual(session["headline"], "112–150 W")

    def test_lift_without_history_has_no_invented_target(self):
        session = self._proposal("strength", "stronger")["days"][0]["session"]
        self.assertTrue(session["exercises"])
        self.assertTrue(all(e["target"] is None for e in session["exercises"]))
        self.assertIsNone(session["headline"])

    def test_lift_target_comes_from_logged_sets(self):
        activity = Activity.objects.create(owner=self.user, sport="strength", name="Gym", started_at=days_ago(3), source="manual")
        StrengthSet.objects.create(activity=activity, position=0, exercise="squat", weight_kg=86.18, reps=7)
        session = self._proposal("strength", "stronger")["days"][0]["session"]
        squat = next(e for e in session["exercises"] if e["key"] == "squat")
        self.assertEqual(squat["target"], "Squat 190 × 8")
        self.assertEqual(session["headline"], "Squat 190 × 8")
        self.assertIn("190 lb × 7", squat["based_on"])

    def test_equipment_changes_the_lifts(self):
        put_setup(self.client, {**SETUP_BODY, "equipment": "bodyweight", "goals": [{"sport": "strength", "role": "primary", "kind": "stronger"}]})
        session = self.client.get("/api/plan/proposal/").json()["days"][0]["session"]
        self.assertTrue(all(EXERCISES[e["key"]].bodyweight for e in session["exercises"]))


class TrainingPathTests(TestCase):
    """The path on Today: real sessions and recordings, and no invented score."""

    def setUp(self):
        self.user = make_user("path@example.com")
        self.client = client_for(self.user)
        put_setup(self.client, {**SETUP_BODY, "days": [{"weekday": d, "time_of_day": ""} for d in (0, 2, 4, 5)], "recent_sessions_per_week": 3})
        self.client.post("/api/plan/")
        self.plan = TrainingPlan.objects.get(owner=self.user)

    def _path(self):
        return self.client.get("/api/today/").json()["path"]

    def test_every_day_of_the_block_is_there_once(self):
        path = self._path()
        self.assertEqual(len(path) % 7, 0)
        self.assertEqual([d["date"] for d in path], sorted({d["date"] for d in path}))
        self.assertEqual(sum(d["is_today"] for d in path), 1)
        self.assertEqual({d["week"] for d in path}, set(range(1, len(path) // 7 + 1)))

    def test_it_matches_the_saved_sessions(self):
        path = {d["date"]: d for d in self._path()}
        for session in PlannedSession.objects.filter(owner=self.user):
            day = path[session.date.isoformat()]
            self.assertEqual(day["title"], session.title)
            self.assertEqual(day["session"]["id"], session.id)
            self.assertGreater(day["height"], 0)

    def test_rest_days_sit_on_the_line(self):
        for day in self._path():
            if day["state"] in ("rest", "before_plan"):
                self.assertEqual(day["height"], 0)
                self.assertIsNone(day["title"])

    def test_heights_come_only_from_planned_work(self):
        path = self._path()
        self.assertEqual(max(d["height"] for d in path), 1.0)
        hard = [d for d in path if d["session"] and d["session"]["intensity"] == "hard" and not d["recovery"]]
        lighter_week = [d for d in path if d["recovery"] and d["session"]]
        if hard and lighter_week:
            self.assertLess(max(d["height"] for d in lighter_week), max(d["height"] for d in path))

    def test_done_missed_and_skipped_are_told_apart(self):
        rows = list(PlannedSession.objects.filter(owner=self.user).order_by("date"))
        rows[0].status = "completed"
        rows[0].save()
        rows[1].status = "skipped"
        rows[1].save()
        rows[2].date = local_today() - timedelta(days=1)
        rows[2].save()
        path = {d["date"]: d for d in self._path()}
        self.assertEqual(path[rows[0].date.isoformat()]["state"], "completed")
        self.assertEqual(path[rows[1].date.isoformat()]["state"], "skipped")
        self.assertEqual(path[rows[1].date.isoformat()]["height"], 0, "a skipped session did no work")
        if rows[2].date >= self.plan.start_date - timedelta(days=(self.plan.start_date.weekday())):
            self.assertEqual(path[rows[2].date.isoformat()]["state"], "missed")

    def test_a_dropped_session_doesnt_speak_for_a_day_with_another_session(self):
        first, second = PlannedSession.objects.filter(owner=self.user, week_index=2).order_by("date")[:2]
        first.status, first.change_note = "skipped", "Dropped this week"
        first.save()
        second.date = first.date
        second.save()
        day = next(d for d in self._path() if d["date"] == first.date.isoformat())
        self.assertEqual((day["title"], day["state"], day["session"]["id"]), (second.title, "upcoming", second.id))

    def test_a_recording_on_a_rest_day_counts_as_real_training(self):
        rest = next(d for d in self._path() if d["state"] == "rest")
        day = date.fromisoformat(rest["date"])
        activity = Activity.objects.create(owner=self.user, sport="swimming", name="Evening swim", source="manual", timer_seconds=1800, started_at=noon(day))
        shown = next(d for d in self._path() if d["date"] == rest["date"])
        self.assertEqual((shown["state"], shown["status_label"], shown["title"]), ("completed", "Recorded", "Evening swim"))
        self.assertEqual((shown["activity_id"], shown["planned"], shown["duration"]), (activity.id, False, "30 min"))

    def test_someone_elses_recording_never_appears(self):
        other = make_user("not-me@example.com")
        rest = next(d for d in self._path() if d["state"] == "rest")
        Activity.objects.create(owner=other, sport="running", name="Theirs", source="manual", timer_seconds=1800, started_at=noon(date.fromisoformat(rest["date"])))
        self.assertEqual(next(d for d in self._path() if d["date"] == rest["date"])["state"], "rest")

    def test_no_plan_no_path(self):
        client = client_for(make_user("empty-path@example.com"))
        today_state = client.get("/api/today/").json()
        self.assertEqual(today_state["path"], [])
        self.assertIsNone(today_state["primary_goal"])
        self.assertIsNone(today_state["insight"])


class TodayInsightTests(TestCase):
    def test_it_is_about_the_goal_and_short(self):
        user = make_user("insight@example.com")
        client = client_for(user)
        Activity.objects.create(owner=user, sport="running", name="Run", started_at=days_ago(3), source="manual", timer_seconds=3600, distance_m=10000)
        put_setup(client, SETUP_BODY)
        client.post("/api/plan/")
        state = client.get("/api/today/").json()
        self.assertEqual(state["primary_goal"], {"label": "Run further", "sport": "running"})
        self.assertEqual(state["insight"]["goal_label"], "Run further")
        self.assertIn("Longest run", state["insight"]["text"])
        self.assertLess(len(state["insight"]["text"].split()), 20)


class ExistingDataTests(TestCase):
    def setUp(self):
        self.user = make_user("existing@example.com")
        self.client = client_for(self.user)
        self.user.profile.primary_sport = "triathlon"
        self.user.profile.additional_sports = ["strength"]
        self.user.profile.save()

    def test_suggestions_come_from_chosen_sports_without_swimming(self):
        setup_state = self.client.get("/api/training-setup/").json()
        self.assertFalse(setup_state["saved"])
        self.assertEqual([g["sport"] for g in setup_state["goals"]], ["running", "cycling", "strength"])
        self.assertEqual([g["role"] for g in setup_state["goals"]], ["primary", "maintain", "maintain"])
        self.assertTrue(setup_state["has_swimming"])

    def test_suggestions_come_from_the_usual_week(self):
        WeeklySession.objects.create(owner=self.user, weekday=1, sport="running", focus="easy", minutes=45)
        WeeklySession.objects.create(owner=self.user, weekday=5, sport="cycling", focus="long", minutes=120)
        WeeklySession.objects.create(owner=self.user, weekday=3, sport="swimming", focus="technique", minutes=45)
        setup_state = self.client.get("/api/training-setup/").json()
        self.assertEqual([d["weekday"] for d in setup_state["days"]], [1, 5])
        self.assertEqual(setup_state["weekly_minutes"], 165)

    def test_recent_training_is_read_from_recordings(self):
        for n in range(12):
            Activity.objects.create(owner=self.user, sport="running", name=f"Run {n}", started_at=days_ago(n * 2), source="manual", timer_seconds=1800)
        self.assertEqual(self.client.get("/api/training-setup/").json()["recorded_sessions_per_week"], 3)
        body = {**SETUP_BODY, "recent_sessions_per_week": None}
        put_setup(self.client, body)
        self.assertTrue(any("from your last 4 weeks" in line for line in self.client.get("/api/plan/proposal/").json()["assumptions"]))

    def test_existing_analytics_still_answer_with_a_plan(self):
        Activity.objects.create(owner=self.user, sport="running", name="Run", started_at=days_ago(2), source="manual", timer_seconds=1800, distance_m=5000)
        put_setup(self.client)
        self.client.post("/api/plan/")
        for path in ("/api/activities/", "/api/progress/?sport=running&metric=time", "/api/training/calendar/", "/api/running/explorer/",
                     "/api/overview/running/", "/api/next-session/", "/api/account/export/", "/api/schedule/week/"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_overview_reads_the_next_session_from_the_plan(self):
        WeeklySession.objects.create(owner=self.user, weekday=dj_timezone.now().weekday(), sport="running", focus="tempo", minutes=45)
        every_day = {**SETUP_BODY, "days": [{"weekday": d, "time_of_day": ""} for d in range(7)],
                     "goals": [{"sport": "running", "role": "primary", "kind": "further"}]}
        put_setup(self.client, every_day)
        self.client.post("/api/plan/")
        first = PlannedSession.objects.filter(owner=self.user).order_by("date").first()
        next_up = self.client.get("/api/next-session/").json()["session"]
        self.assertEqual((next_up["date"], next_up["focus"]), (first.date.isoformat(), first.focus))

    def test_export_includes_goals_and_plans(self):
        put_setup(self.client)
        self.client.post("/api/plan/")
        export = self.client.get("/api/account/export/").json()
        self.assertEqual(export["format_version"], 6)
        self.assertEqual(export["training_setup"]["weekly_minutes"], 300)
        self.assertEqual(len(export["goals"]), 2)
        self.assertEqual(len(export["availability"]), 5)
        self.assertTrue(export["training_plans"][0]["sessions"])
