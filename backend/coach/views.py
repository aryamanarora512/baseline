"""The coach's API. Every call works only on the signed-in athlete's own rows."""

import threading
from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from training import plan_templates
from training.models import PlannedSession, TrainingSetup
from training.views import settings_for
from training.views_coach import _today

from . import dialogue, onboarding, service
from .models import CoachActionProposal


class CoachStatusView(APIView):
    def get(self, request):
        return Response(service.status(request.user))


class TurnInput(serializers.Serializer):
    role = serializers.ChoiceField(choices=["athlete", "coach"])
    text = serializers.CharField(max_length=dialogue.MAX_TURN * 2, trim_whitespace=True)


class MessageInput(serializers.Serializer):
    text = serializers.CharField(max_length=service.MAX_TEXT, trim_whitespace=True)
    # What the athlete tapped to open the coach, such as an insight on Today.
    context = serializers.CharField(max_length=service.MAX_CONTEXT, required=False, allow_blank=True, default="")
    # The conversation so far, oldest first. It comes from the app with each message and is
    # never stored: the server keeps no transcript.
    history = serializers.ListField(child=TurnInput(), required=False, default=list, max_length=dialogue.MAX_HISTORY * 2)


def turns(items) -> list[dialogue.Turn]:
    return [dialogue.Turn(t["role"], t["text"][:dialogue.MAX_TURN]) for t in items][-dialogue.MAX_HISTORY:]


class CoachMessageView(APIView):
    throttle_scope = "coach"

    def post(self, request):
        serializer = MessageInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return Response(service.handle_message(request.user, data["text"], note=data["context"], history=turns(data["history"])))


class MoveInput(serializers.Serializer):
    session_id = serializers.IntegerField()
    date = serializers.DateField()


class CoachMoveView(APIView):
    """Dragging a session on the Plan screen. It's proposed and approved like anything else."""

    def post(self, request):
        serializer = MoveInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = get_object_or_404(PlannedSession, pk=serializer.validated_data["session_id"], owner=request.user)
        day: date = serializer.validated_data["date"]
        return Response(service.propose_move(request.user, session, day))


class ProposalActionView(APIView):
    action_name = ""

    def post(self, request, pk):
        get_object_or_404(CoachActionProposal, pk=pk, owner=request.user)
        try:
            proposal = getattr(service, self.action_name)(request.user, pk)
        except service.ProposalClosed as closed:
            return Response({"detail": closed.message}, status=status.HTTP_409_CONFLICT)
        if proposal.status == CoachActionProposal.Status.EXPIRED:
            return Response({"detail": "Your plan changed after this was proposed, so nothing was changed. Ask again."},
                            status=status.HTTP_409_CONFLICT)
        return Response(service.proposal_payload(proposal))


# Onboarding: the first conversation. None of these save anything, and the open answer is
# read once and dropped. The app saves what the athlete confirms through /api/profile/ and
# /api/training-setup/, with the same checks as the setup forms.

class OnboardingScriptView(APIView):
    """The questions, in order. Loads the model in the background so reading the open answer
    isn't the slow part."""

    def get(self, request):
        model = onboarding.model()
        available = model is not None and model.available()
        if available:
            threading.Thread(target=model.warm_up, daemon=True).start()
        return Response(onboarding.script(available))


class OnboardingAnswerInput(serializers.Serializer):
    key = serializers.ChoiceField(choices=onboarding.ANSWER_KEYS)
    text = serializers.CharField(max_length=200, trim_whitespace=True)
    # The days already chosen, so "an hour a day" can become a weekly time.
    days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), required=False, max_length=7)


class OnboardingAnswerView(APIView):
    """A typed answer to one of the questions, read by rules."""
    throttle_scope = "coach"

    def post(self, request):
        serializer = OnboardingAnswerInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        today = _today(settings_for(request.user))
        return Response(onboarding.read_answer(data["key"], data["text"], today, data.get("days")))


class OnboardingAnswers(serializers.Serializer):
    name = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    age = serializers.IntegerField(min_value=onboarding.MIN_AGE, max_value=onboarding.MAX_AGE, required=False, allow_null=True, default=None)
    sports = serializers.ListField(child=serializers.ChoiceField(choices=plan_templates.PLANNABLE_SPORTS), min_length=1,
                                   max_length=len(plan_templates.PLANNABLE_SPORTS))
    experience = serializers.ChoiceField(choices=TrainingSetup.Experience.choices)
    recent_sessions_per_week = serializers.IntegerField(min_value=0, max_value=21, required=False, allow_null=True, default=None)
    weekly_minutes = serializers.IntegerField(min_value=30, max_value=1500)
    days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), min_length=1, max_length=7)
    equipment = serializers.ChoiceField(choices=TrainingSetup.Equipment.choices, required=False, allow_blank=True, default="")


class OnboardingInterpretInput(serializers.Serializer):
    answers = OnboardingAnswers()
    text = serializers.CharField(max_length=onboarding.MAX_OPEN_TEXT, required=False, allow_blank=True, trim_whitespace=True, default="")
    # The athlete's answer to "which matters most?", as "sport:kind", or "both".
    main_goal = serializers.CharField(max_length=24, required=False, allow_blank=True, default="")
    # The conversation since the open question, oldest first. Never stored.
    history = serializers.ListField(child=TurnInput(), required=False, default=list, max_length=dialogue.MAX_HISTORY * 2)


class OnboardingInterpretView(APIView):
    """What the answers and the open answer come to: a setup to check, never a saved one."""
    throttle_scope = "coach"

    def post(self, request):
        serializer = OnboardingInterpretInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        today = _today(settings_for(request.user))
        return Response(onboarding.interpret(data["answers"], data["text"], today, model=onboarding.model(),
                                             main_goal=data["main_goal"] or None, history=turns(data["history"])))
