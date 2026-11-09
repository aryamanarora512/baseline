"""A new plan from one sentence, the way the writeup in docs/DECISIONS.md (056) lays it out:

1. Understand: the goals and weekly time (understanding.plan_request, or the model).
2. Inspect the athlete: their saved days, experience, equipment, FTP, lifts, and recent runs.
3. Generate: planner.build, the same deterministic planner as the setup flow.
4. Validate: plan_checks, the same checks as a saved plan.
5. Explain: why each kind of session is there, from the session library and the knowledge
   entries behind it, and what had to give.

Nothing is saved here. The athlete reviews the week in the setup flow and starts it there,
which saves the goals and builds the plan again from scratch, checked again.
"""

from dataclasses import replace

from training import plan_service, plan_templates, planner
from training.models import TrainingSetup

from . import knowledge
from .understanding import Ask

GOAL_LABELS = {("running", "further"): "run further", ("running", "faster"): "run faster", ("cycling", "further"): "ride further",
               ("cycling", "faster"): "ride stronger", ("strength", "stronger"): "get stronger"}
SPORT_NAMES = {"running": "running", "cycling": "riding", "strength": "lifting"}
MAX_REASONS = 3


def _input(user, goals: tuple[planner.Goal, ...], weekly_minutes: int) -> dict:
    """The setup the app saves if they start this plan: their saved answers with the new goals."""
    saved = plan_service.setup_payload(user)
    return {"goals": [{"sport": g.sport, "role": g.role, "kind": g.kind} for g in goals], "experience": saved["experience"],
            "recent_sessions_per_week": saved["recent_sessions_per_week"], "weekly_minutes": weekly_minutes,
            "longest_session_minutes": saved["longest_session_minutes"], "equipment": saved["equipment"], "days": saved["days"]}


def _goals(ask: Ask, current: tuple[planner.Goal, ...]) -> tuple[tuple[planner.Goal, ...], list[str]]:
    """The goals asked for. A sport they already had and didn't mention stays, as maintenance."""
    asked = [planner.Goal(sport, role, kind) for sport, role, kind in ask.goals]
    named = {g.sport for g in asked}
    kept = [planner.Goal(g.sport, "maintain", "") for g in current if g.sport not in named]
    notes = [f"{SPORT_NAMES[g.sport].capitalize()} stays in as maintenance. Say so if you'd rather drop it." for g in kept]
    return tuple(asked + kept), notes


def draft_reply(context, ask: Ask) -> dict:
    from .service import _response  # the coach's reply shape lives there

    user = context.user
    setup = plan_service.planner_setup(user)
    if setup is None or not TrainingSetup.objects.filter(owner=user).exists():
        return _response("I need your training days first. It takes a minute, and then I can build this.", action="build_plan")
    goals, notes = _goals(ask, setup.goals)
    weekly = ask.minutes or setup.weekly_minutes
    candidate = replace(setup, goals=goals, weekly_minutes=weekly)
    preview = plan_service.proposal_for(user, candidate, context.settings, context.today)
    if preview["status"] != "ready":
        return _response(preview["message"] or "That plan doesn't fit, so I haven't suggested it.", action="change_goals")

    keys = [day["session"]["template_key"] for day in preview["days"]]
    # The sessions that matter most for the goal come first: hard ones, then the main sport's.
    order = sorted(dict.fromkeys(keys), key=lambda k: (plan_templates.TEMPLATES[k].intensity != "hard",
                                                       plan_templates.TEMPLATES[k].sport != goals[0].sport))
    reasons, used, unsure = [], [], []
    for key in order:
        template = plan_templates.TEMPLATES[key]
        count = keys.count(key)
        reasons.append({"title": template.title if count == 1 else f"{template.title} × {count}", "reason": template.purpose,
                        "evidence": template.evidence, "concept": template.concepts[0]})
        used += [c for c in template.concepts if knowledge.library().concepts[c].sources and c not in used]
        if template.evidence == "convention" and template.intensity == "hard":
            unsure.append(f"{template.title} is a coaching convention rather than something tested directly.")
    focus = GOAL_LABELS[(goals[0].sport, goals[0].kind)]
    hard = sum(plan_templates.TEMPLATES[k].intensity == "hard" for k in keys)
    reply = (f"Here's a week built to help you {focus}: {len(keys)} sessions, {preview['planned_label']}"
             f"{' with ' + ('one hard session' if hard == 1 else f'{hard} hard sessions') if hard else ''}. "
             "Hard work builds over three weeks, then a lighter one. Nothing changes until you start it.")
    tradeoffs = [*notes, *preview["notes"], *unsure, *[a for a in preview["assumptions"] if "assumption" in a or "10%" in a]]
    draft = {"input": _input(user, goals, weekly), "proposal": preview, "reasons": reasons[:MAX_REASONS], "tradeoffs": tradeoffs}
    return _response(reply, action="review_plan", draft=draft, used=used[:4])
