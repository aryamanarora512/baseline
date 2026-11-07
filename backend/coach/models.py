"""What the coach proposes, and what became of it. Nothing changes in a plan until
the athlete approves one of these, and every approved change can be undone."""

from django.conf import settings
from django.db import models

from training.models import TrainingPlan


class CoachActionProposal(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        UNDONE = "undone", "Undone"
        EXPIRED = "expired", "The plan changed first"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coach_proposals")
    plan = models.ForeignKey(TrainingPlan, on_delete=models.CASCADE, related_name="proposals")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    # "rules", "manual", or the model that understood the request, e.g. "ollama:qwen3:8b".
    source = models.CharField(max_length=60)
    # What the athlete asked. Conversations aren't kept; this is the one line behind a change.
    request_text = models.CharField(max_length=500, blank=True)
    explanation = models.TextField()
    edits = models.JSONField()  # plan_changes.Edit values, re-validated on approval
    # One entry per session: its fields before and after, for applying and undoing exactly.
    changes = models.JSONField()
    # What the app draws: the week's days, its sessions before and after, and a line per change.
    board = models.JSONField()
    constraint = models.JSONField(null=True, blank=True)  # {"date": ..., "max_minutes": ...}
    previous_constraint = models.JSONField(null=True, blank=True)  # restored on undo
    explicit = models.BooleanField(default=False)  # the athlete named exactly this change
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
