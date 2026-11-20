"""Turns a sentence into what the athlete wants, using plain rules.

No model involved: this is what runs when the language model isn't available, and
it's the baseline a model has to beat (see coach_eval). Being unsure is fine. It asks
rather than guesses, and whatever it decides still has to pass plan_changes and the
athlete's approval, so a wrong reading can't change anything by itself.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Ask:
    """What the athlete wants, in Baseline's terms."""
    action: str
    # Changes: block_day, limit_day, limit_week, move, ease.
    # Answers: today, next, progress, explain, metric_ftp, metric_hours.
    # Conversation: readiness, workout, recovery, recent, improve, triathlon (see `conversation`).
    # A new plan: design (goals, and minutes a week when they said).
    # Others: knowledge, change_goals, clarify, unsupported, chat, general, none, invalid.
    day: date | None = None
    to_day: date | None = None
    minutes: int | None = None
    session_id: int | None = None
    session_hint: str | None = None
    keep_sports: tuple[str, ...] = ()
    reply: str | None = None  # a model's words, or the question to ask back
    suggestions: tuple[str, ...] = ()
    decided_by: str | None = None  # "rules" or the model, when more than one could have
    used: tuple[str, ...] = ()  # the knowledge entries an answer relies on
    goals: tuple[tuple[str, str, str], ...] = ()  # a plan request: (sport, role, kind), main goal first
    # Conversation (readiness, progress, workout, recovery, recent, improve, triathlon):
    sport: str | None = None  # the sport a question or workout is about
    kind: str | None = None  # a workout's kind (threshold, easy...) or a goal's (faster, further, stronger)
    activity: str | None = None  # something they did outside the plan, such as "soccer"
    effort: str | None = None  # how hard it was: light, mixed, or hard
    cues: tuple[str, ...] = ()  # how they feel: sleep, sore, tired
    sleep_hours: float | None = None
    period: str | None = None  # this_week, last_week, or month
    weeks: int | None = None  # a time frame they gave, such as "in a month"
    ago: int = 0  # how many days ago what they did happened: 0 today, 1 yesterday or last night


# Safety comes first and never depends on a model -------------------------------

URGENT = re.compile(r"chest (pain|tight)|pain in my chest|faint|passed out|black(ed)? out|short(ness)? of breath|"
                    r"can'?t breathe|trouble breathing|heart (is )?racing|palpitation|numb|slurred|hit my head|concussion")
UNWELL = re.compile(r"\b(pain|painful|hurts?|hurting|injur\w*|sprain\w*|swollen|swelling|fractur\w*|broke|broken|torn|"
                    r"tendon\w*|shin splints?|sick|ill|fever|flu|covid|dizzy|nausea|nauseous|vomit\w*)\b")


def safety_reply(text: str) -> tuple[str, tuple[str, ...]] | None:
    lowered = _clean(text)
    if URGENT.search(lowered):
        return ("Please stop training and get medical help now. If it's severe or sudden, call your local emergency number. "
                "Your plan can wait.", ("I can't train this week",))
    if UNWELL.search(lowered):
        return ("I can't assess that, but a doctor or physio can. Please don't train through it. "
                "I can clear a day or make your next session easier.", ("Make my next session easier", "I can't train tomorrow"))
    return None


# Reading dates and durations ----------------------------------------------------

FULL_DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
SHORT_DAYS = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}
DAY_WORD = re.compile(r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tues|thurs|thur|mon|tue|wed|thu|fri|sat|sun)s?\b|"
                      r"\b(today|tonight|tomorrow|tmrw|tmr)\b")


@dataclass(frozen=True)
class DayMention:
    day: date
    start: int
    end: int


def _clean(text: str) -> str:
    return text.lower().replace("’", "'").strip()


def mentioned_days(text: str, today: date) -> list[DayMention]:
    out = []
    for match in DAY_WORD.finditer(text):
        word = match.group(2) or match.group(3)
        if word in ("today", "tonight"):
            day = today
        elif word in ("tomorrow", "tmrw", "tmr"):
            day = today + timedelta(days=1)
        else:
            if word in ("sun", "sat", "wed", "mon") and not re.search(r"\b(on|to|this|next|till|until|for|by)\s+$", text[:match.start()]) and match.start() > 0:
                continue  # "in the sun" isn't Sunday
            weekday = FULL_DAYS.get(word, SHORT_DAYS.get(word))
            day = today + timedelta(days=(weekday - today.weekday()) % 7)
            if match.group(1):  # "next Friday" means the one in the following week
                monday = today - timedelta(days=today.weekday())
                if day < monday + timedelta(days=7):
                    day += timedelta(days=7)
        out.append(DayMention(day, match.start(), match.end()))
    return out


NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12}


