"""Recompute every stored ride summary from its recorded samples.

Run after changing a calculation in training/ride_analysis.py (and bumping
CALCULATION_VERSION), so stored summaries match the current definitions:

    python manage.py recompute_ride_summaries
"""

from django.core.management.base import BaseCommand

from training import ride_analysis
from training.models import ActivityStream


class Command(BaseCommand):
    help = "Recompute stored ride summaries from recorded samples."

    def handle(self, *args, **options):
        updated = 0
        for stream in ActivityStream.objects.select_related("activity").iterator():
            activity = stream.activity
            summary = ride_analysis.summarise(stream.offsets, stream.power, stream.heart_rate, stream.cadence)
            if summary != activity.analysis_summary:
                activity.analysis_summary = summary
                activity.save(update_fields=["analysis_summary", "updated_at"])
                updated += 1
        self.stdout.write(f"Updated {updated} summaries to {ride_analysis.CALCULATION_VERSION}.")
