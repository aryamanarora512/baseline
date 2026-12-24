"""Onboarding as a conversation: fixed questions read by rules, then an open answer that
becomes a setup for the athlete to check. Nothing is saved until they confirm it, the open
answer is never stored, and a model's reading only counts where the athlete's own words
back it up."""

import json
from datetime import date

from django.db import connection
from django.test import Client, SimpleTestCase, TestCase, override_settings

from accounts.models import Profile
from coach import onboarding, open_answer, providers
from training.models import PlannedSession, TrainingGoal, TrainingSetup
from training.tests.test_planner import put_setup
from training.tests.test_planning_api import client_for, make_user

TODAY = date(2026, 11, 15)  # a Sunday
ANSWERS = {"name": "Sam", "age": 21, "sports": ["running", "strength"], "experience": "some", "recent_sessions_per_week": 3,
           "weekly_minutes": 300, "days": [0, 2, 3, 5, 6], "equipment": "full_gym"}


def post(client, path, body):
    return client.post(path, json.dumps(body), content_type="application/json")


class FakeModel(providers.OllamaProvider):
    """A stand-in for Ollama that's running and gives these answers in order."""

    def __init__(self, *answers, up=True):
        remaining = list(answers)

        def transport(path, body, timeout):
            # Out of answers, it behaves like a model that stopped responding.
            answer = remaining.pop(0) if remaining else OSError("no more answers")
            if isinstance(answer, Exception):
                raise answer
            return {"message": {"content": answer if isinstance(answer, str) else json.dumps(answer)}}

        super().__init__(model="fake", transport=transport)
        self.up = up

    def available(self):
        return self.up


def model_answer(**fields):
    empty = {"goals": [], "event_date": None, "event_quote": None, "time_of_day": None, "time_quote": None,
             "unavailable_days": [], "days_quote": None, "longest_session_minutes": None, "longest_quote": None, "other": []}
    return {**empty, **fields}


def goal(sport, aim, quote, main=False):
    return {"sport": sport, "aim": aim, "main": main, "quote": quote}


class TypedAnswerTests(SimpleTestCase):
    def read(self, key, text, days=None):
        return onboarding.read_answer(key, text, TODAY, days)

    def test_a_name_however_it_is_given(self):
        self.assertEqual(self.read("name", "i'm sam")["value"], "Sam")
        self.assertEqual(self.read("name", "I’m Sam")["value"], "Sam")  # as the iPhone keyboard types it
        self.assertEqual(self.read("name", "Call me Ana-Lucía.")["value"], "Ana-Lucía")
        self.assertFalse(self.read("name", "42")["ok"])

    def test_an_age_or_a_birth_year(self):
        self.assertEqual(self.read("age", "I'm twenty one")["value"], 21)
        self.assertEqual(self.read("age", "born in 2005")["value"], 21)
        self.assertFalse(self.read("age", "a while")["ok"])

    def test_under_13s_are_told_baseline_isnt_for_them(self):
        answer = self.read("age", "12")
        self.assertTrue(answer["blocked"])
        self.assertIn("13 and over", answer["message"])

    def test_sports_including_a_triathlon_and_swims(self):
        self.assertEqual(self.read("sports", "running and some lifting")["value"], ["running", "strength"])
        self.assertEqual(self.read("sports", "triathlon")["value"], ["running", "cycling"])
        self.assertIn("can't plan swims", self.read("sports", "just swimming")["ask_again"])

    def test_experience_and_sessions(self):
        self.assertEqual(self.read("experience", "I've been racing for years")["value"], "experienced")
        self.assertEqual(self.read("experience", "just starting out")["value"], "new")
        self.assertEqual(self.read("sessions", "three times a week")["value"], 3)
        self.assertIsNone(self.read("sessions", "not sure, it varies")["value"])
        self.assertEqual(self.read("sessions", "none at the moment")["value"], 0)

    def test_days_with_exceptions_and_ranges(self):
        self.assertEqual(self.read("days", "weekdays except Wednesday")["value"], [0, 1, 3, 4])
        self.assertEqual(self.read("days", "every day but Sunday")["value"], [0, 1, 2, 3, 4, 5])
        self.assertEqual(self.read("days", "Mon, Wed and Sat")["value"], [0, 2, 5])
        self.assertEqual(self.read("days", "Monday to Thursday")["value"], [0, 1, 2, 3])
        self.assertFalse(self.read("days", "3 days")["ok"])

    def test_weekly_time_takes_the_lower_end_of_a_range(self):
        self.assertEqual(self.read("time", "4-5 hours")["value"], 240)
        self.assertEqual(self.read("time", "an hour a day", days=[0, 2, 4])["value"], 180)
        self.assertEqual(self.read("time", "6")["value"], 360)
        self.assertIn("at least 30 minutes", self.read("time", "10 minutes")["ask_again"])

    def test_equipment(self):
        self.assertEqual(self.read("equipment", "at home with dumbbells")["value"], "dumbbells")
        self.assertEqual(self.read("equipment", "campus gym")["value"], "full_gym")