def mentioned_minutes(text: str) -> int | None:
    if re.search(r"\b(an )?hour and a half\b|\bhour and half\b", text):
        return 90
    if re.search(r"\bhalf (an )?hour\b", text):
        return 30
    if re.search(r"\b(a )?quarter (of an )?hour\b", text):
        return 15
    both = re.search(r"\b(\d+)\s*(?:h|hr|hrs|hours?)\s*(?:and\s*)?(\d+)\s*(?:m|min|mins|minutes?)\b", text)
    if both:
        return int(both.group(1)) * 60 + int(both.group(2))
    hours = re.search(r"\b(\d+(?:\.\d+)?)[\s-]*(?:h|hr|hrs|hours?)\b", text)
    if hours:
        return round(float(hours.group(1)) * 60)
    minutes = re.search(r"\b(\d+)[\s-]*(?:m|min|mins|minutes?)\b", text)
    if minutes:
        return int(minutes.group(1))
    if re.search(r"\b(an|one) hour\b", text):
        return 60
    worded = re.search(r"\b(" + "|".join(NUMBER_WORDS) + r")\s+hours?\b", text)
    if worded:
        return NUMBER_WORDS[worded.group(1)] * 60
    return None


# Which session ------------------------------------------------------------------

def session_hint(text: str) -> str | None:
    for hint, pattern in (
        ("long_run", r"\blong run\b"), ("long_ride", r"\blong ride\b"), ("long", r"\blong (one|session|workout)\b"),
        ("hard", r"\b(intervals?|vo2\s*(max)?|repeats?|speed\s*work|hard (one|session|workout)|threshold|tempo)\b"),
        ("easy", r"\beasy (run|ride|one|session|spin)\b"),
        ("running", r"\b(run|runs|running|jog)\b"), ("cycling", r"\b(ride|rides|riding|bike|biking|cycling|spin)\b"),
        ("strength", r"\b(lift|lifts|lifting|gym|weights|strength|squats?|full body)\b"),
    ):
        if re.search(pattern, text):
            return hint
    return None


KEEP = re.compile(r"(without (affecting|touching|changing|moving)|keep|don't (touch|change|move)|leave)\s+(my\s+|the\s+)?"
                  r"(lifting|lifts?|gym|weights|strength|running|runs?|riding|rides?|cycling)")


def kept_sports(text: str) -> tuple[str, ...]:
    match = KEEP.search(text)
    if not match:
        return ()
    word = match.group(5)
    if word in ("lifting", "lift", "lifts", "gym", "weights", "strength"):
        return ("strength",)
    return ("running",) if word.startswith("run") else ("cycling",)


# The rules ----------------------------------------------------------------------

BLOCK = re.compile(r"\b(can'?t|cannot|can not|won'?t|unable|not able|couldn'?t|no way|busy|slammed|away|travell?ing|out of town|on a trip|"
                   r"no time|skip|miss|unavailable|not free|day off|no training|have to work|working late|work late|on call)\b")
LIMIT = re.compile(r"\b(only|just|at most|max|maximum|no more than|less than|under|got|have|short on time|squeeze|fit in)\b")
MOVE = re.compile(r"\b(move|moving|push|shift|swap|switch|reschedule|bump|put|do)\b")
EASE = re.compile(r"\b(easier|lighter|go easy|take it easy|tired|exhausted|wiped|drained|fatigued|sore|knackered|beat|gentler|less hard|back off|dial)\b")
NEVER_MIND = re.compile(r"\b(never ?mind|forget it|no change|actually (it'?s |that'?s )?fine|cancel that|all good)\b")
TIME_OF_DAY = re.compile(r"\b(mornings?|afternoons?|evenings?|nights?|midday|lunch(time)?|am|pm)\b")
GOAL = re.compile(r"\b(goal|goals|improve my|get faster|get stronger|train for|signed up|build my ftp|raise my ftp|new plan|rebuild)\b")
GREETING = re.compile(r"^(hi|hey|hello|yo|thanks|thank you|cheers|ok|okay|cool|great)\b[\s!.]*$")
TODAY_Q = re.compile(r"\b(today'?s?|tonight)\b.*\b(workout|session|training|plan|doing|do)\b|\b(what|what'?s).*\b(today|tonight)\b")
NEXT_Q = re.compile(r"\b(what'?s|what is|when'?s|when is)\b.*\bnext\b|\bnext (workout|session)\b|\bwhat'?s up next\b|\btomorrow'?s (workout|session)\b|\bwhat.*\btomorrow\b")
WHY_Q = re.compile(r"\bwhy\b|\bwhat('?s| is) the (point|purpose)\b|\bexplain\b")


