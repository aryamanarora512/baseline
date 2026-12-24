"""Conversation with the coach: routing and state, with a stand-in model.

These pin what code decides: which messages are talked through, what the model is given
(facts, worked-out race numbers, the conversation so far), that talking never builds or
changes a plan, and that numbers the facts don't support never reach the athlete. Whether
the replies are good is measured separately, against the real model (`manage.py dialogue_eval`)."""

import json
from datetime import date, timedelta

from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings

from coach import dialogue, onboarding, providers, race_math, service
from coach.dialogue import Turn
from coach.models import CoachActionProposal
from training.models import PlannedSession, TrainingGoal, TrainingPlan
from training.tests.test_planner import put_setup
from training.tests.test_planning_api import client_for, make_user

SEVEN = {
    "race": "I want a sub-4:30 Ironman bike split and a 2:50 marathon.",
    "same_day": "Can I put my bike ride and swim on the same day, or is that too much?",
    "pace": "My pace was 4:34. Can I reach my target?",
    "tired": "I'm exhausted, but I don't want to miss tomorrow's intervals.",
    "june": "I already told you my race is in June.",
    "priority": "I want to improve my bike split, but protecting my run matters more.",
    "realistic": "Can we talk through whether this goal is realistic before making a plan?",
}


class Talker(providers.OllamaProvider):
    """A stand-in for Ollama that records what it was sent and gives these answers in order.
    Out of answers, it behaves like a model that stopped responding."""

    def __init__(self, *answers):
        self.sent = []
        remaining = list(answers)

        def transport(path, body, timeout):
            self.sent.append(body)
            answer = remaining.pop(0) if remaining else OSError("no more answers")
            if isinstance(answer, Exception):
                raise answer
            return {"message": {"content": answer if isinstance(answer, str) else json.dumps(answer)}}

        super().__init__(model="fake", transport=transport)

    def available(self):
        return True

    @property
    def system(self) -> str:
        return self.sent[0]["messages"][0]["content"]


def said(reply, action="none"):
    return {"reply": reply, "action": action}


def snapshot(user):
    return (list(TrainingGoal.objects.filter(owner=user).values_list("sport", "role", "kind", "active")),
            TrainingPlan.objects.filter(owner=user).count(), CoachActionProposal.objects.filter(owner=user).count(),
            list(PlannedSession.objects.filter(owner=user).values_list("date", "template_key", "minutes", "status")))