class RulesReadingTests(SimpleTestCase):
    """With no model, rules read the open answer and say so."""

    def interpret(self, text, answers=None, **kwargs):
        return onboarding.interpret({**ANSWERS, **(answers or {})}, text, TODAY, model=None, **kwargs)

    def test_goals_come_with_the_athletes_own_words(self):
        text = "I want to run my first half marathon in April. I'd also like to keep lifting twice a week."
        result = self.interpret(text)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["input"]["goals"], [{"sport": "running", "role": "primary", "kind": "further", "target_date": None},
                                                    {"sport": "strength", "role": "maintain", "kind": "", "target_date": None}])
        for item in result["heard"]:
            if item["quote"]:
                self.assertIn(item["quote"].rstrip("…"), text)
        self.assertIn("April 2027. Tell me the day", " ".join(h["text"] for h in result["heard"]))
        self.assertIn("isn't running", result["notes"][0])

    def test_the_setup_is_one_the_forms_would_accept(self):
        result = self.interpret("Training for Ironman 70.3 Lake Placid on July 12", main_goal="running:further",
                                answers={"sports": ["running", "cycling"]})
        self.assertTrue(onboarding._valid(result["input"]))
        self.assertEqual(result["input"]["goals"][0], {"sport": "running", "role": "primary", "kind": "further", "target_date": "2027-07-12"})
        self.assertEqual(result["profile"]["additional_sports"], ["cycling", "triathlon"])
        self.assertIn("Swims aren't planned yet", " ".join(h["text"] for h in result["heard"]))

    def test_two_goals_and_no_favourite_asks_which_matters_most(self):
        result = self.interpret("Get stronger and run a 5k")
        self.assertEqual(result["status"], "choose_main")
        self.assertIsNone(result["input"])
        self.assertEqual({o["value"] for o in result["follow_up"]["options"]}, {"strength:stronger", "running:faster", "both"})
        self.assertIn("in your own words", result["reply"])
        answered = self.interpret("Get stronger and run a 5k", main_goal="strength:stronger")
        self.assertEqual([g["role"] for g in answered["input"]["goals"]], ["primary", "secondary"])
        self.assertEqual(answered["input"]["goals"][0]["sport"], "strength")

    def test_no_goal_found_offers_the_goals_for_the_sports_they_picked(self):
        result = self.interpret("I just want to feel better")
        self.assertEqual(result["status"], "choose_goal")
        self.assertEqual([o["value"] for o in result["follow_up"]["options"]], ["running:further", "running:faster", "strength:stronger"])
        self.assertIn("isn't running", result["reply"])
        self.assertEqual(self.interpret("")["reply"], "Which of these is closest to what you want?")

    def test_a_sport_they_picked_and_didnt_mention_is_kept_steady(self):
        result = self.interpret("I want to run faster")
        self.assertIn({"sport": "strength", "role": "maintain", "kind": "", "target_date": None}, result["input"]["goals"])
        self.assertIn("You picked it", " ".join(h["text"] for h in result["heard"]))

    def test_a_sport_they_dont_want_any_more_is_left_out(self):
        result = self.interpret("I don't want to run anymore, just lift and get stronger.")
        self.assertEqual([g["sport"] for g in result["input"]["goals"]], ["strength"])
        self.assertIn("No running", [h["text"] for h in result["heard"]])

    def test_days_they_cant_train_come_out_but_never_all_of_them(self):
        result = self.interpret("I want to run faster but I can't train on Mondays or Wednesdays")
        self.assertEqual([d["weekday"] for d in result["input"]["days"]], [3, 5, 6])
        everything = self.interpret("I want to run faster but I can't train on weekends", answers={"days": [5, 6]})
        self.assertEqual([d["weekday"] for d in everything["input"]["days"]], [5, 6])
        self.assertIn("leaves no days", " ".join(everything["notes"]))

    def test_lifting_without_saying_where_assumes_a_gym_and_says_so(self):
        result = self.interpret("I want to get stronger", answers={"sports": ["strength"], "equipment": ""})
        self.assertEqual(result["input"]["equipment"], "full_gym")
        self.assertIn("assumed you lift in a full gym", " ".join(result["notes"]))

    def test_an_injury_gets_a_safety_note_and_isnt_kept(self):
        result = self.interpret("My knee hurts on long runs, but I want to run further.")
        self.assertIn("doctor or physio", result["safety"]["text"])
        self.assertFalse(result["safety"]["urgent"])
        sore = self.interpret("I want to run further. My knee gets sore on long runs.")
        self.assertEqual(sore["safety"]["quote"], "My knee gets sore on long runs.")
        self.assertIsNone(self.interpret("My knees are fine, I just want to run further.")["safety"])
        urgent = self.interpret("I get chest pain when I run hard. I want to run faster.")
        self.assertTrue(urgent["safety"]["urgent"])
        self.assertIn("medical help now", urgent["safety"]["text"])

    def test_what_baseline_cant_plan_is_said_plainly(self):
        result = self.interpret("Lose about 10 pounds and get my 10k time down.", answers={"sports": ["running"]})
        self.assertIn("I don't plan for weight loss", " ".join(h["text"] for h in result["heard"]))

    def test_the_profile_never_carries_the_age(self):
        profile = self.interpret("I want to run faster")["profile"]
        self.assertEqual(profile, {"display_name": "Sam", "primary_sport": "running", "additional_sports": ["strength"]})
        self.assertEqual(self.interpret("I want to run faster")["reply"], "Here's what I heard, Sam. Tap anything that's wrong.")


