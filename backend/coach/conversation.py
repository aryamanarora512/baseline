"""The coach's replies to the questions a training partner gets: should I still train,
how am I doing, give me a workout, help me recover, what did I do, and how do I improve.

Each reply is written here, by code, from the athlete's own plan and recordings and from
the knowledge library. The model only says which question was asked (decision 058), so a
number in a reply is always one Baseline worked out, and a fact is always one a person
can check. Replies lead with the answer, say what the plan already does, and offer one
next step. Any change to the week is a proposal like every other: nothing changes until
the athlete approves it.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from accounts.models import Profile
from training import plan_changes, plan_service, plan_templates, planner
from training.models import Activity
from training.progress import local_date, week_of

from .understanding import Ask

SPORT_ORDER = ("cycling", "running", "swimming", "strength")
SPORT_NOUNS = {"cycling": ("ride", "rides"), "running": ("run", "runs"), "swimming": ("swim", "swims"),
               "strength": ("lift", "lifts")}
SPORT_LABELS = {"cycling": "Riding", "running": "Running", "swimming": "Swimming", "strength": "Lifting"}
VERBS = {"cycling": "ride", "running": "run", "strength": "lift"}
RECOVERY_OFFER = "If you're free for a bit, I can give you a quick 15-minute routine to take the edge off any soreness."
RECOVERY_CHIP = "Show me the recovery routine"
REPORT_WEEKS = 6

# What each kind of workout means in the session library, by sport. "hard" and no kind at
# all mean the quality session that suits this athlete's experience, as a plan would pick.
WORKOUT_TEMPLATES = {
    "cycling": {"recovery": "ride_recovery", "vo2": "ride_vo2_4x4", "threshold": "ride_threshold", "sweet_spot": "ride_sweet_spot",
                "tempo": "ride_tempo", "long": "ride_long", "easy": "ride_endurance", "strides": "ride_endurance"},
    "running": {"recovery": "run_recovery", "vo2": "run_vo2_4x4", "threshold": "run_threshold", "sweet_spot": "run_tempo",
                "tempo": "run_tempo", "long": "run_long", "easy": "run_easy", "strides": "run_easy_strides"},
    "strength": {"heavy": "lift_heavy", "easy": "lift_maintain", "recovery": "lift_maintain"},
}
QUALITY_FOR = {("cycling", "new"): "ride_tempo", ("cycling", "some"): "ride_sweet_spot", ("cycling", "experienced"): "ride_threshold",
               ("running", "new"): "run_easy_strides", ("running", "some"): "run_tempo", ("running", "experienced"): "run_threshold",
               ("strength", "new"): "lift_a", ("strength", "some"): "lift_a", ("strength", "experienced"): "lift_heavy"}

# A recovery routine from what the evidence supports (shared.active_recovery): light
# movement and rolling eased soreness a little; stretching didn't, so it isn't in here.
RECOVERY_ROUTINE = {
    "title": "15-minute recovery",
    "minutes": 15,
    "steps": [
        {"label": "Easy movement", "minutes": 10,
         "detail": "Walk, or spin with almost no resistance. Easy enough to breathe through your nose the whole time."},
        {"label": "Foam rolling", "minutes": 5,
         "detail": "Calves, quads, hamstrings and glutes, about a minute each. Slow passes, firm but never sharp. "
                   "No roller? Five more minutes of easy movement."},
    ],
    "note": "Stretching didn't reduce soreness in the studies, so it isn't in here. Do it anyway if you enjoy it.",
}


@dataclass
class Reply:
    text: str
    suggestions: list[str] = field(default_factory=list)
    change: plan_changes.Change | None = None  # proposed, never applied: the athlete approves it
    change_day: date | None = None
    used: tuple[str, ...] = ()
    report: dict | None = None
    workout: dict | None = None
    routine: dict | None = None
    action: str | None = None


# Small pieces ------------------------------------------------------------------------

def first_name(user) -> str | None:
    name = Profile.for_user(user).display_name.strip()
    return name.split()[0] if name else None


def when(day: date, today: date) -> str:
    offset = (day - today).days
    return "today" if offset == 0 else "tomorrow" if offset == 1 else planner.WEEKDAYS[day.weekday()]


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _named(text: str, name: str | None) -> str:
    """"Tomorrow's a rest day anyway" with their name worked in after the first clause."""
    if not name:
        return text
    head, comma, rest = text.partition(", ")
    return f"{head}, {name}, {rest}" if comma else f"{text.rstrip('.')}, {name}."


def _span(minutes: int) -> str:
    return {30: "half an hour", 60: "an hour", 90: "an hour and a half", 120: "two hours", 150: "two and a half hours",
            180: "three hours", 240: "four hours"}.get(minutes, planner.hours_label(minutes))


def _upcoming(context, after: date | None = None):
    start = after or context.today
    return [i for i in context.items if i.open and i.date >= start]


def _phrase(item, today: date) -> str:
    """"tomorrow's endurance ride", "Friday's tempo ride"."""
    return f"{when(item.date, today)}'s {item.template.title.lower()}"


def _is(phrase: str) -> str:
    return "It's" if phrase == "it" else f"{_cap(phrase)} is"


def _setup(user):
    return plan_service.planner_setup(user)


# Should I still train? -----------------------------------------------------------------

def _load(ask: Ask) -> str:
    """How much what they did, or how they feel, should change the next hard day."""
    minutes = ask.minutes or 0
    big = minutes >= 90 or ask.effort == "hard" or (ask.sleep_hours is not None and ask.sleep_hours < 6)
    moderate = minutes >= 45 or ask.effort == "mixed" or bool(ask.cues) or (ask.sleep_hours is not None and ask.sleep_hours < 7)
    if ask.effort == "light" and minutes < 120:
        big, moderate = False, minutes >= 60
    return "big" if big else "moderate" if moderate else "light"


def _acknowledge(ask: Ask) -> str | None:
    activity, minutes, effort = ask.activity, ask.minutes, ask.effort
    countable = activity in ("group ride", "race", "spin class")
    if activity and minutes:
        amount = f"A {minutes}-minute {activity}" if countable else f"{_cap(_span(minutes))} of {'easy ' if effort == 'light' else ''}{activity}"
        if effort == "hard":
            return f"{amount} at that effort is a hard day in its own right."
        if effort == "mixed":
            return f"{amount} is a real session, even with the easier spells."
        if effort == "light":
            return f"{amount} is light work."
        return f"{amount} is a real session." if minutes >= 75 else f"{amount} counts as training too."
    if activity:
        if effort == "hard":
            return f"A hard {activity} counts as a hard day." if countable else f"Hard {activity} counts as a hard day."
        return f"{_cap(activity)} counts as training too, even though it isn't on your plan."
    if ask.sleep_hours is not None and ask.sleep_hours < 7:
        return f"{ask.sleep_hours:g} hours of sleep is a short night."
    if "sore" in ask.cues:
        return "Sore, stiff legs are worth listening to."
    if "heavy" in ask.cues:
        return "Heavy legs are worth listening to."
    if "sleep" in ask.cues:
        return "A rough night is worth taking into account."
    if "flat" in ask.cues:
        return "Feeling flat is worth listening to."
    if "tired" in ask.cues:
        return "Feeling tired is worth listening to."
    return None


def _after_what(ask: Ask) -> str:
    if ask.activity:
        return f"after {'a ' + ask.activity if ask.activity in ('group ride', 'race', 'spin class') else ask.activity}"
    return "after a short night" if "sleep" in ask.cues else "on heavy legs" if "heavy" in ask.cues else "on tired legs"


def readiness(context, ask: Ask) -> Reply:
    name = first_name(context.user)
    load = _load(ask)
    ack = _acknowledge(ask)
    today = context.today
    target = ask.day
    if target is None:
        coming = _upcoming(context)
        target = coming[0].date if coming else today + timedelta(days=1)
    day = when(target, today)
    on_day = [i for i in context.items if i.date == target]
    open_on_day = [i for i in on_day if i.open]
    parts: list[str] = []
    chips: list[str] = []
    change = None

    if on_day and not open_on_day:
        parts.append(_named(f"You've already done {day}'s {on_day[0].template.title.lower()}, so that's covered.", name))
        if ack:
            parts.append(ack)
        if load != "light":
            parts.append(RECOVERY_OFFER)
            chips.append(RECOVERY_CHIP)
        return Reply(" ".join(parts), chips)

    if not open_on_day:
        parts.append(_named(f"{_cap(day)}'s a rest day anyway, so there's nothing to skip.", name))
        if ack:
            parts.append(ack + (" The rest comes at a good time." if load == "big" else ""))
        following = next((i for i in _upcoming(context, target + timedelta(days=1))), None)
        if following:
            t = following.template
            phrase = _phrase(following, today)
            if t.intensity == "hard" or t.is_long:
                parts.append(f"Next up is {phrase}, {planner.hours_label(following.minutes)}. It's a {'hard' if t.intensity == 'hard' else 'long'} one, "
                             "so see how your legs feel that morning. If they're still heavy, I can make it easier.")
                chips.append(f"Make {when(following.date, today)} easier")
            else:
                parts.append(f"Next up is {phrase}, {planner.hours_label(following.minutes)} at an easy effort, a good way back in {_after_what(ask)}.")
        if load != "light":
            parts.append(RECOVERY_OFFER)
            chips.insert(0, RECOVERY_CHIP)
        return Reply(" ".join(parts), chips)

    item = open_on_day[0]
    t = item.template
    phrase = f"{day}'s {t.title.lower()}"
    gap = (target - (today - timedelta(days=ask.ago))).days  # days between what they did and this session
    hard, long, lifting = t.intensity == "hard", t.is_long, item.sport == "strength"
    if ask.session_hint == "hard" and not hard:
        named = {"threshold": "threshold", "tempo": "tempo", "sweet_spot": "sweet spot", "vo2": "interval"}.get(ask.kind, "hard")
        article = "an" if t.title[0].lower() in "aeiou" else "a"
        parts.append(_named(f"{_cap(day)}'s actually {article} {t.title.lower()}, not a {named} session.", name))
        name = None
        phrase = "it"
    if ack:
        parts.append(_named(ack, name) if name else ack)
        name = None
    if (hard or long) and load != "light" and gap >= 2:
        parts.append(f"{_is(phrase)} {gap} days away, so you've time to recover before it. "
                     f"If your legs still feel heavy that morning, ask me and I'll make it easier.")
        chips.append(f"Make {day} easier")
    elif (hard or long) and load != "light":
        change = plan_changes.ease_day(context.week_for(target), target)
        swap = f"an easy {VERBS.get(item.sport, 'session')}" if hard else "something shorter"
        if not ask.activity:
            why = f"so you keep moving without asking too much {_after_what(ask)}"
        elif gap == 0:
            why = "so you're not doing two big sessions in one day"
        else:
            why = "so you keep moving without two hard days in a row"
        parts.append(f"{_is(phrase)} a {'hard' if hard else 'long'} one, and I wouldn't stack it on top of that. "
                     f"I'd make it {swap} rather than skip it, {why}. Approve the change below, or keep the plan as it is.")
        chips.append(RECOVERY_CHIP)
    elif hard or long:
        parts.append(f"{_cap(phrase)} can stay. Warm up a little longer, and if your legs still feel heavy after 15 minutes, "
                     f"{VERBS.get(item.sport, 'go')} it easy instead.")
        chips.append(f"Make {day} easier")
    elif lifting:
        if load == "big" or "sore" in ask.cues:
            change = plan_changes.ease_day(context.week_for(target), target)
            parts.append(f"{_cap(phrase)} can stay with one set fewer per lift, so your legs aren't asked for everything {_after_what(ask)}. "
                         "Approve it below, or keep it as planned.")
        else:
            parts.append(f"{_cap(phrase)} should be fine. Keep the weights the same and stop each set with a couple of reps left, as usual.")
    else:
        if load == "big":
            parts.append(f"{_is(phrase)} easy, so I'd keep it: an easy {VERBS.get(item.sport, 'session')} is a gentle way back {_after_what(ask)}. "
                         "Keep it conversational, and cut it short if your legs are still heavy.")
            chips.append(f"Make {day} easier")
        else:
            parts.append(f"{_is(phrase)} easy, so go ahead. Keep it conversational"
                         + (", and cut it short if your legs stay heavy." if load == "moderate" else "."))
            if load == "light":
                chips.append(f"Make {day} easier")
    if load != "light" and RECOVERY_CHIP not in chips:
        parts.append(RECOVERY_OFFER)
        chips.insert(0, RECOVERY_CHIP)
    return Reply(" ".join(parts), chips, change=change, change_day=target if change else None)


def recovery(context) -> Reply:
    name = first_name(context.user)
    text = (f"Here's a quick one{', ' + name if name else ''}: ten minutes of very easy movement, then five of foam rolling "
            "if you have a roller. In the studies, both took the edge off soreness a little.")
    return Reply(text, ["How am I doing?", "What's next?"], used=("shared.active_recovery",), routine=RECOVERY_ROUTINE)


# How am I doing? -----------------------------------------------------------------------

def _volume(user, settings, today: date, sport: str | None = None, weeks: int = REPORT_WEEKS) -> dict:
    """Minutes recorded per week and sport, from activities only. Lifts without a recorded time count as sessions, not minutes."""
    current = week_of(today, settings.week_start)
    starts = [current - timedelta(weeks=weeks - 1 - n) for n in range(weeks)]
    minutes: dict[tuple[date, str], float] = defaultdict(float)
    sessions: dict[str, int] = defaultdict(int)
    untimed = 0
    for activity in Activity.objects.filter(owner=user, started_at__date__gte=starts[0] - timedelta(days=1)).exclude(sport="transition"):
        day = local_date(activity, settings)
        if day < starts[0] or day > today:
            continue
        kind = activity.sport if activity.sport in SPORT_ORDER else "other"
        if sport and kind != sport:
            continue
        sessions[kind] += 1
        if activity.timer_seconds:
            minutes[(week_of(day, settings.week_start), kind)] += activity.timer_seconds / 60
        else:
            untimed += 1
    present = [s for s in (*SPORT_ORDER, "other") if any(k[1] == s for k in minutes)]
    entries = [{"week": start.isoformat(), "label": f"{start.strftime('%b')} {start.day}", "sport": s,
                "minutes": round(minutes.get((start, s), 0))} for start in starts for s in present]
    totals = [sum(minutes.get((start, s), 0) for s in present) for start in starts]
    last_four = totals[-4:]
    return {"entries": entries, "sports": present, "labels": {s: SPORT_LABELS.get(s, "Other") for s in present},
            "average_label": planner.hours_label(int(sum(last_four) / len(last_four) // 5 * 5)) if any(last_four) else None,
            "untimed_sessions": untimed, "sessions": dict(sessions)}


def _goal_clause(goal: dict) -> str | None:
    measure = goal["title"].replace(" · ", " for ").lower()
    value, change, verdict = goal["value"], goal["change"], goal["verdict"]
    if value is None:
        return f"it's too early to read your {measure}: there isn't enough recorded yet"
    if verdict == "improving":
        return f"your {measure} is up to {value}" + (f", {change.lstrip('−-+')} up on the month before" if change else "")
    if verdict == "holding":
        return f"your {measure} is holding at {value}"
    if verdict == "slipping":
        return f"your {measure} has slipped to {value}" + (f", {change.lstrip('−-+')} down on the month before" if change else "")
    if verdict == "maintained":
        return f"your {measure} is holding at {value}"
    return f"your {measure} is {value} so far, too early to call"


def _this_week(context) -> tuple[list[dict], list[dict], list[dict]]:
    start = context.this_week
    rows = [r for r in context.rows if start <= r.date <= start + timedelta(days=6)]
    done = [context.payloads[r.id] for r in rows if context.payloads[r.id]["state"] == "completed"]
    dropped = [context.payloads[r.id] for r in rows if context.payloads[r.id]["state"] in ("skipped", "missed")]
    left = [context.payloads[r.id] for r in rows if context.payloads[r.id]["state"] in ("today", "upcoming")]
    return done, dropped, left


def _titles(payloads: list[dict]) -> str:
    names = [p["title"].lower() for p in payloads]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _protect(goals: list[dict], context) -> str | None:
    """The one session that most serves a goal that's slipping: the intuition a coach would add."""
    for goal in goals:
        if goal["verdict"] != "slipping":
            continue
        for item in _upcoming(context):
            t = item.template
            serves = item.sport == goal["sport"] and (t.is_long if goal["kind"] == "further" else t.intensity == "hard"
                                                       if goal["kind"] == "faster" else True)
            if serves:
                measure = goal["title"].split(" · ")[0].lower()
                return f"{_cap(_phrase(item, context.today))} is the session that moves your {measure}, so that's the one to protect."
    return None


