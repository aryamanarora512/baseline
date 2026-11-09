"""The session library and planner-2: every session well formed, hard work that builds
across a block, alternatives for what an athlete isn't ready for, and a whole-plan check
that holds for any setup."""

import random
from datetime import date

from django.test import SimpleTestCase

from training import plan_checks, plan_templates, planner
from training.plan_templates import TEMPLATES
from training.planner import Goal
from training.tests.test_planner import setup

MONDAY = date(2026, 11, 2)


def work(session) -> int:
    return sum(s["minutes"] for s in session.structure.get("segments", []) if s["effort"] >= 3)


class LibraryTests(SimpleTestCase):
    def test_every_session_fills_its_time_at_any_length_and_week(self):
        for template in TEMPLATES.values():
            if template.build is None:
                continue
            for minutes in range(template.min_minutes, template.max_minutes + 1, 5):
                for step in (None, 0, 1, 2):
                    blocks = template.build(minutes, step)
                    self.assertEqual(sum(b.minutes for b in blocks), minutes, (template.key, minutes, step))
                    self.assertTrue(all(b.minutes >= 1 and 1 <= b.effort <= 5 for b in blocks), (template.key, minutes, step))

    def test_ladders_only_ever_add_work(self):
        for template in TEMPLATES.values():
            rungs = template.ladder
            self.assertEqual([r.work for r in rungs], sorted({r.work for r in rungs}), template.key)
            self.assertEqual([r.span for r in rungs], sorted(r.span for r in rungs), template.key)
            if rungs:  # the smallest always fits the shortest session
                self.assertLessEqual(rungs[0].span + 15, template.min_minutes + 5, template.key)

    def test_alternatives_stay_in_the_sport_and_end_somewhere_anyone_can_go(self):
        beginner = setup(experience="new", recent=0)
        for template in TEMPLATES.values():
            for key in template.alternatives:
                self.assertEqual(TEMPLATES[key].sport, template.sport, template.key)
            if template.sport != "strength":
                chosen, _ = planner.choose(template.key, beginner)
                self.assertIsNone(planner.unsuited(chosen, beginner), template.key)

    def test_lifts_exist_for_every_equipment_a_session_allows(self):
        for template in TEMPLATES.values():
            if template.sport == "strength":
                for equipment in template.requires.equipment:
                    self.assertIn(template.key, plan_templates.LIFTS[equipment], (template.key, equipment))


class BlockTests(SimpleTestCase):
    def sessions(self, plan_setup):
        return planner.expand(planner.build(plan_setup), plan_setup, MONDAY, 0)

    def test_hard_work_grows_across_the_building_weeks(self):
        plan_setup = setup((Goal("cycling", "primary", "faster"),), experience="experienced", minutes=420, recent=5, has_ftp=True)
        sessions = self.sessions(plan_setup)
        by_week = [sum(work(s) for s in sessions if s.week_index == w and s.template.intensity == "hard") for w in range(3)]
        self.assertLess(by_week[0], by_week[2])
        self.assertLessEqual(by_week[0], by_week[1])
        self.assertFalse(any(s.template.intensity == "hard" for s in sessions if s.recovery_week))

    def test_a_long_session_grows_toward_full_length(self):
        plan_setup = setup((Goal("running", "primary", "further"),), minutes=300)
        long_runs = [s.minutes for s in self.sessions(plan_setup) if s.template.key == "run_long" and not s.recovery_week]
        self.assertEqual(long_runs, sorted(long_runs))
        self.assertLess(long_runs[0], long_runs[-1])

    def test_no_run_goes_more_than_ten_percent_past_the_longest_recent_one(self):
        plan_setup = setup((Goal("running", "primary", "further"),), minutes=420, longest_recent={"running": 45})
        sessions = self.sessions(plan_setup)
        self.assertTrue(sessions)
        self.assertTrue(all(s.minutes <= 45 for s in sessions if s.template.sport == "running"))  # 49.5, in 5-minute steps
        self.assertTrue(any("longest run in the last 30 days" in line for line in planner.build(plan_setup).assumptions))

    def test_too_short_a_recent_run_for_a_long_run_gets_an_easy_one(self):
        plan_setup = setup((Goal("running", "primary", "further"),), minutes=300, longest_recent={"running": 25})
        result = planner.build(plan_setup)
        self.assertNotIn("run_long", {s.template_key for s in result.slots})
        self.assertTrue(any("Long run needs room" in note for note in result.notes))

    def test_sweet_spot_without_an_ftp_becomes_tempo_and_says_so(self):
        result = planner.build(setup((Goal("cycling", "primary", "faster"),), recent=3, has_ftp=False))
        keys = {s.template_key for s in result.slots}
        self.assertIn("ride_tempo", keys)
        self.assertNotIn("ride_sweet_spot", keys)
        self.assertIn("Sweet spot ride needs an FTP, so this plan uses tempo ride instead.", result.notes)

    def test_maintaining_keeps_some_intensity_but_never_outgrows_the_main_goal(self):
        result = planner.build(setup((Goal("running", "primary", "faster"), Goal("cycling", "maintain")), minutes=360, recent=4))
        rides = [s for s in result.slots if s.sport == "cycling"]
        runs = [s for s in result.slots if s.sport == "running"]
        self.assertIn("ride_maintain", {s.template_key for s in rides})
        self.assertTrue(all(r.minutes <= max(s.minutes for s in runs) for r in rides))

    def test_new_athletes_who_dont_run_yet_start_with_walk_run(self):
        result = planner.build(setup((Goal("running", "primary", "further"),), experience="new", recent=0))
        self.assertIn("run_walk_run", {s.template_key for s in result.slots})


