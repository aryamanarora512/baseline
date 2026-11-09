"""How a saved week changes when something comes up.

Pure, like planner.py: a week and a request go in, the edits and a one- or
two-sentence explanation come out. This is the only place that decides how a week
changes. A language model can say what the athlete wants; the week itself always
comes from these rules, so it can't invent training or break a limit.

Rules, in the same conservative spirit as the planner:
- Finished, skipped, and past sessions never change, and missed time is never made
  up elsewhere. Time that's lost stays lost, and the explanation says so.
- Sessions move only within their week, to a future day the athlete usually trains
  on, and never onto a blocked day.
- Hard sessions don't go side by side unless the athlete explicitly asks for it,
  and then the explanation says what that costs.
- A session that matters most (hard or long) is protected first.

`validate` checks the result again before anything is proposed or saved.
"""

from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from . import planner
from .plan_templates import TEMPLATES, Template

DAY_NAMES = planner.WEEKDAYS


@dataclass(frozen=True)
class Item:
    """One session in the week."""
    id: int
    date: date
    sport: str
    template_key: str
    minutes: int
    open: bool = True  # False when done, skipped, or in the past

    @property
    def template(self) -> Template:
        return TEMPLATES[self.template_key]

    @property
    def is_key(self) -> bool:
        return self.template.intensity == "hard" or self.template.is_long


@dataclass(frozen=True)
class Week:
    today: date
    start: date
    end: date
    items: tuple[Item, ...]
    usual_days: frozenset[int]
    blocked: frozenset[date] = frozenset()
    limits: dict[date, int] = field(default_factory=dict)
    budget_minutes: int = 0


@dataclass(frozen=True)
class Edit:
    session_id: int
    date: date
    minutes: int
    template_key: str
    dropped: bool = False
    fewer_sets: bool = False


@dataclass(frozen=True)
class Change:
    status: str  # ready, nothing_to_do, or not_possible
    explanation: str
    edits: tuple[Edit, ...] = ()
    constraint: tuple[date, int | None] | None = None  # (date, max minutes); None means no training
    explicit: bool = False  # the athlete named exactly this, so spacing warnings don't block it


class ChangeRejected(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def day_label(day: date) -> str:
    """Always the day's name. Explanations are kept with a change, and "tomorrow" wouldn't age well."""
    return DAY_NAMES[day.weekday()]


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:] if text else text


def _nothing(explanation: str) -> Change:
    return Change("nothing_to_do", explanation)


def _no(explanation: str) -> Change:
    return Change("not_possible", explanation)


# Checking an arrangement ------------------------------------------------------

def _after(week: Week, edits: tuple[Edit, ...] | list[Edit]) -> list[Item]:
    """The week's sessions once the edits are applied. Dropped sessions are gone."""
    by_id = {e.session_id: e for e in edits}
    out = []
    for item in week.items:
        edit = by_id.get(item.id)
        if edit is None:
            out.append(item)
        elif not edit.dropped:
            out.append(replace(item, date=edit.date, minutes=edit.minutes, template_key=edit.template_key))
    return out


def _score(week: Week, items: list[Item]) -> int:
    weekend_free = any(day >= 5 for day in week.usual_days)
    return planner.penalty([i.template for i in items], [i.date.weekday() for i in items], weekend_free)


def _hard_clash(items: list[Item]) -> bool:
    hard = [i.date for i in items if i.template.intensity == "hard"]
    return any(abs((a - b).days) == 1 for n, a in enumerate(hard) for b in hard[n + 1:])