def progress(context, ask: Ask) -> Reply:
    name = first_name(context.user)
    payload = plan_service.goals_payload(context.user, context.settings, context.today)
    goals = [g for g in payload["goals"] if not ask.sport or g["sport"] == ask.sport]
    volume = _volume(context.user, context.settings, context.today, ask.sport)
    parts = []
    block = payload.get("block")
    if block and not ask.sport:
        done, dropped, left = _this_week(context)
        opener = f"Here's where you are, {name}." if name else "Here's where you are."
        week = f"You're in week {block['week']} of {block['of']}"
        if done and dropped:
            week += f": you did the {_titles(done)}, and the {_titles(dropped)} dropped out."
        elif done:
            week += f", and you've done the {_titles(done)} so far."
        elif dropped:
            week += f", and the {_titles(dropped)} dropped out."
        else:
            week += "."
        parts += [opener, week]
    elif ask.sport:
        parts.append(f"Here's your {SPORT_LABELS.get(ask.sport, ask.sport).lower()}" + (f", {name}." if name else "."))
    steady = [g for g in goals if g["value"] is not None and g["verdict"] in ("holding", "maintained")]
    moving = [g for g in goals if g["value"] is not None and g["verdict"] not in ("holding", "maintained")]
    early = [g["title"].split(" · ")[0].lower() for g in goals if g["value"] is None]
    if steady:
        names = [f"{g['title'].replace(' · ', ' for ').lower()} ({g['value']})" for g in steady]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        parts.append(f"Your {listed} {'is' if len(names) == 1 else 'are'} holding steady.")
    for goal in moving:
        parts.append(_cap(_goal_clause(goal)) + ".")
    if early:
        listed = early[0] if len(early) == 1 else ", ".join(early[:-1]) + " and " + early[-1]
        parts.append(f"It's too early to read your {listed}: there isn't enough recorded yet.")
    if not goals:
        parts.append("There's no goal for that yet, so here's what you've recorded." if ask.sport else "You haven't set any goals yet.")
    protect = _protect(goals, context)
    if protect:
        parts.append(protect)
    else:
        coming = _upcoming(context, context.today + timedelta(days=1))
        valued = [g for g in goals if g["value"]]
        steady = valued and all(g["verdict"] in ("improving", "holding", "maintained") for g in valued)
        if coming:
            parts.append(f"{'Keep it steady: next' if steady else 'Next'} up is {_phrase(coming[0], context.today)}.")
    if volume["average_label"] and not goals:
        parts.append(f"Over the last 4 weeks you've averaged {volume['average_label']} a week.")
    report = {
        "block": block if not ask.sport else None,
        "volume": volume,
        "goals": [{"label": g["goal_label"], "sport": g["sport"], "measure": g["title"], "value": g["value"], "change": g["change"],
                   "verdict": g["verdict"], "verdict_label": g["verdict_label"], "lower_is_better": g["lower_is_better"],
                   "points": [{"week": p["week"], "value": p["trend"] if p.get("trend") is not None else p["value"], "display": p["display"]}
                              for p in g["points"] if p["value"] is not None or p.get("trend") is not None]}
                  for g in goals],
    }
    chips = ["Design a workout", "What's next?"] if not protect else ["What's next?", "Design a workout"]
    return Reply(" ".join(parts), chips, report=report)


