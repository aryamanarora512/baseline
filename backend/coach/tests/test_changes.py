"""How a week changes: the rules, with no database and no model."""

from datetime import date, timedelta

from django.test import SimpleTestCase

from training import plan_changes
from training.plan_changes import ChangeRejected, Edit, Item, Week

TODAY = date(2026, 11, 4)  # a Wednesday
MONDAY = date(2026, 11, 2)


def on(day_offset: int) -> date:
    return MONDAY + timedelta(days=day_offset)


DONE_RUN = Item(1, on(0), "running", "run_easy", 50, open=False)
DONE_LIFT = Item(2, on(1), "strength", "lift_a", 60, open=False)
INTERVALS = Item(3, on(3), "running", "run_intervals", 50)
LIFT = Item(4, on(4), "strength", "lift_b", 60)
LONG_RUN = Item(5, on(5), "running", "run_long", 80)
RIDE = Item(6, on(6), "cycling", "ride_endurance", 60)
FULL_WEEK = (DONE_RUN, DONE_LIFT, INTERVALS, LIFT, LONG_RUN, RIDE)


def week(items=FULL_WEEK, usual=(0, 1, 2, 3, 4, 5, 6), blocked=(), limits=None, budget=400) -> Week:
    return Week(TODAY, MONDAY, MONDAY + timedelta(days=6), tuple(items), frozenset(usual), frozenset(blocked), limits or {}, budget)


class BlockDayTests(SimpleTestCase):
    def test_a_lost_session_moves_to_a_free_day(self):
        change = plan_changes.block_day(week(items=(INTERVALS, LIFT, LONG_RUN)), on(4))
        self.assertEqual(change.status, "ready")
        moved = change.edits[0]
        self.assertEqual(moved.session_id, LIFT.id)
        self.assertEqual(change.constraint, (on(4), None))
        self.assertEqual(moved.date, on(6), "the only free day that's still to come")

    def test_nothing_planned_means_nothing_changes(self):
        self.assertEqual(plan_changes.block_day(week(items=(LIFT,)), on(5)).status, "nothing_to_do")

    def test_a_past_day_is_refused(self):
        self.assertEqual(plan_changes.block_day(week(), on(0)).status, "not_possible")

    def test_finished_sessions_never_move(self):
        change = plan_changes.block_day(week(items=(Item(9, TODAY, "running", "run_easy", 40, open=False),)), TODAY)
        self.assertEqual(change.status, "nothing_to_do")

    def test_with_no_free_day_a_key_session_takes_an_easy_slot(self):
        # Every day from tomorrow is taken, and Thursday's session is the hard one.
        change = plan_changes.block_day(week(), on(3))
        by_id = {e.session_id: e for e in change.edits}
        self.assertIn(INTERVALS.id, by_id)
        dropped = [e for e in change.edits if e.dropped]
        self.assertEqual([e.session_id for e in dropped], [RIDE.id], "the easy session gives way, not the long run or the lift")
        self.assertIn("aren't made up", change.explanation)

    def test_with_no_free_day_an_easy_session_drops_out(self):
        change = plan_changes.block_day(week(), on(6))
        self.assertTrue(change.edits[0].dropped)
        self.assertIn("isn't made up", change.explanation)

    def test_kept_sport_is_left_alone(self):
        items = (INTERVALS, Item(4, on(4), "strength", "lift_b", 60))
        change = plan_changes.block_day(week(items=items, usual=(3, 4, 6)), on(3), ("strength",))
        self.assertEqual([e.session_id for e in change.edits], [INTERVALS.id])
        self.assertEqual(change.edits[0].date, on(6))
        self.assertIn("lifting stays where it is", change.explanation)

    def test_hard_sessions_are_not_moved_next_to_each_other(self):
        other_hard = Item(7, on(5), "cycling", "ride_tempo", 60)
        change = plan_changes.block_day(week(items=(INTERVALS, other_hard), usual=(3, 4, 5, 6)), on(3))
        self.assertNotIn(change.edits[0].date, (on(4), on(6)))


class LimitDayTests(SimpleTestCase):
    def test_a_session_that_can_shorten_does(self):
        change = plan_changes.limit_day(week(), on(3), 30)
        edit = change.edits[0]
        self.assertEqual((edit.session_id, edit.minutes, edit.date), (INTERVALS.id, 30, on(3)))
        self.assertIn("aren't added anywhere else", change.explanation, "lost time isn't made up")
        self.assertIn("repeats", change.explanation)
        self.assertEqual(change.constraint, (on(3), 30))

    def test_a_key_session_that_cannot_shorten_trades_with_one_that_can(self):
        change = plan_changes.limit_day(week(), on(5), 30)  # a long run can't be 30 minutes
        by_id = {e.session_id: e for e in change.edits}
        self.assertEqual(by_id[LONG_RUN.id].minutes, 80, "the long run keeps its length")
        self.assertNotEqual(by_id[LONG_RUN.id].date, on(5))
        others = [e for e in change.edits if e.session_id != LONG_RUN.id]
        self.assertEqual(others[0].date, on(5))
        self.assertLessEqual(others[0].minutes, 30)

    def test_a_key_session_moves_to_a_free_day_when_nothing_can_trade(self):
        change = plan_changes.limit_day(week(items=(LONG_RUN,), usual=(5, 6)), on(5), 30)
        self.assertEqual(change.edits[0].date, on(6))
        self.assertIn("is free", change.explanation)

    def test_already_short_enough(self):
        self.assertEqual(plan_changes.limit_day(week(), on(3), 60).status, "nothing_to_do")

    def test_too_short_for_anything_drops_it(self):
        change = plan_changes.limit_day(week(items=(RIDE,), usual=(6,)), on(6), 10)
        self.assertTrue(change.edits[0].dropped)


