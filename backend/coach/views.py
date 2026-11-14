"""The coach's API. Every call works only on the signed-in athlete's own rows."""

from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from training.models import PlannedSession

from . import service
from .models import CoachActionProposal


class CoachStatusView(APIView):
    def get(self, request):
        return Response(service.status(request.user))


class MessageInput(serializers.Serializer):
    text = serializers.CharField(max_length=service.MAX_TEXT, trim_whitespace=True)
    # What the athlete tapped to open the coach, such as an insight on Today.
    context = serializers.CharField(max_length=service.MAX_CONTEXT, required=False, allow_blank=True, default="")


class CoachMessageView(APIView):
    throttle_scope = "coach"

    def post(self, request):
        serializer = MessageInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(service.handle_message(request.user, serializer.validated_data["text"], note=serializer.validated_data["context"]))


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