class PlanCheckTests(SimpleTestCase):
    def test_any_setup_gives_a_plan_that_passes_every_check(self):
        rng = random.Random(2026)
        sports = ("running", "cycling", "strength")
        for _ in range(600):
            chosen = rng.sample(sports, rng.randint(1, 3))
            roles = ["primary", *rng.sample(["secondary", "maintain", "maintain"], len(chosen) - 1)]
            goals = tuple(Goal(sport, role, "" if role == "maintain" else ("stronger" if sport == "strength" else rng.choice(["further", "faster"])))
                          for sport, role in zip(chosen, roles))
            on = tuple(sorted(rng.sample(range(7), rng.randint(1, 7))))
            plan_setup = setup(goals, experience=rng.choice(["new", "some", "experienced"]), minutes=rng.choice([30, 60, 150, 240, 360, 540, 900]),
                               on=on, recent=rng.choice([None, 0, 1, 3, 5]), has_ftp=rng.random() < 0.5, has_lifts=rng.random() < 0.5,
                               equipment=rng.choice(["full_gym", "dumbbells", "bodyweight"]),
                               longest_recent={"running": rng.choice([20, 35, 60, 95])} if rng.random() < 0.5 else {})
            result = planner.build(plan_setup)
            if result.status != "ready":
                continue
            found = plan_checks.problems(plan_setup, planner.expand(result, plan_setup, MONDAY, 0))
            self.assertEqual(found, [], plan_setup)

    def test_the_checks_catch_a_broken_plan(self):
        plan_setup = setup((Goal("running", "primary", "faster"),), experience="experienced", minutes=300, recent=5)
        sessions = planner.expand(planner.build(plan_setup), plan_setup, MONDAY, 0)
        hard = next(s for s in sessions if s.template.intensity == "hard")
        squeezed = [*sessions, planner.DatedSession(date.fromordinal(hard.date.toordinal() + 1), hard.week_index, False, "", hard.template,
                                                    hard.minutes, hard.structure)]
        self.assertIn("Two hard sessions are on consecutive days.", plan_checks.problems(plan_setup, squeezed))
        too_long = [planner.DatedSession(s.date, s.week_index, s.recovery_week, s.time_of_day, s.template, s.template.max_minutes + 5, s.structure)
                    if s is hard else s for s in sessions]
        self.assertTrue(any("outside" in p for p in plan_checks.problems(plan_setup, too_long)))