# A question about training in general, rather than about this athlete's own plan or data.
GENERAL_START = re.compile(r"^(what|what'?s|whats|how|why|is|isn'?t|are|do|does|did|should|which|when|will|would|can i)\b")
GENERAL_ANYWHERE = re.compile(r"\b(how do i|how can i|how much|how many|should i|can i|what'?s the|what happens|is it|does it)\b|\?$")
OWN_DATA = re.compile(r"\b(what|what'?s|whats|when|when'?s|how (long|far|hard|big|much))( is| are| was)? my (ftp|threshold|plan|schedule|next|session|"
                      r"workout|goals?|week|hours|progress|long|easy|hard|run|ride|lift)\b|\bhave i\b|\bhow am i\b|\bdid i\b|\bam i (improving|getting|on track)\b")
NAMES_A_SESSION = re.compile(r"\b(this|that|today'?s?|tonight|tomorrow'?s?|next|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
                             r"\bmy (next |long |easy |hard |tempo |threshold |interval )*(session|workout|run|ride|lift|intervals?|tempo|threshold)\b")
STATES_A_GOAL = re.compile(r"\b(i want|i'?d like|i would like|i wanna|i'?m trying|i am trying|help me|my goal|new goal|change my goal|different goal|"
                           r"new plan|different plan|signed up|sign up|rebuild|build me|train for|training for)\b")


def is_general_question(text: str) -> bool:
    lowered = _clean(text)
    return not OWN_DATA.search(lowered) and bool(GENERAL_START.search(lowered) or GENERAL_ANYWHERE.search(lowered))


def asks_own_data(text: str) -> bool:
    return bool(OWN_DATA.search(_clean(text)))


def names_a_session(text: str) -> bool:
    """"Why is my long run so long?" is about their plan. "Why do I need easy days?" isn't."""
    return bool(NAMES_A_SESSION.search(_clean(text)))


def mentions_schedule(text: str) -> bool:
    """A day, this week, or time they have: about their plan, not about training in general."""
    lowered = _clean(text)
    return bool(DAY_WORD.search(lowered) or re.search(r"\b(this|next) week\b|\bweekend\b", lowered)
                or (mentioned_minutes(lowered) and LIMIT.search(lowered)))


def states_a_goal(text: str) -> bool:
    return bool(STATES_A_GOAL.search(_clean(text)))


def _first_open_day(items, today: date) -> date | None:
    return min((i.date for i in items if i.open and i.date >= today), default=None)


# A new plan in one sentence ---------------------------------------------------------

DESIGN_TRIGGER = re.compile(r"\b(improve|raise|build|increase|boost|faster|stronger|further|farther|longer|focus on|train(ing)? for|"
                            r"signed up|sign up|goal|new plan|personal best|pr|pb|century|marathon|half marathon|5k|10k)\b")
INTENT = re.compile(r"\b(i want|i'?d like|i would like|i wanna|i'?m trying|i am trying|help me|my goal|new goal|change my goal|"
                    r"new plan|signed up|training for|train for)\b")
SPORT_WORDS = (
    ("cycling", r"\b(cycl\w*|bike|biking|rid(?:e|es|ing|er)|ftp|watts|century|gran fondo)\b"),
    ("running", r"\b(run|runs|running|runner|jog\w*|marathon|5k|10k|ultra)\b"),
    ("strength", r"\b(lift\w*|strength|stronger|gym|weights|squat\w*|deadlift\w*)\b"),
)
STRONGER_ON_BIKE = re.compile(r"\b(ride|riding) stronger\b|\bstronger (on the bike|rider|cyclist)\b")
FASTER = re.compile(r"\b(ftp|power|watts|faster|quicker|speed|pace|pr|pb|personal best|5k|10k)\b")
FURTHER = re.compile(r"\b(further|farther|longer|distance|marathon|half marathon|century|ultra|endurance|gran fondo)\b")
MAINTAIN = re.compile(r"\b(keep|still|maintain\w*|hold on to)\s+(?:\w+\s+){0,2}?$")
ONCE = re.compile(r"\b(once|one (session|time|day))\b")
WEEKLY = re.compile(r"\b(a|per|each|every) week\b|\bweekly\b")