# What did I do? --------------------------------------------------------------------------

def recent(context, ask: Ask) -> Reply:
    settings, today = context.settings, context.today
    week_start = week_of(today, settings.week_start)
    if ask.period == "last_week":
        start, end, label = week_start - timedelta(days=7), week_start - timedelta(days=1), "Last week"
    elif ask.period == "month":
        start, end, label = today - timedelta(days=27), today, "Over the last 4 weeks"
    else:
        start, end, label = week_start, today, "This week"
    by_sport: dict[str, list[Activity]] = defaultdict(list)
    for activity in Activity.objects.filter(owner=context.user, started_at__date__gte=start - timedelta(days=1),
                                            started_at__date__lte=end + timedelta(days=1)).exclude(sport="transition"):
        if start <= local_date(activity, settings) <= end:
            by_sport[activity.sport if activity.sport in SPORT_ORDER else "other"].append(activity)
    if ask.sport:
        by_sport = {s: a for s, a in by_sport.items() if s == ask.sport}
    total = sum((a.timer_seconds or 0) for acts in by_sport.values() for a in acts) / 60
    span = f" ({start.strftime('%b')} {start.day}–{end.strftime('%b')} {end.day})" if ask.period != "this_week" else ""
    if not by_sport:
        text = f"{label}{span} you haven't recorded anything{' for that sport' if ask.sport else ''} yet."
        return Reply(text, ["How am I doing?", "What's next?"])
    pieces = []
    for sport in (*SPORT_ORDER, "other"):
        acts = by_sport.get(sport)
        if not acts:
            continue
        one, many = SPORT_NOUNS.get(sport, ("session", "sessions"))
        minutes = sum(a.timer_seconds or 0 for a in acts) / 60
        noun = f"a {one}" if len(acts) == 1 else f"{len(acts)} {many}"
        pieces.append(f"{noun} ({planner.hours_label(int(minutes))})" if minutes else noun)
    listed = pieces[0] if len(pieces) == 1 else ", ".join(pieces[:-1]) + " and " + pieces[-1]
    text = f"{label}{span} you trained {planner.hours_label(int(total))}: {listed}."
    if ask.period == "month" and not ask.sport and total:
        shares = []
        for sport in (*SPORT_ORDER, "other"):
            minutes = sum(a.timer_seconds or 0 for a in by_sport.get(sport, [])) / 60
            if minutes:
                shares.append(f"{SPORT_LABELS.get(sport, 'other').lower()} {round(100 * minutes / (total or 1))}%")
        text += f" By time, that's {', '.join(shares)}."
        if "swimming" in by_sport:
            text += " Your plan covers riding, running and lifting, so swims count here when you record them but don't change it."
    if context.plan and ask.period in ("this_week", "last_week"):
        rows = [r for r in context.rows if start <= r.date <= end] if ask.period == "this_week" else []
        done = [context.payloads[r.id] for r in rows if context.payloads[r.id]["state"] == "completed"]
        dropped = [context.payloads[r.id] for r in rows if context.payloads[r.id]["state"] in ("skipped", "missed")]
        if done or dropped:
            text += f" That's {len(done)} of {len(done) + len(dropped)} planned sessions so far" + (
                f"; the {_titles(dropped)} dropped out." if dropped else ".")
    volume = _volume(context.user, settings, today, ask.sport, weeks=4 if ask.period == "month" else REPORT_WEEKS)
    return Reply(text, ["How am I doing?", "What's next?"], report={"block": None, "volume": volume, "goals": []})