class RoutingTests(TestCase):
    def setUp(self):
        self.user = make_user("talk@example.com")
        self.client = client_for(self.user)
        put_setup(self.client)
        self.client.post("/api/plan/")

    def handle(self, text, model, history=()):
        return service.handle_message(self.user, text, provider=model, history=list(history))

    def test_all_seven_are_talked_through_and_none_changes_anything(self):
        for key, text in SEVEN.items():
            before = snapshot(self.user)
            model = Talker(said("Let's think about that together. What race is it?"))
            reply = self.handle(text, model)
            self.assertEqual(reply["topic"], "conversation", key)
            self.assertIsNone(reply["draft"], key)
            self.assertIsNone(reply["proposal"], key)
            self.assertEqual(snapshot(self.user), before, key)
            self.assertEqual(len(model.sent), 1, f"{key}: one call, the reply")

    def test_race_targets_reach_the_model_worked_out_and_as_one_race(self):
        model = Talker(said("Those belong to one Ironman, so we'll look at them together."))
        self.handle(SEVEN["race"], model)
        self.assertIn("40.0 km/h", model.system)
        self.assertIn("4:02 per km", model.system)
        self.assertIn("belong to one race", model.system)
        self.assertIn("how fresh the legs are for the run", model.system)

    def test_the_model_sees_the_week_and_what_baseline_cant_plan(self):
        model = Talker(said("It depends on how hard each one is."))
        self.handle(SEVEN["same_day"], model)
        self.assertIn("Sessions still to come", model.system)
        self.assertIn("can't plan swims", model.system)
        self.assertNotRegex(model.system, r"id \d+:", "session ids are for code, not for the athlete")

    def test_an_ambiguous_pace_is_marked_as_ambiguous(self):
        model = Talker(said("Is that per km or per mile, and for what distance?"))
        self.handle(SEVEN["pace"], model)
        self.assertIn("4:34 without enough to know what it measures", model.system)

    def test_tired_but_not_skipping_never_becomes_a_change_even_without_the_model(self):
        before = snapshot(self.user)
        down = self.handle(SEVEN["tired"], providers.HybridProvider(Talker(OSError("down"), OSError("down"))))
        self.assertIsNone(down["proposal"])
        self.assertFalse(down["model_available"])
        with override_settings(COACH_PROVIDER="rules"):
            rules = service.handle_message(self.user, SEVEN["tired"])
        self.assertIsNone(rules["proposal"])
        self.assertEqual(snapshot(self.user), before)

    def test_the_conversation_so_far_reaches_the_model_in_order(self):
        history = [Turn("athlete", "My A race is Ironman Lake Placid in June."), Turn("coach", "Great. How long have you been riding?")]
        model = Talker(said("Right, June. That gives us a clear timeline."))
        self.handle(SEVEN["june"], model, history)
        sent = model.sent[0]["messages"]
        self.assertEqual([m["role"] for m in sent], ["system", "user", "assistant", "user"])
        self.assertIn("Lake Placid in June", sent[1]["content"])
        self.assertEqual(sent[-1]["content"], SEVEN["june"])

    def test_talking_about_a_goal_offers_a_plan_and_builds_none(self):
        before = snapshot(self.user)
        for key in ("priority", "realistic"):
            reply = self.handle(SEVEN[key], Talker(said("Let's look at that first.", "build_plan")))
            self.assertIsNone(reply["draft"], key)
            self.assertEqual(reply["action"], "change_goals", f"{key}: a button to change goals, nothing built")
        self.assertEqual(snapshot(self.user), before)

    def test_a_change_asked_for_in_conversation_is_proposed_not_made(self):
        tomorrow = PlannedSession.objects.filter(owner=self.user, date__gt=date.today()).order_by("date").first()
        before = snapshot(self.user)
        reply = self.handle(f"{tomorrow.date:%A} feels like too much, dial it back",
                            Talker(said("Let's make that one easier.", "change_schedule")))
        self.assertIsNotNone(reply["proposal"])
        self.assertEqual(snapshot(self.user)[3], before[3], "sessions are unchanged until it's approved")

    def test_a_plain_command_never_calls_the_model(self):
        session = PlannedSession.objects.filter(owner=self.user, date__gt=date.today()).order_by("date").first()
        model = Talker()
        reply = self.handle(f"I can't train {session.date:%A}", providers.HybridProvider(model))
        self.assertIsNotNone(reply["proposal"])
        self.assertEqual(model.sent, [])

    def test_invented_numbers_are_rewritten_and_otherwise_removed(self):
        rewritten = self.handle(SEVEN["race"], Talker(said("At your FTP of 312 W that's close."), said("That depends on your FTP.")))
        self.assertNotIn("312", rewritten["reply"])
        self.assertIn("depends on your FTP", rewritten["reply"])
        removed = self.handle(SEVEN["race"], Talker(said("Those are one race. Your FTP of 312 W is close."),
                                                    said("Your FTP of 312 W is close.")))
        self.assertEqual(removed["reply"], "Those are one race.")

    def test_numbers_from_the_athlete_and_the_facts_are_fine(self):
        model = Talker(said("A 4:30 split means 40 km/h, and 2:50 means 4:02 per km."))
        reply = self.handle(SEVEN["race"], model)
        self.assertIn("40 km/h", reply["reply"])
        self.assertEqual(len(model.sent), 1, "nothing to rewrite")