class ModelReadingTests(SimpleTestCase):
    """The model only fills a form. Anything without the athlete's words behind it is dropped."""

    def interpret(self, text, model, answers=None, strategy="model", **kwargs):
        return onboarding.interpret({**ANSWERS, **(answers or {})}, text, TODAY, model=model, strategy=strategy, **kwargs)

    def test_a_goal_whose_words_arent_in_the_answer_is_dropped(self):
        text = "I want to run further."
        model = FakeModel(model_answer(goals=[goal("running", "further", "run further"),
                                              goal("strength", "stronger", "squat 200 kg", main=True)]))
        result = self.interpret(text, model)
        self.assertEqual(result["read_by"], "ollama:fake")
        self.assertEqual(result["input"]["goals"][0], {"sport": "running", "role": "primary", "kind": "further", "target_date": None})
        self.assertNotIn("secondary", [g["role"] for g in result["input"]["goals"]])

    def test_a_date_needs_its_month_in_their_words_and_code_sets_the_year(self):
        text = "I'd like to do the London marathon on 26 April"
        model = FakeModel(model_answer(goals=[goal("running", "further", "London marathon")], event_date="2026-04-26",
                                       event_quote="on 26 April"))
        self.assertEqual(self.interpret(text, model)["input"]["goals"][0]["target_date"], "2027-04-26")
        guessed = FakeModel(model_answer(goals=[goal("running", "further", "a marathon")], event_date="2027-04-01",
                                         event_quote="next spring"))
        self.assertIsNone(self.interpret("I want to run a marathon next spring", guessed)["input"]["goals"][0]["target_date"])

    def test_days_they_can_do_are_never_taken_as_days_they_cant(self):
        text = "I want to run faster but I can only train Tuesdays, Thursdays and Saturdays."
        backwards = FakeModel(model_answer(goals=[goal("running", "faster", "run faster")],
                                           unavailable_days=["tuesday", "thursday", "saturday"],
                                           days_quote="I can only train Tuesdays, Thursdays and Saturdays"))
        result = self.interpret(text, backwards, answers={"days": list(range(7))})
        self.assertEqual(len(result["input"]["days"]), 7)

    def test_a_session_length_must_match_their_words(self):
        text = "Ride further. I can't do more than 90 minutes per session."
        wrong = FakeModel(model_answer(goals=[goal("cycling", "further", "Ride further")], longest_session_minutes=120,
                                       longest_quote="can't do more than 90 minutes per session"))
        self.assertIsNone(self.interpret(text, wrong, answers={"sports": ["cycling"]})["input"]["longest_session_minutes"])

    def test_rules_come_first_and_the_model_fills_what_they_missed(self):
        text = "I want to run faster. Thursdays never work for me."
        model = FakeModel(model_answer(goals=[goal("running", "further", "run faster")], unavailable_days=["thursday"],
                                       days_quote="Thursdays never work"))
        result = self.interpret(text, model, strategy="rules_then_model")
        self.assertEqual(result["input"]["goals"][0]["kind"], "faster")  # the rules' reading of the goal
        self.assertNotIn(3, [d["weekday"] for d in result["input"]["days"]])  # the model's, which the rules missed
        self.assertEqual(result["read_by"], "rules+ollama:fake")

    def test_an_unusable_answer_falls_back_to_the_rules_and_says_so(self):
        result = self.interpret("I want to run faster", FakeModel("not json"))
        self.assertEqual(result["read_by"], "rules")
        self.assertIn("didn't make sense", result["notes"][0])

    def test_a_model_that_stops_responding_falls_back_to_the_rules(self):
        result = self.interpret("I want to run faster", FakeModel(OSError("connection refused")))
        self.assertEqual(result["status"], "ready")
        self.assertIn("isn't running", result["notes"][0])

    def test_safety_never_depends_on_the_model(self):
        model = FakeModel(model_answer(goals=[goal("running", "further", "run further")]))
        result = self.interpret("My achilles has been painful for weeks. I want to run further.", model)
        self.assertIsNotNone(result["safety"])

    def test_the_prompt_never_holds_anything_but_the_answer(self):
        seen = []
        model = FakeModel(model_answer())
        model.transport = lambda path, body, timeout: seen.append(body) or {"message": {"content": json.dumps(model_answer())}}
        self.interpret("I want to ride faster", model, answers={"name": "Sam", "sports": ["cycling"]})
        sent = json.dumps(seen)
        self.assertNotIn("Sam", sent)
        self.assertIn("I want to ride faster", sent)