def validate(week: Week, change: Change) -> None:
    """Every proposal passes this, whoever asked for it, however it was understood."""
    items = {i.id: i for i in week.items}
    for edit in change.edits:
        item = items.get(edit.session_id)
        if item is None:
            raise ChangeRejected("That session isn't in this week.")
        if not item.open:
            raise ChangeRejected("Finished and past sessions can't change.")
        template = TEMPLATES.get(edit.template_key)
        if template is None or template.sport != item.sport:
            raise ChangeRejected("A session can't change sport or use an unknown template.")
        if edit.dropped:
            continue
        if not week.start <= edit.date <= week.end or edit.date < week.today:
            raise ChangeRejected("Sessions can only move to a day still to come in their week.")
        if edit.date in week.blocked:
            raise ChangeRejected(f"{DAY_NAMES[edit.date.weekday()]} is marked as unavailable.")
        if not template.min_minutes <= edit.minutes <= template.max_minutes:
            raise ChangeRejected(f"{template.title} has to be {template.min_minutes}–{template.max_minutes} minutes.")
        limit = week.limits.get(edit.date)
        if limit is not None and edit.minutes > limit:
            raise ChangeRejected("That day has a shorter limit.")
    after = _after(week, change.edits)
    dates = [i.date for i in after]
    if len(dates) != len(set(dates)) and len([i.date for i in week.items]) == len({i.date for i in week.items}):
        raise ChangeRejected("That would put two sessions on one day.")
    if sum(i.minutes for i in after) > max(week.budget_minutes, sum(i.minutes for i in week.items)):
        raise ChangeRejected("That would go over your weekly time.")
    if not change.explicit and _hard_clash(after) and not _hard_clash(list(week.items)):
        raise ChangeRejected("That would put two hard sessions side by side.")


# Finding a day ----------------------------------------------------------------

def _candidate_days(week: Week, moving: Item, *, minutes: int) -> list[date]:
    taken = {i.date for i in week.items if i.id != moving.id}
    out = []
    day = max(week.start, week.today + timedelta(days=1))
    while day <= week.end:
        limit = week.limits.get(day)
        if (day != moving.date and day.weekday() in week.usual_days and day not in week.blocked and day not in taken
                and (limit is None or limit >= minutes)):
            out.append(day)
        day += timedelta(days=1)
    return out


def _best_day(week: Week, moving: Item) -> date | None:
    """The free day that fits the spacing rules best, nearest first among equals."""
    options = []
    for day in _candidate_days(week, moving, minutes=moving.minutes):
        items = _after(week, [Edit(moving.id, day, moving.minutes, moving.template_key)])
        if not _hard_clash(items):
            options.append((_score(week, items), abs((day - moving.date).days), day))
    return min(options)[2] if options else None


def _neighbour_note(week: Week, items: list[Item], moved: Item, day: date) -> str:
    """The compromise, if the moved session now sits beside a demanding one."""
    if not moved.is_key:
        return ""
    for other in sorted(items, key=lambda i: i.date):
        if other.id != moved.id and abs((other.date - day).days) == 1 and other.is_key:
            return f" It now sits next to your {other.template.title.lower()}, so the second one may feel harder."
    return ""


# The requests -----------------------------------------------------------------

def _open_on(week: Week, day: date) -> list[Item]:
    return [i for i in week.items if i.date == day and i.open]