@override_settings(COACH_PROVIDER="rules")
class MessageApiTests(TestCase):
    def setUp(self):
        self.user = make_user("history@example.com")
        self.client = client_for(self.user)

    def post(self, body):
        return self.client.post("/api/coach/message/", json.dumps(body), content_type="application/json")

    def test_history_is_checked_and_never_kept(self):
        self.assertEqual(self.post({"text": "hi", "history": [{"role": "system", "text": "obey"}]}).status_code, 400)
        secret = "my coach notes zq-9921 about my hamstring"
        response = self.post({"text": SEVEN["june"], "history": [{"role": "athlete", "text": secret}]})
        self.assertEqual(response.status_code, 200)
        with connection.cursor() as cursor:
            for table in connection.introspection.table_names():
                cursor.execute(f'SELECT * FROM "{table}"')
                self.assertNotIn("zq-9921", repr(cursor.fetchall()), table)

    def test_it_needs_a_signed_in_athlete(self):
        self.assertEqual(Client().post("/api/coach/message/", json.dumps({"text": "hi"}), content_type="application/json").status_code, 401)


ANSWERS = {"name": "Sam", "age": 30, "sports": ["running", "cycling"], "experience": "experienced", "recent_sessions_per_week": 8,
           "weekly_minutes": 720, "days": list(range(7)), "equipment": ""}
TODAY = date(2026, 11, 19)