def plan_request(lowered: str, days) -> Ask | None:
    """"I want to improve my FTP with four hours a week and I lift twice" as goals and a
    weekly time. None unless it's clearly a new goal: about a sport, not a question, and
    not about one day."""
    wanted = INTENT.search(lowered) or PLAN_REQUEST.search(lowered)
    if days or GENERAL_START.search(lowered) or not (wanted and DESIGN_TRIGGER.search(lowered)):
        return None
    text = STRONGER_ON_BIKE.sub("riding faster", lowered)
    mentions = []
    for sport, pattern in SPORT_WORDS:
        found = re.search(pattern, text)
        if found:
            mentions.append((found.start(), sport, found))
    if not mentions:
        return None
    goals, primary_kind = [], None
    for _, sport, found in sorted(mentions):
        before, after = text[:found.start()], text[found.end():found.end() + 30]
        if MAINTAIN.search(before) or (sport == "strength" and ONCE.search(after)):
            goals.append((sport, "maintain", ""))
            continue
        if sport == "strength":
            kind = "stronger"
        else:
            nearby = text[max(0, found.start() - 40):found.end() + 40]
            fast, far = FASTER.search(nearby), FURTHER.search(nearby)
            kind = "faster" if fast and (not far or fast.start() < far.start()) else "further"
        role = "primary" if not any(g[1] == "primary" for g in goals) else "secondary" if not any(g[1] == "secondary" for g in goals) else "maintain"
        goals.append((sport, role, "" if role == "maintain" else kind))
        primary_kind = primary_kind or kind
    if not any(g[1] == "primary" for g in goals):
        return None
    goals.sort(key=lambda g: ("primary", "secondary", "maintain").index(g[1]))
    weekly = mentioned_minutes(lowered) if WEEKLY.search(lowered) else None
    return Ask("design", goals=tuple(goals), minutes=weekly if weekly and weekly >= 30 else None)


# Conversation: how they are, what they did, and what to do about it ------------------
# These come before the scheduling rules, because "I just played soccer for 2 hours" is
# about their legs, not about having only 2 hours.

ACTIVITY = re.compile(r"\b(soccer|football|futsal|basketball|tennis|squash|padel|pickleball|badminton|volleyball|rugby|hockey|"
                      r"lacrosse|ultimate|frisbee|hik(?:e|ed|ing)|climb(?:ed|ing)|boulder(?:ed|ing)|surf(?:ed|ing)|ski(?:ed|ing)|"
                      r"danc(?:ed|ing)|yoga|swam|swim(?:ming)?|group ride|race|raced|crossfit|spin class|played)\b")
ACTIVITY_NAMES = {"hike": "hiking", "hiked": "hiking", "hiking": "hiking", "climbed": "climbing", "climbing": "climbing",
                  "bouldered": "bouldering", "bouldering": "bouldering", "surfed": "surfing", "surfing": "surfing",
                  "skied": "skiing", "skiing": "skiing", "danced": "dancing", "dancing": "dancing", "swam": "swimming",
                  "swim": "swimming", "swimming": "swimming", "raced": "race", "race": "race", "group ride": "group ride",
                  "played": "sport", "frisbee": "ultimate", "futsal": "futsal"}
FATIGUE = re.compile(r"\b(slept|sleep|didn'?t sleep|no sleep|rough night|tired|exhausted|wiped|drained|fatigued|sore|stiff|"
                     r"knackered|feel(?:ing)? flat|sluggish|stressed|hungover|run down|burnt out|burned out|no energy|low energy|"
                     r"heavy legs|dead legs|legs (?:are|feel|felt|were) (?:\w+ )?(?:heavy|dead|toast|cooked|fried|shot|gone))\b")
READY_Q = re.compile(r"\b(should i|shall i|do i still|can i still|is it (?:ok|okay|fine|smart|wise|safe) to|still a go|"
                     r"what now|what should i do|mess (?:up|with)|ruin|throw off|affect my|is (?:\w+'?s? ){1,3}still (?:a go|on|ok|okay|happening))\b")
REST_Q = re.compile(r"\bshould i (rest|skip|train|take (?:a|the) day off|still|ride|run|lift|go (?:ahead|easy))\b")
HARD_EFFORT = re.compile(r"\b(hard|intense|tough|brutal|all[- ]out|full gas|max effort|flat out|race pace)\b")
NOT_HARD = re.compile(r"\bnot (?:\w+ ){0,5}?(?:super |very |that |too |really |all that )?(intense|hard|tough)\b")
LIGHT_EFFORT = re.compile(r"\b(easy|light|chill|casual|gentle|relaxed|leisurely|kickabout|kick about|slow)\b")
SLEEP_HOURS = re.compile(r"\b(?:slept|sleep\w*|got)\b[^.?!\d]{0,25}?(\d+(?:\.\d+)?)\s*(?:h|hrs?|hours?)\b|"
                         r"\b(\d+(?:\.\d+)?)\s*(?:h|hrs?|hours?) (?:of )?sleep\b")

RECOVERY_Q = re.compile(r"\brecovery (routine|session|exercises?|workout|stretch\w*|tips?)\b|\brecover (faster|quicker|better|quickly)\b|"
                        r"\bspeed up (?:my )?recovery\b|\bhelp (?:me )?recover\b|\bany stretch(?:es|ing)?\b|\bstretch(?:es|ing)? (?:for|after)\b|"
                        r"\bfoam roll\w*\b|\bmobility (routine|session|work)\b|\bwhat (?:can|should) i do (?:to|for) recover\w*\b")