def block_day(week: Week, day: date, keep_sports: tuple[str, ...] = ()) -> Change:
    """The athlete can't train on `day`."""
    if day < week.today:
        return _no("That day has already passed.")
    name = day_label(day)
    sessions = _open_on(week, day)
    if not sessions:
        finished = [i for i in week.items if i.date == day]
        if finished:
            return _nothing(f"{_sentence(name)}'s session is already finished, so nothing needs to change.")
        return _nothing(f"Nothing is planned {_on(name)}, so nothing needs to change.")
    item = sessions[0]
    title = item.template.title
    constraint = (day, None)
    target = _best_day(week, item)
    kept = f" Your {_sports_label(keep_sports)} stays where it is." if keep_sports else " Nothing else changes."
    if target:
        items = _after(week, [Edit(item.id, target, item.minutes, item.template_key)])
        note = _neighbour_note(week, items, item, target)
        return Change("ready", f"{title} moves to {day_label(target)}.{note or kept}",
                      (Edit(item.id, target, item.minutes, item.template_key),), constraint)
    if item.is_key:
        replaceable = [i for i in week.items if i.open and i.id != item.id and not i.is_key
                       and i.date > week.today and i.sport not in keep_sports]
        options = []
        for other in replaceable:
            edits = [Edit(item.id, other.date, item.minutes, item.template_key),
                     Edit(other.id, other.date, other.minutes, other.template_key, dropped=True)]
            items = _after(week, edits)
            if not _hard_clash(items) and item.minutes <= week.limits.get(other.date, item.minutes):
                # An easy run or ride gives way before a lift, which is harder to replace.
                options.append((other.sport == "strength", _score(week, items), abs((other.date - day).days), other.date, other.id, tuple(edits)))
        if options:
            best = min(options)
            other = next(i for i in week.items if i.id == best[4])
            return Change("ready", f"There's no free day left, so {title.lower()} takes {day_label(other.date)}'s slot and "
                                   f"{other.template.title.lower()} drops out. Those {other.minutes} minutes aren't made up later.",
                          best[5], constraint)
    return Change("ready", f"There's no free day left this week, so {title.lower()} drops out. It isn't made up later.",
                  (Edit(item.id, item.date, item.minutes, item.template_key, dropped=True),), constraint)


def _on(name: str) -> str:
    return f"on {name}"


def _sports_label(sports: tuple[str, ...]) -> str:
    return " and ".join(planner.SPORT_NAMES.get(s, s) for s in sports)


def _repeat_count(template: Template, minutes: int) -> int | None:
    if template.build is None or template.intensity != "hard":
        return None
    return sum(1 for s in template.build(minutes) if s.effort >= 3)


def limit_day(week: Week, day: date, minutes: int, keep_sports: tuple[str, ...] = ()) -> Change:
    """The athlete has at most `minutes` on `day`."""
    if day < week.today:
        return _no("That day has already passed.")
    name = day_label(day)
    sessions = _open_on(week, day)
    if not sessions:
        return _nothing(f"Nothing is planned {_on(name)}, so {minutes} minutes is plenty.")
    item = sessions[0]
    title = item.template.title
    if item.minutes <= minutes:
        return _nothing(f"{title} is already {item.minutes} minutes, so it fits.")
    constraint = (day, minutes)
    fits = planner.round_down(minutes)
    if fits >= item.template.min_minutes:
        before, after = _repeat_count(item.template, item.minutes), _repeat_count(item.template, fits)
        repeats = f" That's {after} repeats instead of {before}." if before and after and before != after else ""
        return Change("ready", f"{title} drops from {item.minutes} to {fits} minutes.{repeats} "
                               f"The other {item.minutes - fits} aren't added anywhere else.",
                      (Edit(item.id, day, fits, item.template_key),), constraint)

    # It can't be that short. Trade with a session that can, so the day still gets used.
    options = []
    for other in week.items:
        if (other.id == item.id or not other.open or other.date <= week.today or other.is_key
                or other.sport in keep_sports or other.template.min_minutes > fits):
            continue
        edits = (Edit(item.id, other.date, item.minutes, item.template_key),
                 Edit(other.id, day, min(other.minutes, fits), other.template_key))
        items = _after(week, edits)
        if not _hard_clash(items) and item.minutes <= week.limits.get(other.date, item.minutes):
            options.append((_score(week, items), abs((other.date - day).days), other.date, other.id, edits))
    if options:
        best = min(options)
        other = next(i for i in week.items if i.id == best[3])
        shorter = min(other.minutes, fits)
        lost = f" The {other.minutes - shorter} minutes it loses aren't added anywhere else." if other.minutes > shorter else ""
        return Change("ready", f"{title} needs more than {minutes} minutes, so it moves to {day_label(other.date)}. "
                               f"{other.template.title} comes to {name} at {shorter} minutes.{lost}", best[4], constraint)

    target = _best_day(week, item)
    if target:
        edit = Edit(item.id, target, item.minutes, item.template_key)
        note = _neighbour_note(week, _after(week, [edit]), item, target)
        return Change("ready", f"{title} needs more than {minutes} minutes, so it moves to {day_label(target)}, "
                               f"and {name} is free.{note}", (edit,), constraint)
    easy = TEMPLATES.get(planner.EASY.get(item.sport, ""))
    if easy and easy.key != item.template_key and easy.min_minutes <= fits:
        return Change("ready", f"{title} becomes {easy.title.lower()} for {fits} minutes. It's the one thing that fits, "
                               "and the rest isn't made up later.", (Edit(item.id, day, fits, easy.key),), constraint)
    return Change("ready", f"{minutes} minutes is too short for {title.lower()}, so it drops out this week. It isn't made up later.",
                  (Edit(item.id, day, item.minutes, item.template_key, dropped=True),), constraint)