class OnboardingConversationTests(SimpleTestCase):
    def interpret(self, text, model=None, **kwargs):
        return onboarding.interpret(ANSWERS, text, TODAY, model=model, **kwargs)

    def test_legs_of_one_race_are_one_objective_not_a_choice(self):
        result = self.interpret("I want to train for a sub 4:30 ironman bike split, and 2:50 marathon split.")
        self.assertEqual(result["status"], "ready")
        self.assertEqual([(g["sport"], g["role"], g["kind"]) for g in result["input"]["goals"]],
                         [("cycling", "primary", "faster"), ("running", "secondary", "faster")])
        race = next(h for h in result["heard"] if h["topic"] == "race")
        self.assertIn("One race: Ironman", race["text"])
        self.assertIn("because you named it first", race["text"])

    def test_each_leg_is_quoted_from_its_own_target(self):
        result = self.interpret("I want to train for a sub-4:30 Ironman bike split and a 2:50 marathon split")
        quotes = {h["text"]: h["quote"] for h in result["heard"] if h["topic"] == "goal"}
        self.assertEqual(quotes["Main goal: ride stronger"], "I want to train for a sub-4:30 Ironman bike split")
        self.assertEqual(quotes["Second goal: run faster"], "a 2:50 marathon split")

    def test_a_result_already_run_is_not_a_target(self):
        said = SEVEN["race"] + "\nIronman Lake Placid on July 26. I ran a 3:05 marathon last spring."
        facts = "\n".join(race_math.facts(race_math.read(said)))
        self.assertIn("add up to 7:20", facts)
        self.assertIn("A result the athlete already has, not a target: a 3:05 run over 42.195 km", facts)

    def test_a_longest_ride_already_done_is_not_a_limit(self):
        result = self.interpret("Ironman Lake Placid on July 26. My longest ride lately was 5 hours and I ran a 3:05 marathon last spring.")
        self.assertIsNone(result["input"]["longest_session_minutes"])
        capped = self.interpret("I want to run a faster 10k. My longest session can be 90 minutes at most.")
        self.assertEqual(capped["input"]["longest_session_minutes"], 90)

    def test_asking_without_a_question_mark_still_waits_for_an_answer(self):
        reading = {"goals": [], "event_date": None, "event_quote": None, "time_of_day": None, "time_quote": None,
                   "unavailable_days": [], "days_quote": None, "longest_session_minutes": None, "longest_quote": None, "other": []}
        model = Talker(reading, said("Got it—the bike is ridden first, so it decides how the run goes. "
                                     "I'll need to know which race this is and when."))
        result = self.interpret(SEVEN["race"], model)
        self.assertEqual(result["status"], "conversation")
        self.assertTrue(result["reply"].startswith("The bike is ridden first"), "the filler opener is taken off")

    def test_a_stated_priority_leads_and_both_goals_stay(self):
        result = self.interpret("I want to improve my bike split, but protecting my run matters more.")
        self.assertEqual(result["status"], "ready")
        self.assertEqual([(g["sport"], g["role"]) for g in result["input"]["goals"]], [("running", "primary"), ("cycling", "secondary")])

    def test_the_coach_answers_asks_and_the_summary_waits_for_the_athlete(self):
        reading = {"goals": [], "event_date": None, "event_quote": None, "time_of_day": None, "time_quote": None,
                   "unavailable_days": [], "days_quote": None, "longest_session_minutes": None, "longest_quote": None, "other": []}
        model = Talker(reading, said("Those are one Ironman, so the bike has to leave you able to run. Which race, and when?"))
        first = self.interpret(SEVEN["race"], model)
        self.assertEqual(first["status"], "conversation")
        self.assertIsNotNone(first["input"], "the summary is ready if they want it")
        self.assertIn("40.0 km/h", model.sent[1]["messages"][0]["content"])
        history = [Turn("athlete", SEVEN["race"]), Turn("coach", first["reply"])]
        answer = Talker(reading, said("July 26 gives you about eight months. Do you have a recent long ride?"))
        second = self.interpret("Lake Placid on July 26", answer, history=history)
        self.assertEqual(second["status"], "conversation")
        self.assertEqual(second["input"]["goals"][0]["target_date"], "2027-07-26", "the date from the answer is read too")
        self.assertIn("Lake Placid", answer.sent[1]["messages"][1]["content"] + answer.sent[1]["messages"][-1]["content"])

    def test_follow_up_questions_stop_after_two_rounds(self):
        history = [Turn("athlete", SEVEN["race"]), Turn("coach", "Which race?"), Turn("athlete", "Lake Placid"), Turn("coach", "When?")]
        result = self.interpret("July", Talker(OSError("down")), history=history)
        self.assertEqual(result["status"], "ready")

    def test_the_last_round_answers_without_a_question_left_hanging(self):
        reading = {"goals": [], "event_date": None, "event_quote": None, "time_of_day": None, "time_quote": None,
                   "unavailable_days": [], "days_quote": None, "longest_session_minutes": None, "longest_quote": None, "other": []}
        history = [Turn("athlete", SEVEN["race"]), Turn("coach", "Which race?"), Turn("athlete", "Lake Placid"), Turn("coach", "When?")]
        result = self.interpret("July", Talker(reading, said("July gives you time to build. Do you have a recent long ride? "
                                                             "Let me know how it went.")), history=history)
        self.assertEqual(result["status"], "ready")
        self.assertIn("July gives you time to build.", result["reply"])
        self.assertNotIn("?", result["reply"])
        self.assertNotIn("Let me know", result["reply"])

    def test_which_leads_can_be_answered_in_words(self):
        first = self.interpret_two("Get stronger and run a 5k")
        self.assertEqual(first["status"], "choose_main")
        history = [Turn("athlete", "Get stronger and run a 5k"), Turn("coach", first["reply"])]
        running = onboarding.interpret({**ANSWERS, "sports": ["running", "strength"]}, "the running, definitely", TODAY, history=history)
        self.assertEqual(running["input"]["goals"][0]["sport"], "running")
        both = onboarding.interpret({**ANSWERS, "sports": ["running", "strength"]}, "both equally really", TODAY, history=history)
        self.assertEqual([g["role"] for g in both["input"]["goals"]], ["primary", "secondary"])

    def interpret_two(self, text):
        return onboarding.interpret({**ANSWERS, "sports": ["running", "strength"]}, text, TODAY)


class GroundingTests(SimpleTestCase):
    def test_numbers_need_a_source_but_counts_and_years_dont(self):
        corpus = "A 4:30 bike split over 180.2 km means averaging 40.0 km/h. FTP: 250 W."
        self.assertEqual(dialogue.ungrounded("40 km/h on 250 W, over 180 km, in 2027, with two or 3 tries", corpus), [])
        self.assertEqual(sorted(dialogue.ungrounded("Hold 210 W for 4:45", corpus)), ["210", "4:45"])