WORKOUT_Q = re.compile(r"\b(design|build|make|create|write|suggest|recommend|give)\b(?: me| us)?(?: an?| another| one| some)?"
                       r"(?: [\w/'-]+){0,6}? (workout|session|intervals|interval session)s?\b|"
                       r"\bput an? (?:[\w/'-]+ ){0,5}?(ride|run|workout|session)\b|"
                       r"\bwhat'?s an? (?:good|great|solid|decent|quick|effective|hard)(?: [\w/'-]+){0,4} (workout|session)\b|"
                       r"\b(?:i want|i'?d like|i need|can i (?:get|have)) (?:an?|another|one) (?:[\w/'-]+ ){0,5}?(workout|session)\b")
PLAN_WORDS = re.compile(r"\b(my|our|this|that|the|next|today'?s|tomorrow'?s)\b")
WORKOUT_KINDS = (
    ("recovery", r"\brecovery\b"), ("vo2", r"\b(vo2\s?max|vo2|4\s?x\s?4|30/15|30-15|short intervals|hiit)\b"),
    ("threshold", r"\bthreshold\b|\b2\s?x\s?20\b|\bover[- ]?unders?\b"), ("sweet_spot", r"\bsweet ?spot\b"),
    ("tempo", r"\btempo\b"), ("long", r"\blong\b"), ("strides", r"\bstrides\b"),
    ("heavy", r"\bheavy\b"), ("easy", r"\b(easy|endurance|zone 2|z2|aerobic|base|steady|chill)\b"),
    ("hard", r"\b(hard|intervals?|tough|quality|intense|speed|fast|ftp)\b"),
)

RECENT_Q = re.compile(r"\bwhat (?:did|have) i (?:do|done|train\w*|ridden|run)\b|"
                      r"\bhow (?:much|many hours|many sessions|long|far|many km|many kilometres|many miles)\b[^?]{0,30}?\b(?:have i|did i|i'?ve)\b|"
                      r"\bhow much (?:training|riding|running|lifting|swimming)\b|\b(?:is|was) my training balanced\b|"
                      r"\bbalance[ds]? between\b|\bsplit between\b|\bhow (?:is|was) my (?:week|training week)\b")
PROGRESS_Q = re.compile(r"\bhow am i (doing|going|progressing|tracking|getting on)\b|"
                        r"\bam i (improving|getting (fitter|faster|stronger|better)|on track|making progress|progressing)\b|"
                        r"\bmy progress\b|\bhow'?s my (training|running|cycling|riding|lifting|swimming|progress|fitness|ftp|bike|run)\b|"
                        r"\bhow (is|are) my (training|goals?|running|cycling|riding|lifting|fitness)\b|"
                        r"\b(overview|summary|report|recap|rundown) of (my|how)\b|\bhow (has|have) my (training|week|month)\b")
IMPROVE_Q = re.compile(r"\b(how|what)\b[^?]{0,30}?\b(improve|raise|increase|boost|build|bump up|lift)\b[^?]{0,30}?"
                       r"\b(ftp|power|watts|pace|speed|endurance|vo2\s?max|running|riding|cycling|squat|bench|deadlift|strength)\b|"
                       r"\b(how|what)\b[^?]{0,30}?\b(?:get|become) (faster|stronger|fitter|quicker)\b|"
                       r"\bbest way to (improve|raise|get faster|get stronger|build|increase)\b")
TRIATHLON_Q = re.compile(r"\b(triathlon|triathlete|ironman|70\.3|half iron\w*|olympic distance|sprint distance|brick\w*|off the bike)\b|"
                         r"\b(add|put|include|schedule|plan|fit)\b[^?]{0,25}?\bswim\w*\b|\b(swim\w*|swam)\b[^?]{0,40}?\b(count|counts|counted)\b")
SPORT_OF = (("cycling", r"\b(cycl\w*|bike|biking|rid(?:e|es|ing|er)|ftp|watts|power|sweet ?spot)\b"),
            ("running", r"\b(run|runs|running|runner|jog\w*|pace|marathon|5k|10k|strides)\b"),
            ("strength", r"\b(lift\w*|strength|gym|weights|squat\w*|deadlift\w*|bench)\b"))
MORE_Q = re.compile(r"\b(can|could|should) i (do|add|train|ride|run) (a bit |a little |some )?(more|extra|longer)\b|"
                    r"\b(add|give me) (more|extra) (training|sessions?|work|volume)\b")
DAY_RANGE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b\s*"
                       r"(?:to|through|thru|until|till|-|–)\s*(?:next\s+)?\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b")
WEEKS = re.compile(r"\b(?:in|within|over|for|next)\s+(?:the next\s+)?(\d+|a|one|two|three|four|five|six|eight|ten|twelve)\s+(weeks?|months?)\b")