@override_settings(COACH_PROVIDER="rules")
class OnboardingApiTests(TestCase):
    def setUp(self):
        self.user = make_user("onboard@example.com")
        self.client = client_for(self.user)

    def test_every_call_needs_a_signed_in_athlete(self):
        anonymous = Client()
        self.assertEqual(anonymous.get("/api/coach/onboarding/").status_code, 401)
        self.assertEqual(post(anonymous, "/api/coach/onboarding/answer/", {"key": "name", "text": "Sam"}).status_code, 401)
        self.assertEqual(post(anonymous, "/api/coach/onboarding/interpret/", {"answers": ANSWERS, "text": "hi"}).status_code, 401)

    def test_the_script_says_when_the_model_isnt_running(self):
        script = self.client.get("/api/coach/onboarding/").json()
        self.assertEqual([q["key"] for q in script["questions"]], onboarding.ANSWER_KEYS)
        self.assertFalse(script["model_available"])
        self.assertIn("isn't running", script["open_question"]["note"])

    def test_a_typed_answer(self):
        answer = post(self.client, "/api/coach/onboarding/answer/", {"key": "time", "text": "about 5 hours"}).json()
        self.assertEqual(answer, {"ok": True, "value": 300, "label": "5 h a week"})
        self.assertEqual(post(self.client, "/api/coach/onboarding/answer/", {"key": "weight", "text": "70"}).status_code, 400)

    def test_answers_are_checked_like_the_forms(self):
        for change in ({"age": 12}, {"sports": ["swimming"]}, {"days": []}, {"weekly_minutes": 10}):
            response = post(self.client, "/api/coach/onboarding/interpret/", {"answers": {**ANSWERS, **change}, "text": "run faster"})
            self.assertEqual(response.status_code, 400, change)

    def test_nothing_is_saved_and_the_open_answer_is_kept_nowhere(self):
        secret = "my physio says the left hamstring zq-4471 needs care, but I want to run further"
        response = post(self.client, "/api/coach/onboarding/interpret/", {"answers": ANSWERS, "text": secret})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TrainingSetup.objects.filter(owner=self.user).exists())
        self.assertFalse(TrainingGoal.objects.filter(owner=self.user).exists())
        self.assertEqual(Profile.objects.get(user=self.user).display_name, "")
        with connection.cursor() as cursor:
            for table in connection.introspection.table_names():
                cursor.execute(f'SELECT * FROM "{table}"')
                self.assertNotIn("zq-4471", repr(cursor.fetchall()), table)

    def test_what_they_confirm_saves_and_starts_like_the_forms(self):
        result = post(self.client, "/api/coach/onboarding/interpret/",
                      {"answers": ANSWERS, "text": "I want to run faster and keep lifting. Evenings only."}).json()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(self.client.patch("/api/profile/", json.dumps(result["profile"]), content_type="application/json").status_code, 200)
        self.assertEqual(put_setup(self.client, result["input"]).status_code, 200)
        self.assertEqual(self.client.post("/api/plan/").status_code, 201)
        self.assertTrue(PlannedSession.objects.filter(owner=self.user, time_of_day="evening").exists())
        profile = Profile.objects.get(user=self.user)
        self.assertEqual((profile.display_name, profile.primary_sport), ("Sam", "running"))

    def test_reading_one_athletes_answer_never_touches_anothers_setup(self):
        other = make_user("other@example.com")
        put_setup(client_for(other))
        before = list(TrainingGoal.objects.filter(owner=other).values_list("sport", "role", "kind"))
        post(self.client, "/api/coach/onboarding/interpret/", {"answers": ANSWERS, "text": "I want to ride further and stop lifting"})
        self.assertEqual(list(TrainingGoal.objects.filter(owner=other).values_list("sport", "role", "kind")), before)


class AgeIsNeverStoredTests(TestCase):
    def test_the_profile_has_no_age_or_birth_year(self):
        client = client_for(make_user("age@example.com"))
        profile = client.get("/api/profile/").json()
        self.assertFalse({"age", "birth_year"} & set(profile))
        self.assertFalse(any("birth" in f.name or f.name == "age" for f in Profile._meta.get_fields()))


class QuoteTests(SimpleTestCase):
    def test_a_quote_is_found_however_it_is_spaced_or_cased(self):
        self.assertEqual(open_answer.found_in("london  MARATHON", "I'd like to do the London marathon"), "London marathon")
        self.assertIsNone(open_answer.found_in("Boston marathon", "I'd like to do the London marathon"))
        self.assertIsNone(open_answer.found_in("", "anything"))

    def test_a_dotted_number_doesnt_end_a_sentence(self):
        self.assertEqual(open_answer.sentences("Ironman 70.3 in July. Then rest."), ["Ironman 70.3 in July.", "Then rest."])