# A workout ------------------------------------------------------------------------------

def _workout_chips(context) -> list[str]:
    setup = _setup(context.user)
    sports = [g.sport for g in setup.goals] if setup and setup.goals else ["cycling", "running"]
    chips = []
    for sport in sports[:2]:
        if sport == "cycling":
            chips.append("Design a hard bike workout, 60 minutes")
        elif sport == "running":
            chips.append("Design an easy 45 minute run workout")
        elif sport == "strength":
            chips.append("Design a lifting session")
    chips.append("Give me a 15 minute recovery routine")
    return chips


def _main_set(segments: list[dict]) -> str:
    """The workout in a sentence: the main set with its target, and what's around it."""
    if not segments:
        return ""
    top = max(s["effort"] for s in segments)
    main = [s for s in segments if s["effort"] == top]
    first = main[0]
    cue = re.sub(r"\. (\w)", lambda m: ", " + m.group(1).lower(), first["cue"].rstrip("."))
    target = f"at {first['target']}" if first["target"] else f"({cue[:1].lower() + cue[1:]})"
    if top <= 2:
        steady = sum(s["minutes"] for s in main)
        return f"It's {steady} minutes steady {target}, with an easy start and finish."
    lengths = {s["minutes"] for s in main}
    if len(main) > 1 and len(lengths) == 1:
        index = segments.index(first)
        gap = segments[index + 1]["minutes"] if index + 1 < len(segments) and segments[index + 1]["effort"] < top else None
        sentence = f"The main set is {len(main)} × {first['minutes']} minutes {first['label'].lower()} {target}"
        sentence += f", with {gap} minutes easy between" if gap else ""
    else:
        sentence = f"The main set is {sum(s['minutes'] for s in main)} minutes {first['label'].lower()} {target}"
    steady = [s for s in segments if s["label"] == "Steady" and s["effort"] < top]
    if steady:
        sentence += f", then {steady[0]['minutes']} minutes steady"
    return sentence + "."