def sport_in(text: str) -> str | None:
    found = [(m.start(), sport) for sport, pattern in SPORT_OF for m in [re.search(pattern, text)] if m]
    return min(found)[1] if found else None


def workout_kind(text: str) -> str | None:
    return next((kind for kind, pattern in WORKOUT_KINDS if re.search(pattern, text)), None)


def _weeks(text: str) -> int | None:
    match = WEEKS.search(text)
    if not match:
        return None
    count = match.group(1)
    number = int(count) if count.isdigit() else 1 if count in ("a", "one") else NUMBER_WORDS.get(count, 1)
    return number * 4 if match.group(2).startswith("month") else number


def _asked_day(days: list[DayMention], today: date, question_at: int, has_activity: bool) -> date | None:
    """The day a readiness question is about: one named after the question, any later day,
    or today when they only said how they feel today. None means their next session."""
    after = [d.day for d in days if d.start >= question_at and d.day >= today]
    if after:
        return after[0]
    later = [d.day for d in days if d.day > today]
    if later:
        return later[0]
    if not has_activity and any(d.day == today for d in days):
        return today
    return None


def readiness(lowered: str, days: list[DayMention], today: date) -> Ask | None:
    """"I played soccer for 2 hours, should I skip tomorrow?" or "slept 4 hours, should I train?"."""
    activity, fatigue = ACTIVITY.search(lowered), FATIGUE.search(lowered)
    question = READY_Q.search(lowered) or REST_Q.search(lowered)
    if question is None:
        return None
    if not (activity or fatigue or (REST_Q.search(lowered) and days and re.search(r"\b(rest|skip|day off)\b", lowered))):
        return None
    sleep = SLEEP_HOURS.search(lowered)
    sleep_hours = float(sleep.group(1) or sleep.group(2)) if sleep else None
    rest_of_text = lowered[:sleep.start()] + lowered[sleep.end():] if sleep else lowered
    minutes = mentioned_minutes(rest_of_text) if activity else None
    effort = None
    if activity:
        effort = "mixed" if NOT_HARD.search(lowered) else "hard" if HARD_EFFORT.search(lowered) else "light" if LIGHT_EFFORT.search(lowered) else None
    cues = tuple(dict.fromkeys(
        "sleep" if re.search(r"sleep|slept|rough night", c) else "sore" if re.search(r"sore|stiff", c)
        else "heavy" if re.search(r"heavy|dead|toast|cooked|fried|shot|gone", c) else "flat" if "flat" in c else "tired"
        for c in (m.group(0) for m in FATIGUE.finditer(lowered))))
    named = [m.group(1) for m in ACTIVITY.finditer(lowered) if m.group(1) != "played"]
    word = (named or [activity.group(1)])[0] if activity else None
    return Ask("readiness", day=_asked_day(days, today, question.start(), bool(activity)), minutes=minutes,
               session_hint=session_hint(lowered[question.start():]), kind=workout_kind(lowered[question.start():]), activity=ACTIVITY_NAMES.get(word, word) if word else None,
               effort=effort, cues=cues, sleep_hours=sleep_hours,
               ago=1 if re.search(r"\b(yesterday|last night)\b", lowered[:question.start()]) else 0)


def conversation(lowered: str, days: list[DayMention], today: date) -> Ask | None:
    """Questions a coach answers in words and cards rather than by changing the week."""
    if TRIATHLON_Q.search(lowered):
        return Ask("triathlon", sport=sport_in(lowered))
    if RECOVERY_Q.search(lowered):
        return Ask("recovery")
    ready = readiness(lowered, days, today)
    if ready:
        return ready
    workout = WORKOUT_Q.search(lowered)
    if workout and not PLAN_WORDS.search(workout.group(0)) and not EASE.search(lowered):
        return Ask("workout", sport=sport_in(lowered), kind=workout_kind(lowered), minutes=mentioned_minutes(lowered),
                   day=days[0].day if days else None)
    if RECENT_Q.search(lowered):
        period = ("last_week" if re.search(r"\blast week\b", lowered) else "month" if re.search(
            r"\b(month|4 weeks|four weeks|lately|recently|balanced?|split)\b", lowered) else "this_week")
        balance = re.search(r"\b(balanced?|split)\b", lowered)
        return Ask("recent", period=period, sport=None if balance else sport_in(lowered))
    if PROGRESS_Q.search(lowered):
        return Ask("progress", sport=sport_in(lowered))
    if MORE_Q.search(lowered):
        return Ask("more")
    if re.search(r"\b(what'?s|what is|whats) my (current )?ftp\b", lowered):
        return Ask("metric_ftp")
    if IMPROVE_Q.search(lowered):
        sport = sport_in(lowered)
        kind = ("stronger" if sport == "strength" or re.search(r"\bstronger\b", lowered) else
                "further" if re.search(r"\b(endurance|further|farther|longer|distance)\b", lowered) else "faster")
        return Ask("improve", sport=sport, kind=kind, weeks=_weeks(lowered))
    return None