def move_session(week: Week, session_id: int, day: date, keep_sports: tuple[str, ...] = ()) -> Change:
    """The athlete asked for this session on this day, so spacing is advice, not a veto."""
    item = next((i for i in week.items if i.id == session_id), None)
    if item is None:
        return _no("Sessions can only move within their week for now.")
    if not item.open:
        return _no(f"{item.template.title} is already finished, so it can't move.")
    if day == item.date:
        return _nothing(f"{item.template.title} is already on that day.")
    if day < week.today:
        return _no("That day has already passed.")
    if not week.start <= day <= week.end:
        return _no("Sessions can only move within their week for now.")
    name = day_label(day)
    if day in week.blocked:
        return _no(f"You marked {name} as unavailable.")
    occupant = next((i for i in week.items if i.date == day), None)
    if occupant and not occupant.open:
        return _no(f"{_sentence(name)} already has a finished session.")
    if occupant and occupant.sport in keep_sports:
        return _no(f"{_sentence(name)} has your {occupant.template.title.lower()}, and you asked to keep your "
                   f"{_sports_label(keep_sports)} where it is.")
    minutes = item.minutes
    limit = week.limits.get(day)
    if limit is not None and minutes > limit:
        fits = planner.round_down(limit)
        if fits < item.template.min_minutes:
            return _no(f"{_sentence(name)} is limited to {limit} minutes, which is too short for {item.template.title.lower()}.")
        minutes = fits
    edits = [Edit(item.id, day, minutes, item.template_key)]
    if occupant:
        edits.append(Edit(occupant.id, item.date, occupant.minutes, occupant.template_key))
    items = _after(week, edits)
    text = f"{item.template.title} moves to {name}."
    if occupant:
        text += f" {occupant.template.title} takes its place on {day_label(item.date)}."
    if minutes != item.minutes:
        text += f" It's limited to {minutes} minutes there."
    if _hard_clash(items) and not _hard_clash(list(week.items)):
        text += " That puts two hard sessions side by side, so expect the second to feel harder."
    elif day.weekday() not in week.usual_days:
        text += " That isn't one of your usual days."
    else:
        text += _neighbour_note(week, items, item, day) or ("" if occupant else " Nothing else changes.")
    return Change("ready", text, tuple(edits), explicit=True)


def ease_day(week: Week, day: date) -> Change:
    """Make that day's session easier: hard becomes easy, anything else gets shorter."""
    if day < week.today:
        return _no("That day has already passed.")
    name = day_label(day)
    sessions = _open_on(week, day)
    if not sessions:
        return _nothing(f"Nothing is planned {_on(name)}, so there's nothing to ease.")
    item = sessions[0]
    title = item.template.title
    if item.template.intensity == "hard":
        easy = TEMPLATES[planner.EASY[item.sport]]
        minutes = min(easy.max_minutes, max(easy.min_minutes, item.minutes))
        return Change("ready", f"{title} becomes {easy.title.lower()} at {minutes} minutes. "
                               "That was a hard session, and it isn't made up later.", (Edit(item.id, day, minutes, easy.key),))
    shorter = max(item.template.min_minutes, planner.round_down(item.minutes * 0.75))
    if item.sport == "strength":
        return Change("ready", f"{title} loses a set per lift and runs {shorter} minutes. Keep the same weights.",
                      (Edit(item.id, day, shorter, item.template_key, fewer_sets=True),))
    if shorter >= item.minutes:
        return _nothing(f"{title} is already as short and easy as it gets.")
    return Change("ready", f"{title} drops from {item.minutes} to {shorter} minutes at the same easy effort.",
                  (Edit(item.id, day, shorter, item.template_key),))