class MoveTests(SimpleTestCase):
    def test_to_a_free_day(self):
        change = plan_changes.move_session(week(items=(INTERVALS, LIFT)), INTERVALS.id, on(6))
        self.assertEqual([(e.session_id, e.date) for e in change.edits], [(INTERVALS.id, on(6))])

    def test_to_a_taken_day_swaps(self):
        change = plan_changes.move_session(week(), LONG_RUN.id, on(6))
        self.assertEqual({(e.session_id, e.date) for e in change.edits}, {(LONG_RUN.id, on(6)), (RIDE.id, on(5))})

    def test_refusals(self):
        self.assertEqual(plan_changes.move_session(week(), DONE_RUN.id, on(6)).status, "not_possible")
        self.assertEqual(plan_changes.move_session(week(), INTERVALS.id, on(1)).status, "not_possible")
        self.assertEqual(plan_changes.move_session(week(blocked=(on(6),)), INTERVALS.id, on(6)).status, "not_possible")
        self.assertEqual(plan_changes.move_session(week(), INTERVALS.id, on(9)).status, "not_possible")
        self.assertEqual(plan_changes.move_session(week(), 999, on(6)).status, "not_possible")

    def test_side_by_side_hard_sessions_are_allowed_when_asked_and_explained(self):
        other_hard = Item(7, on(6), "cycling", "ride_tempo", 60)
        change = plan_changes.move_session(week(items=(INTERVALS, other_hard)), INTERVALS.id, on(5))
        self.assertEqual(change.status, "ready")
        self.assertTrue(change.explicit)
        self.assertIn("side by side", change.explanation)
        plan_changes.validate(week(items=(INTERVALS, other_hard)), change)  # an explicit request passes

    def test_a_kept_sport_blocks_a_swap(self):
        self.assertEqual(plan_changes.move_session(week(), INTERVALS.id, on(4), ("strength",)).status, "not_possible")


class EaseTests(SimpleTestCase):
    def test_hard_becomes_easy(self):
        edit = plan_changes.ease_day(week(), on(3)).edits[0]
        self.assertEqual(edit.template_key, "run_easy")

    def test_a_lift_loses_a_set(self):
        edit = plan_changes.ease_day(week(), on(4)).edits[0]
        self.assertTrue(edit.fewer_sets)

    def test_long_gets_shorter(self):
        edit = plan_changes.ease_day(week(), on(5)).edits[0]
        self.assertEqual(edit.template_key, "run_long")
        self.assertLess(edit.minutes, 80)


class LimitWeekTests(SimpleTestCase):
    def test_easy_time_goes_before_hard_sessions(self):
        change = plan_changes.limit_week(week(), 240)
        edits = {e.session_id: e for e in change.edits}
        self.assertNotIn(INTERVALS.id, {i for i, e in edits.items() if e.dropped})
        self.assertIn(RIDE.id, edits)
        after = sum(i.minutes for i in plan_changes._after(week(), change.edits))
        self.assertLessEqual(after, 240)

    def test_already_fits(self):
        self.assertEqual(plan_changes.limit_week(week(), 900).status, "nothing_to_do")

    def test_small_budget_keeps_at_least_something_or_says_no(self):
        change = plan_changes.limit_week(week(), 110 + 30)
        self.assertIn(change.status, ("ready", "not_possible"))
        self.assertEqual(plan_changes.limit_week(week(), 110).status, "not_possible")


class ValidationTests(SimpleTestCase):
    """Invalid output, whoever produced it, goes no further."""

    def _rejected(self, edit: Edit, **week_args):
        with self.assertRaises(ChangeRejected):
            plan_changes.validate(week(**week_args), plan_changes.Change("ready", "x", (edit,)))

    def test_unknown_session(self):
        self._rejected(Edit(999, on(6), 40, "run_easy"))

    def test_finished_session(self):
        self._rejected(Edit(DONE_RUN.id, on(6), 40, "run_easy"))

    def test_past_day(self):
        self._rejected(Edit(INTERVALS.id, on(1), 40, "run_intervals"))

    def test_blocked_day(self):
        self._rejected(Edit(RIDE.id, on(2), 60, "ride_endurance"), blocked=(on(2),))

    def test_outside_the_week(self):
        self._rejected(Edit(INTERVALS.id, on(9), 40, "run_intervals"))

    def test_unknown_template_or_another_sport(self):
        self._rejected(Edit(INTERVALS.id, on(3), 40, "made_up"))
        self._rejected(Edit(INTERVALS.id, on(3), 40, "lift_a"))

    def test_impossible_length(self):
        self._rejected(Edit(INTERVALS.id, on(3), 5, "run_intervals"))
        self._rejected(Edit(INTERVALS.id, on(3), 300, "run_intervals"))

    def test_over_a_day_limit(self):
        self._rejected(Edit(RIDE.id, on(6), 60, "ride_endurance"), limits={on(6): 45})

    def test_two_sessions_on_one_day(self):
        self._rejected(Edit(RIDE.id, on(5), 60, "ride_endurance"))

    def test_over_budget(self):
        self._rejected(Edit(RIDE.id, on(6), 90, "ride_endurance"), budget=300)

    def test_hard_side_by_side_unless_asked(self):
        other_hard = Item(7, on(6), "cycling", "ride_tempo", 60)
        self._rejected(Edit(INTERVALS.id, on(5), 50, "run_intervals"), items=(INTERVALS, other_hard))