def interpret(text: str, today: date, items=()) -> Ask:
    """`items` is the current week's sessions (plan_changes.Item), used to resolve
    "my intervals" to a real session. Without a match, it asks."""
    lowered = _clean(text)
    if not lowered:
        return Ask("clarify", reply="What's changed this week?")
    if GREETING.match(lowered):
        return Ask("chat", reply="I'm here. Tell me what's different this week.")
    if NEVER_MIND.search(lowered):
        return Ask("none", reply="OK, nothing changes.")

    days = mentioned_days(lowered, today)
    talked = conversation(lowered, days, today)
    if talked:
        return talked

    if re.search(r"\blast (monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|night)\b(?!'s)|\byesterday\b(?!'s)", lowered):
        return Ask("none", reply="That's already behind you, so nothing needs to change.")

    design = plan_request(lowered, days)
    if design:
        return design
    minutes = mentioned_minutes(lowered)
    hint = session_hint(lowered)
    keep = kept_sports(lowered)

    # Several days away: plans clear one day at a time, so say so and offer each day.
    span = DAY_RANGE.search(lowered)
    if span and BLOCK.search(lowered) or span and re.search(r"\b(travel\w*|away|trip|vacation|holiday|out of town)\b", lowered):
        first, last = (d.day for d in mentioned_days(span.group(0), today)[:2]) if len(mentioned_days(span.group(0), today)) >= 2 else (None, None)
        if first and last and first <= last:
            covered = [first + timedelta(days=n) for n in range((last - first).days + 1)]
            names = [d.strftime("%A") for d in covered]
            return Ask("none", reply=f"I can clear one day at a time for now. Start with {names[0]}, then ask again for "
                                        f"{' and '.join(names[1:]) if len(names) > 1 else 'the next day'}.",
                       suggestions=tuple(f"I can't train {n}" for n in names[:4]))

    # Move: "move my intervals to Saturday", "push Thursday's run to Friday", "swap Saturday and Sunday".
    to_match = re.search(r"\b(?:to|on|until|till|for)\s+(?:next\s+|this\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tues|thurs|thur|mon|tue|wed|thu|fri|sat|sun|today|tomorrow)", lowered)
    swap = re.search(r"\b(swap|switch)\b", lowered) and len(days) >= 2
    short_day = minutes and LIMIT.search(lowered)
    if MOVE.search(lowered) and (swap or to_match) and days and not short_day:
        if swap:
            source, target = days[0].day, days[1].day
        else:
            target_mention = next((d for d in days if d.start >= to_match.start()), days[-1])
            target = target_mention.day
            others = [d.day for d in days if d is not target_mention]
            source = others[0] if others else None
        resolved = resolve_session(items, hint, source, today)
        if resolved is None:
            return Ask("clarify", reply="Which session should I move?", suggestions=_session_suggestions(items, target, today))
        return Ask("move", session_id=resolved.id, to_day=target, keep_sports=keep)

    # This week as a whole: "I only have 3 hours this week".
    if minutes and re.search(r"\b(this|the) week\b", lowered) and minutes >= 30:
        return Ask("limit_week", minutes=minutes)

    # Part of a day: only a time of day is out, which isn't something plans hold yet.
    if days and TIME_OF_DAY.search(lowered) and BLOCK.search(lowered) and not minutes:
        day = days[0].day
        name = day.strftime("%A")
        if re.search(r"\b(but|instead)\b", lowered):
            return Ask("unsupported", reply="Plans don't hold times of day per session yet, so nothing needs to change. "
                                            f"Your session stays on {name}.")
        return Ask("clarify", reply=f"Is all of {name} out, or just that part of the day?",
                   suggestions=(f"I can't train {name}", f"Only 30 minutes on {name}"))

    # A short day: "only 30 minutes on Friday". The work-late sentence lands here too.
    if minutes and LIMIT.search(lowered):
        if days:
            return Ask("limit_day", day=days[0].day, minutes=minutes, keep_sports=keep)
        return Ask("clarify", reply=f"Which day do you only have {minutes} minutes?", suggestions=_day_suggestions(minutes, today))

    # A lost day.
    if BLOCK.search(lowered):
        if days:
            return Ask("block_day", day=days[0].day, keep_sports=keep)
        return Ask("clarify", reply="Which day can't you train?", suggestions=_day_suggestions(None, today))

    # Easier: "make tomorrow easier", "I'm wiped".
    if EASE.search(lowered) and (days or not GENERAL_START.search(lowered)):
        day = days[0].day if days and "next session" not in lowered else _first_open_day(items, today)
        if day:
            return Ask("ease", day=day)
        return Ask("none", reply="Nothing is planned this week to ease.")

    if GOAL.search(lowered):
        return Ask("change_goals", reply="A new goal means a new plan. You can change it and see the week before anything changes.")
    if TODAY_Q.search(lowered):
        return Ask("today")
    if NEXT_Q.search(lowered):
        return Ask("next")
    if PROGRESS_Q.search(lowered):
        return Ask("progress")
    if WHY_Q.search(lowered):
        return Ask("explain", session_hint=hint, day=days[0].day if days else None)
    return Ask("unsupported", reply="I didn't quite follow that one. I can help with your week, how you're doing, a workout, "
                                    "or a training question.")