def _template_for(sport: str, kind: str | None, setup) -> str:
    experience = setup.experience if setup else "some"
    if kind and kind in WORKOUT_TEMPLATES.get(sport, {}):
        return WORKOUT_TEMPLATES[sport][kind]
    if sport == "strength":
        return "lift_a"
    return QUALITY_FOR[(sport, experience)]


def workout(context, ask: Ask) -> Reply:
    if not (ask.sport or ask.kind or ask.minutes or ask.day):
        return Reply("Happy to. What are you after? These fit your week.", _workout_chips(context))
    setup = _setup(context.user)
    today = context.today
    planned = [i for i in context.items if ask.day and i.date == ask.day and i.open]
    sport = ask.sport or (planned[0].sport if planned else None) or (setup.goals[0].sport if setup and setup.goals else "cycling")
    if sport not in WORKOUT_TEMPLATES:
        return Reply("I can design rides, runs and lifting sessions.", _workout_chips(context))
    wanted = _template_for(sport, ask.kind, setup)
    template, note = (planner.choose(wanted, setup) if setup else (plan_templates.TEMPLATES[wanted], None))
    if note:
        note = note.replace("so this plan uses", "so this is a")
    minutes = ask.minutes or next((i.minutes for i in planned if i.sport == sport), None) or template.default_minutes
    notes = [note] if note else []
    fitted = min(template.max_minutes, max(template.min_minutes, minutes))
    if fitted != minutes:
        notes.append(f"A {template.title.lower()} runs {template.min_minutes}–{template.max_minutes} minutes, so this one is {fitted}.")
    cap = planner.spike_cap(sport, setup) if setup else None
    if cap and fitted > cap and template.min_minutes <= cap:
        fitted = cap
        notes.append(f"It's capped at {cap} minutes, 10% over your longest run in the last 30 days.")
    minutes = planner.round_down(fitted) if fitted % planner.STEP_MINUTES else fitted
    block = plan_service.block_payload(context.user, context.settings, today, context.plan) if context.plan else None
    step = min(block["week"], plan_templates.BUILD_WEEKS) if block else None
    equipment = context.plan.inputs.get("equipment", "full_gym") if context.plan else (setup.equipment if setup else "full_gym")
    structure = plan_templates.structure(template, minutes, equipment=equipment, sets=3, step=step)
    facts = plan_service.Facts(context.user, context.settings, today, today, today)
    described = plan_service._described(sport=sport, title=template.title, template_key=template.key, intensity=template.intensity,
                                        minutes=minutes, structure=structure, time_of_day="", facts=facts)
    for_day = f" for {when(ask.day, today)}" if ask.day else ""
    parts = [f"Here's a {minutes}-minute {template.title.lower()}{for_day}."]
    if described["segments"]:
        parts.append(_main_set(described["segments"]))
    elif described["exercises"]:
        lifts = [e["name"].lower() for e in described["exercises"]]
        parts.append(f"It's {', '.join(lifts[:-1])} and {lifts[-1]}, {described['exercises'][0]['sets']} sets each, "
                     f"stopping with about 2 reps left.")
    parts += notes
    chips: list[str] = []
    change = change_day = None
    same_sport = [i for i in planned if i.sport == sport]
    if ask.day and same_sport and context.plan:
        change = plan_changes.swap_session(context.week_for(ask.day), same_sport[0].id, template.key, minutes)
        change_day = ask.day
        if change.status == "ready":
            parts.append(f"{_cap(_phrase(same_sport[0], today))} would become this. Approve it below to put it on your plan.")
        elif change.status == "nothing_to_do":
            parts.append(f"That's already what's on your plan for {when(ask.day, today)}.")
    elif ask.day and planned:
        parts.append(f"{_cap(when(ask.day, today))} already has your {planned[0].template.title.lower()}, and a planned session can't "
                     "change sport, so treat this as extra if you have the time.")
    elif ask.day and context.plan:
        parts.append(f"Nothing's planned {'on ' if when(ask.day, today) not in ('today', 'tomorrow') else ''}{when(ask.day, today)}, "
                     "and plans can't add a session yet, so it won't show on your plan. It's yours if you want it.")
    elif context.plan:
        swap = next((i for i in _upcoming(context) if i.sport == sport and i.template.intensity == template.intensity), None) or \
            next((i for i in _upcoming(context) if i.sport == sport), None)
        if swap:
            day = when(swap.date, today)
            chips.append(f"Put a {minutes} minute {template.title.lower()} on {day}")
    chips.append("Give me a 15 minute recovery routine" if template.intensity == "hard" else "How am I doing?")
    return Reply(" ".join(p for p in parts if p), chips, change=change, change_day=change_day,
                 used=template.concepts[:2], workout=described)