def swap_session(week: Week, session_id: int, template_key: str, minutes: int) -> Change:
    """The athlete asked for a particular session in place of the one planned that day.
    Same sport and same day; the explanation says what it costs."""
    item = next((i for i in week.items if i.id == session_id), None)
    if item is None or not item.open:
        return _no("That session has already happened or isn't in this week.")
    new = TEMPLATES[template_key]
    if new.sport != item.sport:
        return _no(f"{item.template.title} can only become another {planner.SPORT_NAMES[item.sport]} session.")
    if template_key == item.template_key and minutes == item.minutes:
        return _nothing(f"{_sentence(day_label(item.date))} already has exactly that.")
    edits = (Edit(item.id, item.date, minutes, template_key),)
    text = f"{_sentence(day_label(item.date))}'s {item.template.title.lower()} becomes a {new.title.lower()}, {minutes} minutes."
    after = _after(week, edits)
    hard_before = sum(1 for i in week.items if i.template.intensity == "hard")
    hard_after = sum(1 for i in after if i.template.intensity == "hard")
    if _hard_clash(after) and not _hard_clash(list(week.items)):
        text += " That puts two hard sessions side by side, so expect the second to feel harder."
    elif hard_after > hard_before:
        text += f" That makes {hard_after} hard sessions this week instead of {hard_before}."
    return Change("ready", text, edits, explicit=True)


def limit_week(week: Week, minutes: int) -> Change:
    """The athlete has `minutes` in total this week. Easy time goes first, hard sessions last."""
    finished = sum(i.minutes for i in week.items if not i.open and i.date <= week.today)
    open_items = [i for i in week.items if i.open and i.date >= week.today]
    allowed = minutes - finished
    planned = sum(i.minutes for i in open_items)
    if planned <= allowed:
        return _nothing(f"The rest of this week is {planner.hours_label(planned)}, so it already fits.")

    def rank(item: Item) -> tuple[int, int]:
        order = 3 if item.template.intensity == "hard" else 2 if item.template.is_long else 1 if item.sport == "strength" else 0
        return order, -item.date.toordinal()

    ordered = sorted(open_items, key=rank)
    new_minutes = {i.id: i.minutes for i in open_items}
    over = planned - allowed
    for item in ordered:
        if over <= 0:
            break
        needed = -(-over // planner.STEP_MINUTES) * planner.STEP_MINUTES  # up to a whole step
        cut = min(needed, item.minutes - item.template.min_minutes)
        new_minutes[item.id] -= cut
        over -= cut
    dropped: set[int] = set()
    for item in ordered:
        if over <= 0:
            break
        if len(dropped) == len(open_items) - 1:
            break
        dropped.add(item.id)
        over -= new_minutes[item.id]
    if over > 0:
        return _no(f"{planner.hours_label(minutes)} is too short for even one session this week.")
    edits = []
    parts = []
    for item in open_items:
        if item.id in dropped:
            edits.append(Edit(item.id, item.date, item.minutes, item.template_key, dropped=True))
            parts.append(f"{item.template.title.lower()} drops out")
        elif new_minutes[item.id] != item.minutes:
            edits.append(Edit(item.id, item.date, new_minutes[item.id], item.template_key))
            parts.append(f"{item.template.title.lower()} is {new_minutes[item.id]} minutes")
    summary = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    return Change("ready", f"To fit {planner.hours_label(minutes)}, {summary}. None of it is made up later.", tuple(edits))