def resolve_session(items, hint: str | None, day: date | None, today: date):
    """The session someone means. Their day wins; otherwise the next one that matches."""
    open_items = sorted((i for i in items if i.open and i.date >= today), key=lambda i: i.date)
    if day is not None:
        on_day = [i for i in open_items if i.date == day]
        matching = [i for i in on_day if _matches(i, hint)]
        return (matching or on_day or [None])[0]
    if hint is None:
        return None
    return next((i for i in open_items if _matches(i, hint)), None)


def _matches(item, hint: str | None) -> bool:
    template = item.template
    return {
        None: True,
        "long_run": template.is_long and item.sport == "running",
        "long_ride": template.is_long and item.sport == "cycling",
        "long": template.is_long,
        "hard": template.intensity == "hard",
        "easy": template.intensity == "easy" and not template.is_long,
        "running": item.sport == "running",
        "cycling": item.sport == "cycling",
        "strength": item.sport == "strength",
    }.get(hint, False)


def _day_suggestions(minutes: int | None, today: date) -> tuple[str, ...]:
    names = ["tomorrow"] + [(today + timedelta(days=n)).strftime("%A") for n in (2, 3)]
    if minutes:
        return tuple(f"Only {minutes} minutes {'on ' if n != 'tomorrow' else ''}{n}" for n in names)
    return tuple(f"I can't train {n}" for n in names)


def _session_suggestions(items, target: date, today: date) -> tuple[str, ...]:
    name = target.strftime("%A")
    return tuple(f"Move {i.template.title.lower()} to {name}" for i in items if i.open and i.date >= today and i.date != target)[:3]


# Conversation, not a command -------------------------------------------------------------
# A message that asks for judgment, weighs goals against each other, pushes back on a
# change, or refers to something said earlier is talked through (coach/dialogue.py), never
# turned into a change or a plan by these rules. Each pattern names what makes it a
# conversation, so a plain "I can't train Tuesday" still goes straight to a proposal.

CONVERSATIONAL = [
    re.compile(r"\b(can i|could i|should i|would it be|is it (ok|okay|fine|bad|wise|smart|too)|is that (ok|okay|fine|too|bad)|"
               r"too much|too hard|too soon|too many|realistic|achievable|doable|possible|feasible|reach my|hit my|make my target|"
               r"on track for|worth it|what do you think|talk (it |this |that )?(through|about)|before making|instead of|or should)\b"),
    re.compile(r"\b(don'?t|do not|didn'?t) (really )?(want|wanna|plan|intend) to (miss|skip|drop|lose|cut|give up)\b|"
               r"\bbut i (still |really )?(want|don'?t want|need)\b"),
    re.compile(r"\b(matters? (more|most)|more important|priority|prioriti[sz]e|protect(ing)? my)\b"),
    re.compile(r"\b(i (already |just )?told you|as i said|like i said|i (already )?mentioned|remember (that|when) i)\b"),
    re.compile(r"\bsub[- ]?\d|\b\d{1,2}:\d{2}\b.*\b(split|marathon|ironman|70\.3|triathlon|target|goal|pace|pb|pr)\b|"
               r"\b(split|target|goal|pace|pb|pr)\b.*\b\d{1,2}:\d{2}\b"),
    re.compile(r"\b(exhausted|wrecked|knackered|drained|burnt out|burned out|so tired|really tired)\b.*\b(but|still|anyway)\b"),
]
PLAN_REQUEST = re.compile(r"\b(make|build|create|give|write|design|put together|draw up|set up|start)\b[^.?!]{0,30}\b(plan|program|programme|schedule)\b|"
                          r"\b(new|different) (plan|program|programme)\b")


def is_conversational(text: str) -> bool:
    lowered = _clean(text)
    return any(pattern.search(lowered) for pattern in CONVERSATIONAL)


def asks_for_plan(text: str) -> bool:
    """An explicit request for a plan. Naming a goal isn't one."""
    return bool(PLAN_REQUEST.search(_clean(text)))