# How do I improve? -------------------------------------------------------------------------

def improve(context, ask: Ask) -> Reply:
    """What moves the measure they asked about, what their plan already does, and the next step."""
    from . import knowledge

    sport = ask.sport or "cycling"
    setup = _setup(context.user)
    experience = setup.experience if setup else "some"
    name = first_name(context.user)
    lib = knowledge.library()
    parts: list[str] = []
    used: list[str] = []
    if ask.weeks and ask.weeks <= 6 and sport in ("cycling", "running"):
        parts.append(_named(f"{'A month' if ask.weeks == 4 else f'{ask.weeks} weeks'} is short, but it's enough to start.", name))
        name = None
    if sport == "cycling" and ask.kind != "further":
        entry = lib.concepts["cycling.vo2_intervals"]
        parts.append("The usual way to raise FTP is regular sustained riding near threshold, with easy riding around it.")
        parts.append(entry.important_notes[0])
        used += ["cycling.threshold_work", "cycling.vo2_intervals"]
    elif sport == "running" and ask.kind != "further":
        entry = lib.concepts["running.intervals"]
        parts.append("The usual way to get faster is regular comfortably hard running, with easy running around it.")
        parts.append(entry.important_notes[1])
        used += ["running.threshold_tempo", "running.intervals"]
    elif sport in ("cycling", "running"):
        entry = lib.concepts["running.long_run" if sport == "running" else "cycling.aerobic_zone2"]
        parts.append(_cap(entry.definition))
        used.append(entry.id)
    else:
        entry = lib.concepts["lifting.progressive_overload"]
        parts.append(entry.definition + " " + entry.important_notes[1])
        used.append(entry.id)
    hard_allowed = planner.HARD_LIMIT[experience]
    if sport in ("cycling", "running") and ask.kind != "further":
        parts.append(f"For where you are, that's {'one hard session a week' if hard_allowed == 1 else 'up to two hard sessions a week' if hard_allowed == 2 else 'easy sessions first, with harder work once you train regularly'}.")
    key = next((i for i in _upcoming(context) if i.sport == sport and (i.template.is_long if ask.kind == "further" else i.template.intensity == "hard")), None)
    chips: list[str] = []
    goal_sports = [g.sport for g in setup.goals if g.role == "primary"] if setup else []
    wanted_kind = "long" if ask.kind == "further" else None
    shown = None
    if sport in WORKOUT_TEMPLATES:
        suggested = workout(context, Ask("workout", sport=sport, kind=wanted_kind))
        same = key is not None and suggested.workout is not None and key.template_key == suggested.workout["template_key"]
        if same:
            parts.append(f"Your plan already has it: {_phrase(key, context.today)}. Here's how it looks.")
            shown = context.payloads[key.id]
        elif suggested.workout:
            shown = suggested.workout
            title = shown["title"].lower()
            if key and _top(shown["template_key"]) > _top(key.template_key):
                parts.append(f"Your plan has {_phrase(key, context.today)}. A {title} works a little closer to your threshold, "
                             "so here's one you could swap in.")
            elif key:
                parts.append(f"Your plan has {_phrase(key, context.today)}, and here's the {title} I'd use for it.")
            else:
                parts.append(f"Here's the {title} I'd use for it.")
            chips += [c for c in suggested.suggestions if c.startswith("Put ")]
    if sport not in goal_sports:
        goal_text = {"cycling": "I want to improve my FTP", "running": "I want to run faster", "strength": "I want to get stronger"}[sport]
        if ask.kind == "further":
            goal_text = {"cycling": "I want to ride further", "running": "I want to run further"}.get(sport, goal_text)
        parts.append("If this is your main goal now, I can draft a plan built around it.")
        chips.append(goal_text)
    chips.append("How am I doing?")
    return Reply(" ".join(parts), chips, used=tuple(dict.fromkeys(used)), workout=shown)