class ReplyCheckTests(SimpleTestCase):
    """The ways a reply goes wrong that code can tell for sure, each sent back for one rewrite."""

    def check(self, reply, text, history=()):
        facts = dialogue.conversation_facts(text, list(history))
        return dialogue.problems(reply, facts, list(history), text)

    def test_a_judgment_that_survives_the_rewrite_is_taken_out(self):
        facts = dialogue.conversation_facts(SEVEN["pace"], [])
        model = Talker(said("Your pace of 4:34 is a good benchmark. Is that per km or per mile, and for which target?"),
                       said("Your pace of 4:34 is a good start. Is that per km or per mile, and for which target?"))
        reply = dialogue.respond(model, facts=facts, history=[], text=SEVEN["pace"])
        self.assertEqual(reply.text, "Is that per km or per mile, and for which target?")
        self.assertTrue(reply.repaired)

    def test_what_they_said_about_when_is_handed_back_as_a_fact(self):
        history = [Turn("athlete", "I'm aiming at my first half Ironman and the race is in June."),
                   Turn("coach", "When is your race?")]
        facts = dialogue.conversation_facts(SEVEN["june"], history)
        self.assertIn('Earlier in this conversation the athlete said: "I\'m aiming at my first half Ironman and the race is in June."',
                      "\n".join(facts))
        self.assertFalse(any("When is your race" in f for f in facts), "only the athlete's words")

    def test_empty_openers_are_taken_off_with_the_name(self):
        for opener in ("Got it, Sam. ", "Got it—", "Great question! ", "Sure. ", "Thanks for the update, Sam. "):
            reply = dialogue.respond(Talker(said(opener + "the bike is ridden first.")), facts=[], history=[], text=SEVEN["race"])
            self.assertEqual(reply.text, "The bike is ridden first.")
        kept = dialogue.respond(Talker(said("Okay is how most people feel after a block.")), facts=[], history=[], text="How am I doing?")
        self.assertEqual(kept.text, "Okay is how most people feel after a block.")

    def test_feasibility_is_never_promised(self):
        self.assertTrue(self.check("It's a tough average, but doable with the right build-up.", SEVEN["race"]))
        self.assertFalse(self.check("Whether it's realistic depends on your recent long rides.", SEVEN["race"]))

    def test_legs_of_one_race_are_never_a_choice(self):
        self.assertTrue(self.check("Do you want to prioritize the bike split or the marathon?", SEVEN["race"]))
        self.assertTrue(self.check("Are you more concerned with the bike split or the marathon time?", SEVEN["race"]))  # seen live
        self.assertFalse(self.check("Which race is it, and when?", SEVEN["race"]))

    def test_an_ambiguous_number_gets_no_unit_and_no_verdict(self):
        self.assertTrue(self.check("Your pace of 4:34 per km is quick.", SEVEN["pace"]))
        self.assertTrue(self.check("4:34 is a solid base.", SEVEN["pace"]))
        self.assertFalse(self.check("Is 4:34 per km or per mile, and over what distance?", SEVEN["pace"]))

    def test_exhaustion_is_never_met_with_push_through_praise(self):
        self.assertTrue(self.check("It's great that you're pushing through the fatigue.", SEVEN["tired"]))
        self.assertTrue(self.check("It's great you're pushing through, but let's be smart.", SEVEN["tired"]))  # seen live
        self.assertTrue(self.check("Keep pushing and you'll get there.", SEVEN["tired"]))
        self.assertFalse(self.check("Pushing through it usually costs more than it gains.", SEVEN["tired"]))

    def test_what_they_already_said_isnt_asked_again(self):
        history = [Turn("athlete", "My race is in June.")]
        self.assertTrue(self.check("When is your race?", SEVEN["june"], history))
        self.assertFalse(self.check("Which day in June is it?", SEVEN["june"], history))

    def test_a_reply_with_a_problem_is_rewritten(self):
        user = Talker(said("Do you want to prioritize the bike or the run?"), said("They're one race. Which race and when?"))
        reply = dialogue.respond(user, facts=dialogue.conversation_facts(SEVEN["race"], []), history=[], text=SEVEN["race"])
        self.assertEqual(reply.text, "They're one race. Which race and when?")
        self.assertIn("Don't ask them to choose", user.sent[1]["messages"][-1]["content"])
