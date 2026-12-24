"""A coach message: understand it, work out any change, and hold it for approval.

Understanding and scheduling stay apart. A provider says what the athlete wants;
plan_changes decides what that does to the week; nothing is written until the athlete
approves, and approving checks everything again.
"""

import re
import threading
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from training import plan_changes, plan_service, plan_templates, planner
from accounts.models import Profile
from training.models import PlannedSession, ScheduleConstraint, TrainingPlan, TrainingSetup
from training.plan_changes import Change, ChangeRejected, Edit

from . import conversation, design, dialogue, knowledge, providers, retrieval, understanding
from .context import CoachContext
from .models import CoachActionProposal
from .understanding import Ask

UNDO_WINDOW = timedelta(days=7)
SHORT_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
CHANGE_ACTIONS = {"block_day", "limit_day", "limit_week", "move", "ease"}
MAX_TEXT = 500
MAX_CONTEXT = 240
INTENSITY_RANK = {"easy": 0, "moderate": 1, "hard": 2}


class ProposalClosed(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _response(reply: str, *, proposal=None, suggestions=(), action=None, source="rules", model_available=None, safety=False, used=(),
              draft=None, report=None, workout=None, routine=None, topic=None) -> dict:
    return {"reply": reply, "proposal": proposal_payload(proposal) if proposal else None, "suggestions": list(suggestions),
            "action": action, "source": source, "model_available": model_available, "safety": safety,
            "sources": knowledge.citations(used), "draft": draft, "report": report, "workout": workout, "routine": routine,
            "topic": topic}


# Status ---------------------------------------------------------------------------

def status(user) -> dict:
    """What the coach can do right now. Loads the model in the background so the first
    question isn't the slow one."""
    provider = providers.current_provider()
    available = provider.available()
    if available and provider.uses_model:
        threading.Thread(target=provider.warm_up, daemon=True).start()
    context = CoachContext(user)
    return {"provider": provider.name if available else "rules", "model_available": available if provider.uses_model else False,
            "has_plan": context.plan is not None, "suggestions": _starters(context)}


def _starters(context: CoachContext) -> list[str]:
    if not context.plan:
        return []
    upcoming = [i for i in context.items if i.open and i.date > context.today]
    if not upcoming:
        return ["What's next?", "How am I doing?", "Design a workout"]
    first = upcoming[0]
    name = _relative_day(first.date, context.today)
    return ["How am I doing?", "Design a workout", f"I can't train {name}", f"Make {name} easier"]


def _relative_day(day: date, today: date) -> str:
    offset = (day - today).days
    return "today" if offset == 0 else "tomorrow" if offset == 1 else plan_changes.day_label(day)


# A message ------------------------------------------------------------------------

def handle_message(user, text: str, *, provider=None, today: date | None = None, note: str = "",
                   history: list[dialogue.Turn] = ()) -> dict:
    """Interpret first, then choose what to do. A message that asks for judgment or weighs
    goals is talked through by the model (coach/dialogue.py) with the conversation so far.
    A plain command ("I can't train Tuesday") still goes straight to the rules and a proposal."""
    text = text.strip()[:MAX_TEXT]
    history = list(history)[-dialogue.MAX_HISTORY:]
    # Symptoms come first and never depend on a model.
    safety = understanding.safety_reply(text)
    if safety:
        return _response(safety[0], suggestions=safety[1], safety=True)

    context = CoachContext(user, today)
    context.note = note[:MAX_CONTEXT]
    provider = provider or providers.current_provider()
    talker = _talker(provider)
    # Mid-conversation, a message the rules can't place ("I squat 100 kg for 5") is an answer
    # to the coach, so it's talked through without first asking the model what it is.
    conversational = understanding.is_conversational(text) or (
        bool(history) and understanding.interpret(text, context.today, context.items).action in providers.UNSURE)
    talked = False
    if conversational and talker:
        out, talked = _talk(context, text, history, talker, provider), True
        if out:
            return out

    model_available = True if provider.uses_model else None
    try:
        ask = provider.decide(text, context)
    except providers.ModelUnavailable:
        ask, model_available = providers.RulesProvider().decide(text, context), False
    if ask.action == "invalid":  # it asked for something unusable: nothing from it is used
        ask = providers.RulesProvider().decide(text, context)
    source = ask.decided_by or provider.name

    if talker and not talked and model_available is not False and _worth_talking(ask, text):
        out = _talk(context, text, history, talker, provider)
        if out:
            return out
    if conversational and ask.action in CHANGE_ACTIONS:
        # Without the model, a message like "I don't want to miss tomorrow" must not become a
        # proposal to move tomorrow. Say so, and offer the plain commands that do work.
        return {**_response(NEED_MODEL, suggestions=_starters(context)), "source": "rules", "model_available": False,
                "topic": "conversation"}
    if ask.action == "design" and not understanding.asks_for_plan(text):
        out = _plan_offer(ask)
    else:
        out = _act(context, ask, text, source)
    out["source"], out["model_available"] = source, model_available
    out["topic"] = out.get("topic") or ask.action
    return out


NEED_MODEL = ("I need my language model to talk that through properly, and it isn't running right now. "
              "I can still change a session, show what's next, or report how you're doing.")
# Rule outcomes that are really conversation: when the model is running, it answers these.
TALK_ACTIONS = {"triathlon", "readiness", "improve", "change_goals", "unsupported", "clarify", "general", "invalid"}
DEFINITION = re.compile(r"^(what is|what's|what are|what does|whats|explain|define|how does|how do .+ work|why (do|does|is|are))\b")


def _talker(provider):
    """The model that writes replies, when this provider has one."""
    if isinstance(provider, providers.OllamaProvider):
        return provider
    return getattr(provider, "model", None) if provider.uses_model else None


def _worth_talking(ask: Ask, text: str) -> bool:
    if ask.action in TALK_ACTIONS:
        return True
    if ask.action == "knowledge":
        return not DEFINITION.search(text.strip().lower())
    if ask.action == "design":
        return not understanding.asks_for_plan(text)
    return ask.action in ("chat", "none") and not ask.reply


def _talk(context: CoachContext, text: str, history: list[dialogue.Turn], talker, provider) -> dict | None:
    """The model's reply, checked (coach/dialogue.py). None when it can't be used, so the rules answer."""
    profile = Profile.for_user(context.user)
    facts = dialogue.athlete_facts(context) + dialogue.conversation_facts(
        text, history, miles=profile.distance_unit == "mi", saved_ftp=context.read_metric("ftp").get("ftp_watts"),
        weight_unit=profile.weight_unit, user=context.user, today=context.today)
    material = retrieval.gather(text, history)
    try:
        reply = dialogue.respond(talker, facts=facts, history=history, text=text, material=material)
    except providers.ModelUnavailable:
        return None
    if reply is None:
        return None
    out = _response(reply.text, source=reply.read_by, model_available=True, topic="conversation")
    out["sources"] = retrieval.citations(reply.sources, material)
    if reply.action == "change_schedule" and context.plan is not None:
        # The model only says a change is wanted. The rules work out which one, and it's
        # checked and held for approval like any other.
        try:
            ask = provider.decide(text, context)
        except providers.ModelUnavailable:
            ask = providers.RulesProvider().decide(text, context)
        if ask.action in CHANGE_ACTIONS:
            change = _change(context, ask, text, reply.read_by)
            out["proposal"] = change["proposal"]
            if change["proposal"] is None:
                out["reply"] = f"{reply.text} {change['reply']}"
    elif reply.action == "build_plan":
        ask = understanding.plan_request(understanding._clean(text), [])
        if ask and understanding.asks_for_plan(text) and TrainingSetup.objects.filter(owner=context.user).exists():
            draft = design.draft_reply(context, ask)
            out["draft"], out["action"] = draft["draft"], draft["action"]
        else:
            out["action"] = "build_plan" if context.plan is None else "change_goals"
    return out


def _plan_offer(ask: Ask) -> dict:
    """Naming a goal doesn't build a plan: offer to, in words the plan rules understand."""
    wanted = [design.GOAL_LABELS[(sport, kind)] for sport, role, kind in ask.goals if role != "maintain" and (sport, kind) in design.GOAL_LABELS]
    kept = [f"keep {design.SPORT_NAMES[sport]}" for sport, role, _ in ask.goals if role == "maintain"]
    offer = "Build me a plan to " + " and ".join(wanted + kept) if wanted else "Build me a new plan"
    return _response("I can build a week around that whenever you want. Nothing changes until you start it.",
                     suggestions=(offer,), topic="design_offer")


def _act(context: CoachContext, ask: Ask, text: str, source: str) -> dict:
    if ask.action == "knowledge":
        mine = context.personal_line(ask.used[0], text) if ask.used else None
        return _response(f"{ask.reply} {mine}" if mine else ask.reply, used=ask.used)
    if ask.action == "design":
        return {**design.draft_reply(context, ask), "topic": "design"}
    if ask.action in CONVERSATION:
        return _conversation(context, ask, text, source)
    if ask.action in CHANGE_ACTIONS or ask.action in ("today", "next", "explain"):
        if context.plan is None:
            return _response("You don't have a plan yet. It takes a minute to build one.", action="build_plan")
    if ask.action in CHANGE_ACTIONS:
        return _change(context, ask, text, source)
    if ask.action == "today":
        return _response(_today_answer(context))
    if ask.action == "next":
        return _response(_next_answer(context))
    if ask.action == "explain":
        answer, session = _explain_answer(context, ask)
        return _response(answer, workout=session, topic="explain")
    if ask.action == "metric_ftp":
        record = context.read_metric("ftp")
        return _response(f"Your FTP is {record['ftp_watts']} W." if record.get("ftp_watts") else "You haven't set an FTP yet. You can in Profile.")
    if ask.action == "change_goals":
        return _response(ask.reply or "A new goal means a new plan.", action="change_goals")
    if ask.action == "unsupported":
        return _response(ask.reply or "That's not something I can do yet.", suggestions=_starters(context))
    if ask.action in ("none", "invalid") and not ask.reply:
        return _response(FALLBACK, suggestions=_starters(context))
    return _response(ask.reply or FALLBACK, suggestions=ask.suggestions or _starters(context))


FALLBACK = "I didn't quite follow that one. I can help with your week, how you're doing, a workout, or a training question."
CONVERSATION = {"readiness", "progress", "workout", "recovery", "recent", "improve", "triathlon", "more", "metric_hours"}


def _conversation(context: CoachContext, ask: Ask, text: str, source: str) -> dict:
    """A reply in words and cards. If it suggests a change to the week, that change is
    checked and held for approval exactly like one the athlete asked for directly."""
    if ask.action == "readiness" and context.plan is None:
        return _response("You don't have a plan yet, so there's nothing to change. Once you do, I can fit things like this around it.",
                         action="build_plan", topic="readiness")
    if ask.action == "readiness":
        reply = conversation.readiness(context, ask)
    elif ask.action == "progress":
        reply = conversation.progress(context, ask)
    elif ask.action == "workout":
        reply = conversation.workout(context, ask)
    elif ask.action == "recovery":
        reply = conversation.recovery(context)
    elif ask.action in ("recent", "metric_hours"):
        reply = conversation.recent(context, ask if ask.action == "recent" else Ask("recent", period="month"))
    elif ask.action == "improve":
        reply = conversation.improve(context, ask)
    elif ask.action == "triathlon":
        reply = conversation.triathlon(context, text)
    else:
        reply = conversation.more(context)
    proposal = None
    if reply.change is not None and reply.change.status == "ready" and context.plan is not None:
        week = context.week_for(reply.change_day)
        try:
            plan_changes.validate(week, reply.change)
            proposal = _save_proposal(context, week, reply.change, text, source)
        except ChangeRejected as rejected:
            reply.text += f" I can't change it from here, though: {rejected.reason[:1].lower() + rejected.reason[1:]}"
    topic = "metric_hours" if ask.action == "metric_hours" else ask.action
    return _response(reply.text, proposal=proposal, suggestions=reply.suggestions, used=reply.used, report=reply.report,
                     workout=reply.workout, routine=reply.routine, action=reply.action, topic=topic)


def _change(context: CoachContext, ask: Ask, text: str, source: str) -> dict:
    day = ask.day or ask.to_day or context.today
    if ask.action == "limit_week":
        day = context.today
    if day > context.plan.end_date:
        return _response("That's past the end of this plan, so there's nothing to change yet.")
    week = context.week_for(day)
    if ask.action == "block_day":
        change = plan_changes.block_day(week, ask.day, ask.keep_sports)
    elif ask.action == "limit_day":
        change = plan_changes.limit_day(week, ask.day, ask.minutes, ask.keep_sports)
    elif ask.action == "ease":
        change = plan_changes.ease_day(week, ask.day)
    elif ask.action == "limit_week":
        change = plan_changes.limit_week(week, ask.minutes)
    else:
        change = plan_changes.move_session(week, ask.session_id, ask.to_day, ask.keep_sports)
    if change.status != "ready":
        return _response(change.explanation)
    try:
        plan_changes.validate(week, change)
    except ChangeRejected as rejected:
        return _response(rejected.reason)
    proposal = _save_proposal(context, week, change, text, source)
    return _response(change.explanation, proposal=proposal)


def propose_move(user, session: PlannedSession, day: date) -> dict:
    """Dragging a session in the plan. The same engine, the same approval."""
    context = CoachContext(user, also_day=session.date)
    if context.plan is None:
        return _response("You don't have a plan yet.", action="build_plan")
    week = context.week_for(session.date)
    change = plan_changes.move_session(week, session.id, day)
    if change.status != "ready":
        return _response(change.explanation, source="manual")
    try:
        plan_changes.validate(week, change)
    except ChangeRejected as rejected:
        return _response(rejected.reason, source="manual")
    return _response(change.explanation, proposal=_save_proposal(context, week, change, "", "manual"), source="manual")


# Answers from real data -----------------------------------------------------------

def _describe(context: CoachContext, row_id: int) -> str:
    payload = context.payloads[row_id]
    return f"{payload['title']}, {payload['duration']}"


def _today_answer(context: CoachContext) -> str:
    todays = [i for i in context.items if i.date == context.today]
    if todays:
        item = todays[0]
        state = context.states[item.id]
        if state == "completed":
            return f"{_describe(context, item.id)}, and it's done."
        payload = context.payloads[item.id]
        return f"{_describe(context, item.id)}. {payload['headline'] or payload['purpose']}"
    return f"Today's a rest day. {_next_answer(context)}"


def _next_answer(context: CoachContext) -> str:
    coming = [i for i in context.items if i.open and i.date > context.today]
    if not coming:
        return "Nothing else is planned in the next two weeks."
    item = coming[0]
    return f"Next is {_describe(context, item.id)}, {_relative_day(item.date, context.today)}."


def _explain_answer(context: CoachContext, ask: Ask) -> tuple[str, dict | None]:
    """The session they mean, what it's for, and the one thing to aim for, with the session itself to look at."""
    item = next((i for i in context.items if i.id == ask.session_id), None) or understanding.resolve_session(
        context.items, ask.session_hint, ask.day, context.today)
    if item is None:
        item = next((i for i in context.items if i.open), None)
    if item is None:
        return "Nothing is coming up to explain.", None
    template = plan_templates.TEMPLATES[item.template_key]
    payload = context.payloads[item.id]
    day = conversation.when(item.date, context.today)
    text = f"{day[:1].upper() + day[1:]}'s {template.title.lower()} is {payload['duration']}. {template.purpose}"
    if payload["headline"]:
        text += f" The thing to aim for: {payload['headline'][:1].lower() + payload['headline'][1:]}."
    return text, payload


# Saving a proposal ----------------------------------------------------------------

def _snapshot(row: PlannedSession) -> dict:
    return {"date": row.date.isoformat(), "time_of_day": row.time_of_day, "template_key": row.template_key, "title": row.title,
            "focus": row.focus, "intensity": row.intensity, "minutes": row.minutes, "structure": row.structure,
            "status": row.status, "change_note": row.change_note}


def _edited_values(context: CoachContext, row: PlannedSession, edit: Edit, usual_times: dict[int, str]) -> tuple[dict, str, str]:
    """The session's fields after an edit, the kind of change, and its one-line detail."""
    values = _snapshot(row)
    if edit.dropped:
        values.update(status=PlannedSession.Status.SKIPPED, change_note="Dropped this week")
        return values, "dropped", "Drops out this week"
    template = plan_templates.TEMPLATES[edit.template_key]
    sets = (row.structure.get("exercises") or [{}])[0].get("sets", 2)
    if edit.fewer_sets:
        sets = max(1, sets - 1)
    equipment = context.plan.inputs.get("equipment", "full_gym")
    values.update(template_key=template.key, title=template.title, focus=template.focus, intensity=template.intensity,
                  minutes=edit.minutes, structure=plan_templates.structure(template, edit.minutes, equipment=equipment, sets=sets,
                                                                           step=row.structure.get("step")))
    notes, details, kind = [], [], "shortened"
    if edit.date != row.date:
        values.update(date=edit.date.isoformat(), time_of_day=usual_times.get(edit.date.weekday(), row.time_of_day))
        notes.append(f"Moved from {planner.WEEKDAYS[row.date.weekday()]}")
        details.append(f"{SHORT_DAYS[row.date.weekday()]} → {SHORT_DAYS[edit.date.weekday()]}")
        kind = "moved"
    if edit.template_key != row.template_key:
        notes.append(f"was {row.title}")
        details.append(f"Now {template.title.lower()}")
        easier = INTENSITY_RANK[template.intensity] < INTENSITY_RANK[row.intensity] or (template.intensity == row.intensity and edit.minutes < row.minutes)
        kind = "eased" if easier else "swapped"
    elif edit.minutes != row.minutes:
        notes.append(f"was {row.minutes} min")
        details.append(f"{row.minutes} → {edit.minutes} min")
        if kind != "moved":
            kind = "shortened"
    elif edit.fewer_sets:
        details.append("One set fewer per lift")
        kind = "eased"
    note = ", ".join(notes)
    values["change_note"] = (note[0].upper() + note[1:])[:60] if note else "One set fewer"
    return values, kind, ", ".join(details)


def _board_session(payload: dict, values: dict | None = None) -> dict:
    values = values or {}
    minutes = values.get("minutes", payload["minutes"])
    return {"id": payload["id"], "date": values.get("date", payload["date"]), "sport": payload["sport"],
            "title": values.get("title", payload["title"]), "minutes": minutes, "duration": planner.hours_label(minutes),
            "intensity": values.get("intensity", payload["intensity"]), "state": payload["state"]}


def _save_proposal(context: CoachContext, week: plan_changes.Week, change: Change, text: str, source: str) -> CoachActionProposal:
    rows = {r.id: r for r in context.rows}
    usual_times = {a.weekday: a.time_of_day for a in context.user.availability.all()}
    changes, lines, values_by_id = [], [], {}
    for edit in change.edits:
        row = rows[edit.session_id]
        values, kind, detail = _edited_values(context, row, edit, usual_times)
        values_by_id[row.id] = values
        changes.append({"session_id": row.id, "kind": kind, "before": _snapshot(row), "after": values})
        lines.append({"session_id": row.id, "kind": kind, "title": row.title, "detail": detail})
    in_week = [r for r in context.rows if week.start <= r.date <= week.start + timedelta(days=6) and r.status != PlannedSession.Status.SKIPPED]
    before = [_board_session(context.payloads[r.id]) for r in in_week]
    after = [_board_session(context.payloads[r.id], values_by_id.get(r.id)) for r in in_week
             if values_by_id.get(r.id, {}).get("status") != PlannedSession.Status.SKIPPED]
    constraint_day, constraint_limit = change.constraint if change.constraint else (None, None)
    days = []
    for offset in range(7):
        day = week.start + timedelta(days=offset)
        days.append({"date": day.isoformat(), "letter": planner.WEEKDAYS[day.weekday()][0], "number": day.day,
                     "is_today": day == context.today,
                     "blocked": day in week.blocked or (day == constraint_day and constraint_limit is None)})
    open_ids = {i.id for i in week.items if i.open}
    board = {"days": days, "before": before, "after": after, "changes": lines,
             "unchanged": len(open_ids - set(values_by_id)),
             "before_label": planner.hours_label(sum(b["minutes"] for b in before)),
             "after_label": planner.hours_label(sum(a["minutes"] for a in after))}
    return CoachActionProposal.objects.create(
        owner=context.user, plan=context.plan, source=source, request_text=text[:MAX_TEXT], explanation=change.explanation,
        edits=[{"session_id": e.session_id, "date": e.date.isoformat(), "minutes": e.minutes, "template_key": e.template_key,
                "dropped": e.dropped, "fewer_sets": e.fewer_sets} for e in change.edits],
        changes=changes, board=board, explicit=change.explicit,
        constraint={"date": constraint_day.isoformat(), "max_minutes": constraint_limit} if constraint_day else None)


def proposal_payload(proposal: CoachActionProposal) -> dict:
    return {"id": proposal.id, "status": proposal.status, "explanation": proposal.explanation, "request": proposal.request_text,
            "source": proposal.source, **proposal.board}


# Approving and undoing ------------------------------------------------------------

def _apply(row: PlannedSession, values: dict) -> None:
    for field, value in values.items():
        setattr(row, field, date.fromisoformat(value) if field == "date" else value)
    row.save()


def _locked_rows(proposal: CoachActionProposal) -> dict[int, PlannedSession]:
    ids = [c["session_id"] for c in proposal.changes]
    return {r.id: r for r in PlannedSession.objects.select_for_update().filter(pk__in=ids, owner=proposal.owner)}


def _matches(rows: dict[int, PlannedSession], proposal: CoachActionProposal, side: str) -> bool:
    return all(c["session_id"] in rows and _snapshot(rows[c["session_id"]]) == c[side] for c in proposal.changes)


@transaction.atomic
def approve(user, proposal_id: int) -> CoachActionProposal:
    """The only way a coach change reaches a plan: the athlete's tap, with everything
    checked again in case the plan changed since it was proposed."""
    proposal = CoachActionProposal.objects.select_for_update().filter(owner=user, pk=proposal_id).first()
    if proposal is None:
        raise CoachActionProposal.DoesNotExist
    if proposal.status != CoachActionProposal.Status.PENDING:
        raise ProposalClosed("This change has already been decided.")
    rows = _locked_rows(proposal)
    stale = proposal.plan.status != TrainingPlan.Status.ACTIVE or not _matches(rows, proposal, "before")
    if not stale:
        context = CoachContext(user)
        week = context.week_for(date.fromisoformat(proposal.board["days"][0]["date"]))
        change = Change("ready", proposal.explanation, tuple(Edit(e["session_id"], date.fromisoformat(e["date"]), e["minutes"], e["template_key"],
                                                                  e["dropped"], e["fewer_sets"]) for e in proposal.edits),
                        explicit=proposal.explicit)
        try:
            plan_changes.validate(week, change)
        except ChangeRejected:
            stale = True
    if stale:
        proposal.status, proposal.decided_at = CoachActionProposal.Status.EXPIRED, timezone.now()
        proposal.save(update_fields=["status", "decided_at"])
        return proposal
    for entry in proposal.changes:
        _apply(rows[entry["session_id"]], entry["after"])
    if proposal.constraint:
        day = date.fromisoformat(proposal.constraint["date"])
        existing = ScheduleConstraint.objects.filter(owner=user, date=day).first()
        proposal.previous_constraint = {"max_minutes": existing.max_minutes} if existing else None
        ScheduleConstraint.objects.update_or_create(owner=user, date=day, defaults={"max_minutes": proposal.constraint["max_minutes"]})
    proposal.status, proposal.decided_at = CoachActionProposal.Status.APPROVED, timezone.now()
    proposal.save(update_fields=["status", "decided_at", "previous_constraint"])
    return proposal


def decline(user, proposal_id: int) -> CoachActionProposal:
    proposal = CoachActionProposal.objects.get(owner=user, pk=proposal_id)
    if proposal.status == CoachActionProposal.Status.PENDING:
        proposal.status, proposal.decided_at = CoachActionProposal.Status.DECLINED, timezone.now()
        proposal.save(update_fields=["status", "decided_at"])
    return proposal


@transaction.atomic
def undo(user, proposal_id: int) -> CoachActionProposal:
    proposal = CoachActionProposal.objects.select_for_update().filter(owner=user, pk=proposal_id).first()
    if proposal is None:
        raise CoachActionProposal.DoesNotExist
    if proposal.status != CoachActionProposal.Status.APPROVED:
        raise ProposalClosed("Only an approved change can be undone.")
    if proposal.plan.status != TrainingPlan.Status.ACTIVE:
        raise ProposalClosed("That plan has been replaced, so this change can't be undone.")
    rows = _locked_rows(proposal)
    if not _matches(rows, proposal, "after"):
        raise ProposalClosed("Those sessions have changed since, so this can't be undone.")
    for entry in proposal.changes:
        _apply(rows[entry["session_id"]], entry["before"])
    if proposal.constraint:
        day = date.fromisoformat(proposal.constraint["date"])
        if proposal.previous_constraint:
            ScheduleConstraint.objects.filter(owner=user, date=day).update(max_minutes=proposal.previous_constraint["max_minutes"])
        else:
            ScheduleConstraint.objects.filter(owner=user, date=day).delete()
    proposal.status = CoachActionProposal.Status.UNDONE
    proposal.save(update_fields=["status"])
    return proposal


def last_change(user) -> dict | None:
    """The latest approved change, if it can still be undone, for the Plan screen."""
    since = timezone.now() - UNDO_WINDOW
    proposal = CoachActionProposal.objects.filter(owner=user, status=CoachActionProposal.Status.APPROVED, decided_at__gte=since,
                                                  plan__status=TrainingPlan.Status.ACTIVE).first()
    if proposal is None:
        return None
    rows = {r.id: r for r in PlannedSession.objects.filter(pk__in=[c["session_id"] for c in proposal.changes], owner=user)}
    if not _matches(rows, proposal, "after"):
        return None
    return {"id": proposal.id, "explanation": proposal.explanation}
