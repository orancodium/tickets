from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Incident


class IncidentModelTestCase(TestCase):
    def setUp(self):
        self.incident = Incident.objects.create(
            title="Database outage",
            description="Primary database is unreachable",
            public=True,
            resolved=False
        )

    def test_incident_creation(self):
        self.assertEqual(self.incident.title, "Database outage")
        self.assertEqual(self.incident.description, "Primary database is unreachable")
        self.assertTrue(self.incident.public)
        self.assertFalse(self.incident.resolved)
        self.assertIsNotNone(self.incident.created_at)
        self.assertIsNotNone(self.incident.updated_at)

    def test_incident_str_method(self):
        self.assertEqual(str(self.incident), "Database outage")

    def test_incident_default_values(self):
        incident = Incident.objects.create(
            title="Test Incident",
            description="Test Description"
        )
        self.assertFalse(incident.public)
        self.assertFalse(incident.resolved)

    def test_incident_timestamps(self):
        created_time = self.incident.created_at
        self.assertIsNotNone(created_time)

        # Update incident and verify updated_at changes
        self.incident.description = "Updated description"
        self.incident.save()
        self.incident.refresh_from_db()

        self.assertGreater(self.incident.updated_at, created_time)

    def test_incident_public_flag(self):
        private_incident = Incident.objects.create(
            title="Internal Issue",
            description="Private incident",
            public=False
        )
        self.assertFalse(private_incident.public)

    def test_incident_resolved_flag(self):
        self.assertFalse(self.incident.resolved)
        self.incident.resolved = True
        self.incident.save()
        self.incident.refresh_from_db()
        self.assertTrue(self.incident.resolved)


class IncidentListViewTestCase(TestCase):
    def setUp(self):
        # Create various incidents for testing
        self.public_unresolved = Incident.objects.create(
            title="Public Unresolved",
            description="This is public and unresolved",
            public=True,
            resolved=False
        )
        self.public_resolved = Incident.objects.create(
            title="Public Resolved",
            description="This is public and resolved",
            public=True,
            resolved=True
        )
        self.private_unresolved = Incident.objects.create(
            title="Private Unresolved",
            description="This is private and unresolved",
            public=False,
            resolved=False
        )
        self.private_resolved = Incident.objects.create(
            title="Private Resolved",
            description="This is private and resolved",
            public=False,
            resolved=True
        )

    def test_incident_list_view_status_code(self):
        url = reverse("incident-list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_incident_list_view_shows_only_public(self):
        url = reverse("incident-list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        # Should show public incidents
        self.assertContains(response, "Public Unresolved")
        self.assertContains(response, "Public Resolved")

        # Should not show private incidents
        self.assertNotContains(response, "Private Unresolved")
        self.assertNotContains(response, "Private Resolved")

    def test_incident_list_view_context_existing_incidents(self):
        url = reverse("incident-list")
        response = self.client.get(url)

        # Should have existing_incidents as True (public unresolved exists)
        self.assertTrue(response.context["existing_incidents"])

    def test_incident_list_view_no_existing_incidents(self):
        # Delete all public unresolved incidents
        Incident.objects.filter(public=True, resolved=False).delete()

        url = reverse("incident-list")
        response = self.client.get(url)

        # Should have existing_incidents as False
        self.assertFalse(response.context["existing_incidents"])

    def test_incident_list_view_ordering(self):
        url = reverse("incident-list")
        response = self.client.get(url)

        # Check that queryset is ordered by resolved (unresolved first)
        incidents = response.context["object_list"]
        if len(incidents) > 1:
            # First should be unresolved (False comes before True in ordering)
            self.assertFalse(incidents[0].resolved)

    def test_incident_list_view_queryset(self):
        url = reverse("incident-list")
        response = self.client.get(url)

        incidents = list(response.context["object_list"])

        # Should have exactly 2 public incidents
        self.assertEqual(len(incidents), 2)

        # All should be public
        for incident in incidents:
            self.assertTrue(incident.public)

    def test_incident_list_view_empty_list(self):
        # Delete all public incidents
        Incident.objects.filter(public=True).delete()

        url = reverse("incident-list")
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["object_list"]), 0)
        self.assertFalse(response.context["existing_incidents"])


class IncidentEdgeCasesTestCase(TestCase):
    def test_incident_with_long_title(self):
        long_title = "A" * 200
        incident = Incident.objects.create(
            title=long_title,
            description="Test"
        )
        self.assertEqual(len(incident.title), 200)
        self.assertEqual(incident.title, long_title)

    def test_incident_with_empty_description(self):
        incident = Incident.objects.create(
            title="Title",
            description=""
        )
        self.assertEqual(incident.description, "")

    def test_incident_with_multiline_description(self):
        multiline_desc = "Line 1\nLine 2\nLine 3"
        incident = Incident.objects.create(
            title="Multiline",
            description=multiline_desc
        )
        self.assertEqual(incident.description, multiline_desc)

    def test_incident_with_special_characters(self):
        special_title = "Error: <System> & 'Database' \"Failed\""
        incident = Incident.objects.create(
            title=special_title,
            description="Special chars: <>\"'&"
        )
        self.assertEqual(incident.title, special_title)
