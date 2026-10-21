import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from accounts.models import Profile, User
from training.models import Activity, ImportedFile


class SyntheticDataCommandTests(TestCase):
    def test_synthetic_activities_are_labeled_idempotent_and_removable(self):
        user = User.objects.create_user(email="athlete@example.com", password="quiet-harbour-71")
        Profile.objects.create(user=user)
        with tempfile.TemporaryDirectory() as folder:
            call_command("make_fit_fixtures", out=folder, weeks=2, stdout=StringIO())
            call_command("load_synthetic_activities", email="Athlete@Example.com", folder=folder, stdout=StringIO())
            first = Activity.objects.count()
            call_command("load_synthetic_activities", email="athlete@example.com", folder=folder, stdout=StringIO())

        self.assertGreater(first, 0)
        self.assertEqual(Activity.objects.count(), first)  # second run adds nothing
        self.assertTrue(all(a.name.startswith("Synthetic ") for a in Activity.objects.all()))
        self.assertTrue(all("Invented test data" in a.notes for a in Activity.objects.all()))

        call_command("load_synthetic_activities", email="athlete@example.com", remove=True, stdout=StringIO())
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(ImportedFile.objects.exists())