def _top(template_key: str) -> float:
    """How hard a session's hardest block is: its top power as a share of FTP, or its effort."""
    template = plan_templates.TEMPLATES[template_key]
    if template.build is None:
        return 0
    segments = template.build(template.default_minutes, None)
    return max((s.power[1] if s.power else s.effort / 4) for s in segments)


# Triathlon, swimming, and wanting more -------------------------------------------------------

def triathlon(context, text: str) -> Reply:
    lowered = text.lower()
    name = first_name(context.user)
    swims = Activity.objects.filter(owner=context.user, sport="swimming", started_at__date__gte=context.today - timedelta(days=27))
    swum = sum(a.timer_seconds or 0 for a in swims) / 60
    if "count" in lowered:
        text = ("Yes, swims you record count toward your weekly hours and show in your history"
                + (f": {planner.hours_label(int(swum))} in the last 4 weeks." if swum else ".")
                + " Your plan doesn't schedule swims yet, so a swim doesn't change it.")
        return Reply(_named(text, name), ["How am I doing?", "What did I do this week?"])
    if "brick" in lowered or "off the bike" in lowered:
        return Reply("I don't have reviewed material on brick training yet, so I won't guess, and plans don't include bricks. "
                     "I can talk about your riding and running separately.", ["How am I doing?", "Design a workout"])
    if "swim" in lowered and not any(w in lowered for w in ("triathlon", "ironman", "70.3")):
        return Reply(_named("Plans don't include swimming yet, so I can't add one. Swims you record still count toward your weekly "
                            "hours. For now your plan covers riding, running and lifting.", name), ["How am I doing?"])
    reply = ("Plans can't build toward a race date or include swimming yet, so I can't plan a triathlon properly. "
             "What I can do now is build the bike and run around it, and keep your lifting going.")
    if "ready" in lowered:
        report = progress(context, Ask("progress"))
        return Reply(_named("I can't judge race readiness, and plans don't cover swimming or race dates yet.", name)
                     + " Here's how your riding and running look.", ["I want to ride faster and run further"], report=report.report)
    return Reply(_named(reply, name) if name else reply, ["I want to ride faster and run further", "How am I doing?"])


def more(context) -> Reply:
    name = first_name(context.user)
    next_week = context.this_week + timedelta(days=7)
    coming = [i for i in context.items if next_week <= i.date <= next_week + timedelta(days=6)]
    parts = [f"Good to hear{', ' + name if name else ''}. I'd bank it rather than add more."]
    if coming:
        parts.append(f"Next week already has {len(coming)} sessions, {planner.hours_label(sum(i.minutes for i in coming))}, "
                     "and the plan builds from week to week.")
    parts.append("Plans can't add sessions yet, and a big jump in one session is when overuse injuries become more common for runners.")
    return Reply(" ".join(parts), ["What's next?", "How am I doing?"], used=("running.long_run",))
