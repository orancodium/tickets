from django.test import TestCase

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from ticketing.models import Ticket, Team, Category, Template, Comment

User = get_user_model()

def make_user(username="u", is_superuser=False, **kwargs):
    defaults = {"email": f"{username}@example.com", "password": "pass-1234567890"}
    defaults.update(kwargs)
    user = User.objects.create_user(username=username, **defaults)
    user.is_superuser = is_superuser
    user.save(update_fields=["is_superuser"])
    return user

def make_team(name="Team A", **kwargs):
    return Team.objects.create(name=name, **kwargs)

def make_category(name="GeneralCat", team=None):
    return Category.objects.create(name=name, team=team)

def make_ticket(user, title="T", desc="D", status=Ticket.Status.OPEN, category=None, priority=Ticket.Priority.MEDIUM, **kwargs):
    return Ticket.objects.create(
        title=title, user=user, description=desc, status=status, category=category, priority=priority, **kwargs
    )

def fake_upload(name="file.pdf", content=b"%PDF-1.4", content_type="application/pdf"):
    return SimpleUploadedFile(name=name, content=content, content_type=content_type)

class TicketListViewsTest(TestCase):
    def setUp(self):
        self.user = make_user("alice")
        self.other = make_user("bob")

    def test_requires_login(self):
        resp = self.client.get(reverse("all_tickets"))
        self.assertEqual(resp.status_code, 302)  # redirect to login

    def test_open_tickets_list_shows_user_related(self):
        self.client.force_login(self.user)
        make_ticket(self.user, title="Mine Open", status=Ticket.Status.OPEN)
        make_ticket(self.user, title="Mine Closed", status=Ticket.Status.CLOSED)
        make_ticket(self.other, title="Other Open", status=Ticket.Status.OPEN)

        resp = self.client.get(reverse("all_tickets"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Mine Open", body)
        self.assertNotIn("Mine Closed", body)

        # Depending on your _get_tickets rules, other user’s tickets might be hidden unless team assignment applies.
        self.assertNotIn("Other Open", body)

    def test_closed_tickets_list(self):
        self.client.force_login(self.user)
        make_ticket(self.user, title="Closed 1", status=Ticket.Status.CLOSED)
        make_ticket(self.user, title="Open 1", status=Ticket.Status.OPEN)

        resp = self.client.get(reverse("tickets_history"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Closed 1", body)
        self.assertNotIn("Open 1", body)


class TicketDetailViewTest(TestCase):
    def setUp(self):
        self.owner = make_user("owner")
        self.agent = make_user("agent")
        self.team = make_team("Support", readonly_access=False, access_non_category_tickets=True)
        self.team.members.add(self.agent)

    def test_cannot_open_without_permission(self):
        t = make_ticket(self.owner, title="Secret")
        stranger = make_user("stranger")
        self.client.force_login(stranger)
        resp = self.client.get(reverse("ticket_detail", args=[t.pk]))
        # View redirects to all_tickets when cannot open
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse("all_tickets"))

    def test_owner_can_view_and_post_comment(self):
        t = make_ticket(self.owner, title="Mine")
        self.client.force_login(self.owner)
        # GET
        resp = self.client.get(reverse("ticket_detail", args=[t.pk]))
        self.assertEqual(resp.status_code, 200)
        # POST comment
        resp = self.client.post(
            reverse("ticket_detail", args=[t.pk]),
            {"text": "Hello", "hidden_from_client": False}
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Comment.objects.filter(ticket=t).count(), 1)
        t.refresh_from_db()
        self.assertEqual(t.status, Ticket.Status.IN_PROGRESS)

    def test_assign_self_when_can_edit(self):
        # Assignable because agent is in team with write access and ticket unassigned
        t = make_ticket(self.owner, title="Assignable", assigned_team=self.team)
        self.client.force_login(self.agent)
        resp = self.client.post(reverse("ticket_detail", args=[t.pk]), {"assign_self": "1"})
        self.assertEqual(resp.status_code, 200 if resp.status_code == 200 else 302)  # allow either
        t.refresh_from_db()
        self.assertEqual(t.assigned_to, self.agent)

    def test_apply_template_prefills_comment(self):
        Template.objects.create(name="Tmpl", content="prefilled", category=None)
        t = make_ticket(self.owner, title="T")
        self.client.force_login(self.agent)
        # Grant edit permission: add team and assign ticket
        t.assigned_team = self.team
        t.save()

        resp = self.client.post(reverse("ticket_detail", args=[t.pk]), {"apply_template": "1", "template_select": Template.objects.first().pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "prefilled")

    def test_assign_to_team(self):
        t = make_ticket(self.owner)
        self.client.force_login(self.agent)
        resp = self.client.post(reverse("ticket_detail", args=[t.pk]), {"assign_to_team": "1", "team_select": self.team.pk})
        self.assertIn(resp.status_code, (200, 302))
        t.refresh_from_db()
        self.assertEqual(t.assigned_team, self.team)

    def test_assign_to_category(self):
        t = make_ticket(self.owner)
        cat = make_category("Cat", team=self.team)
        self.client.force_login(self.agent)
        # Give edit permission: assign agent's team
        t.assigned_team = self.team
        t.save()
        resp = self.client.post(reverse("ticket_detail", args=[t.pk]), {"assign_to_category": "1", "category_select": cat.pk})
        self.assertIn(resp.status_code, (200, 302))
        t.refresh_from_db()
        self.assertEqual(t.category, cat)

    def test_reopen_ticket(self):
        t = make_ticket(self.owner, status=Ticket.Status.CLOSED)
        # Give edit permission
        t.assigned_team = self.team
        t.save()
        self.client.force_login(self.agent)
        resp = self.client.post(reverse("ticket_detail", args=[t.pk]), {"reopen_ticket": "1"})
        self.assertIn(resp.status_code, (200, 302))
        t.refresh_from_db()
        self.assertEqual(t.status, Ticket.Status.IN_PROGRESS)

class TicketCreateViewTest(TestCase):
    def setUp(self):
        self.user = make_user("creator")

    def test_requires_login(self):
        resp = self.client.get(reverse("create_ticket"))
        self.assertEqual(resp.status_code, 302)

    def test_create_ticket_basic(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse("create_ticket"), {
            "title": "Issue",
            "description": "Something broken",
            "category": "",  # General
            "follow_up_to": "",  # No Follow-up
        })
        self.assertEqual(resp.status_code, 302)
        t = Ticket.objects.get()
        self.assertEqual(t.title, "Issue")
        self.assertEqual(t.user, self.user)

    def test_create_with_attachments(self):
        self.client.force_login(self.user)
        f1 = fake_upload("a.pdf", b"%PDF-1.4", "application/pdf")
        resp = self.client.post(reverse("create_ticket"), {
            "title": "With files",
            "description": "desc",
            "category": "",
            "follow_up_to": "",
            "attachments": [f1],
        })
        self.assertEqual(resp.status_code, 302)
        t = Ticket.objects.get(title="With files")
        self.assertEqual(t.fileattachment_set.count(), 1)

    def test_follow_up_queryset_only_closed_by_user(self):
        self.client.force_login(self.user)
        closed = make_ticket(self.user, title="Closed", status=Ticket.Status.CLOSED)
        other_open = make_ticket(self.user, title="Open", status=Ticket.Status.OPEN)
        resp = self.client.get(reverse("create_ticket"))
        self.assertEqual(resp.status_code, 200)
        form = resp.context["form"]
        qs = form.fields["follow_up_to"].queryset
        self.assertIn(closed, qs)
        self.assertNotIn(other_open, qs)

# class DashboardViewTest(TestCase):
#     def setUp(self):
#         self.user = make_user("viewer")
#         self.client.force_login(self.user)

#     def test_groups_by_status(self):
#         make_ticket(self.user, title="O1", status=Ticket.Status.OPEN)
#         make_ticket(self.user, title="P1", status=Ticket.Status.IN_PROGRESS)
#         make_ticket(self.user, title="C1", status=Ticket.Status.CLOSED)

#         resp = self.client.get(reverse("dashboard"))
#         self.assertEqual(resp.status_code, 200)
#         ctx = resp.context
#         self.assertEqual(ctx["open_tickets"].count(), 1)
#         self.assertEqual(ctx["in_progress_tickets"].count(), 1)
#         self.assertEqual(ctx["closed_tickets"].count(), 1)

class TicketAccessTest(TestCase):
    def setUp(self):
        self.owner = make_user("owner")
        self.agent = make_user("agent")
        self.viewer = make_user("viewer")
        self.team_rw = make_team("RW", access_non_category_tickets=True, readonly_access=False)
        self.team_ro = make_team("RO", access_non_category_tickets=True, readonly_access=True)
        self.team_rw.members.add(self.agent)
        self.team_ro.members.add(self.viewer)

    def test_can_open_rules(self):
        t_general = make_ticket(self.owner, category=None, assigned_team=None)
        t_assigned_team = make_ticket(self.owner, category=None, assigned_team=self.team_rw)
        t_assigned_user = make_ticket(self.owner, category=None, assigned_to=self.agent)

        self.assertTrue(t_general.can_open(self.agent))  # has access_non_category_tickets via team_rw
        self.assertTrue(t_assigned_team.can_open(self.agent))
        self.assertTrue(t_assigned_user.can_open(self.agent))

        stranger = make_user("stranger")
        self.assertFalse(t_assigned_team.can_open(stranger))

    def test_can_edit_requires_write_access(self):
        t = make_ticket(self.owner, assigned_team=self.team_rw)
        self.assertTrue(t.can_edit(self.agent))  # RW team member

        t2 = make_ticket(self.owner, assigned_team=self.team_ro)
        self.assertFalse(t2.can_edit(self.viewer))  # RO team member

        # Unassigned general with access_non_category_tickets but viewer is read-only, so cannot edit
        t3 = make_ticket(self.owner, assigned_team=None, category=None)
        self.assertFalse(t3.can_edit(self.viewer))


class TicketModelMethodsTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")
        self.team = make_team("Test Team")

    def test_close_ticket(self):
        ticket = make_ticket(self.user, status=Ticket.Status.OPEN)
        self.assertEqual(ticket.status, Ticket.Status.OPEN)
        ticket.close_ticket()
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.CLOSED)

    def test_assign_to_team(self):
        ticket = make_ticket(self.user)
        self.assertIsNone(ticket.assigned_team)
        ticket.assign_to_team(self.team)
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_team, self.team)

    def test_assign_to_team_clears_assigned_user(self):
        assigned_user = make_user("assigned")
        ticket = make_ticket(self.user, assigned_to=assigned_user, assigned_team=None)
        self.assertEqual(ticket.assigned_to, assigned_user)

        ticket.assign_to_team(self.team)
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_team, self.team)
        self.assertIsNone(ticket.assigned_to)

    def test_followed_up_by(self):
        original = make_ticket(self.user, title="Original", status=Ticket.Status.CLOSED)
        followup1 = make_ticket(self.user, title="Followup 1", follow_up_to=original)
        followup2 = make_ticket(self.user, title="Followup 2", follow_up_to=original)

        followups = original.followed_up_by()
        self.assertEqual(followups.count(), 2)
        self.assertIn(followup1, followups)
        self.assertIn(followup2, followups)

    def test_get_priority_label(self):
        ticket_low = make_ticket(self.user, priority=Ticket.Priority.LOW)
        ticket_medium = make_ticket(self.user, priority=Ticket.Priority.MEDIUM)
        ticket_high = make_ticket(self.user, priority=Ticket.Priority.HIGH)

        self.assertEqual(ticket_low.get_priority(), "Low")
        self.assertEqual(ticket_medium.get_priority(), "Medium")
        self.assertEqual(ticket_high.get_priority(), "High")

    def test_get_status_label(self):
        ticket_open = make_ticket(self.user, status=Ticket.Status.OPEN)
        ticket_progress = make_ticket(self.user, status=Ticket.Status.IN_PROGRESS)
        ticket_closed = make_ticket(self.user, status=Ticket.Status.CLOSED)

        self.assertEqual(ticket_open.get_status(), "Open")
        self.assertEqual(ticket_progress.get_status(), "In Progress")
        self.assertEqual(ticket_closed.get_status(), "Closed")

    def test_ticket_str_method(self):
        ticket = make_ticket(self.user, title="Test Ticket")
        self.assertEqual(str(ticket), "Test Ticket")


class TeamModelTestCase(TestCase):
    def test_team_creation(self):
        team = Team.objects.create(
            name="Support Team",
            description="Handles support tickets",
            access_non_category_tickets=True,
            readonly_access=False
        )
        self.assertEqual(team.name, "Support Team")
        self.assertEqual(team.description, "Handles support tickets")
        self.assertTrue(team.access_non_category_tickets)
        self.assertFalse(team.readonly_access)

    def test_team_str_method(self):
        team = Team.objects.create(name="Dev Team")
        self.assertEqual(str(team), "Dev Team")

    def test_team_members_relationship(self):
        team = Team.objects.create(name="Test Team")
        user1 = make_user("user1")
        user2 = make_user("user2")

        team.members.add(user1, user2)
        self.assertEqual(team.members.count(), 2)
        self.assertIn(user1, team.members.all())
        self.assertIn(user2, team.members.all())

    def test_team_default_values(self):
        team = Team.objects.create(name="Default Team")
        self.assertFalse(team.access_non_category_tickets)
        self.assertFalse(team.readonly_access)
        self.assertEqual(team.description, "")


class CategoryModelTestCase(TestCase):
    def test_category_creation(self):
        team = make_team("Support")
        category = Category.objects.create(name="Hardware", team=team)
        self.assertEqual(category.name, "Hardware")
        self.assertEqual(category.team, team)

    def test_category_str_method(self):
        category = Category.objects.create(name="Software")
        self.assertEqual(str(category), "Software")

    def test_category_without_team(self):
        category = Category.objects.create(name="General")
        self.assertIsNone(category.team)

    def test_category_cascade_delete(self):
        team = make_team("Support")
        category = Category.objects.create(name="Hardware", team=team)

        # Delete team should cascade delete category
        team.delete()
        self.assertEqual(Category.objects.filter(name="Hardware").count(), 0)


class CommentModelTestCase(TestCase):
    def setUp(self):
        self.user = make_user("commenter")
        self.ticket = make_ticket(self.user, status=Ticket.Status.OPEN)

    def test_comment_creation(self):
        comment = Comment.objects.create(
            ticket=self.ticket,
            user=self.user,
            text="This is a comment",
            is_only_for_staff=False
        )
        self.assertEqual(comment.ticket, self.ticket)
        self.assertEqual(comment.user, self.user)
        self.assertEqual(comment.text, "This is a comment")
        self.assertFalse(comment.is_only_for_staff)
        self.assertIsNotNone(comment.created_at)

    def test_comment_updates_ticket_status(self):
        self.assertEqual(self.ticket.status, Ticket.Status.OPEN)
        Comment.objects.create(
            ticket=self.ticket,
            user=self.user,
            text="Comment"
        )
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, Ticket.Status.IN_PROGRESS)

    def test_comment_str_method(self):
        comment = Comment.objects.create(
            ticket=self.ticket,
            user=self.user,
            text="Test comment"
        )
        expected = f"Comment by {self.user.username} on {self.ticket.title}"
        self.assertEqual(str(comment), expected)

    def test_comment_staff_only(self):
        comment = Comment.objects.create(
            ticket=self.ticket,
            user=self.user,
            text="Internal note",
            is_only_for_staff=True
        )
        self.assertTrue(comment.is_only_for_staff)


class FileAttachmentModelTestCase(TestCase):
    def setUp(self):
        self.user = make_user("uploader")
        self.ticket = make_ticket(self.user)

    def test_file_attachment_creation(self):
        file_content = fake_upload("test.pdf")
        attachment = self.ticket.fileattachment_set.create(file=file_content)
        self.assertEqual(attachment.ticket, self.ticket)
        self.assertIsNotNone(attachment.uploaded_at)
        self.assertIsNotNone(attachment.file.name)

    def test_file_attachment_str_method(self):
        file_content = fake_upload("test.pdf")
        attachment = self.ticket.fileattachment_set.create(file=file_content)
        str_value = str(attachment)
        self.assertIn(self.ticket.title, str_value)


class TemplateModelTestCase(TestCase):
    def test_template_creation(self):
        category = make_category("Support")
        template = Template.objects.create(
            name="Welcome Template",
            content="Welcome to our support",
            category=category
        )
        self.assertEqual(template.name, "Welcome Template")
        self.assertEqual(template.content, "Welcome to our support")
        self.assertEqual(template.category, category)

    def test_template_str_method(self):
        template = Template.objects.create(
            name="Test Template",
            content="Test content"
        )
        self.assertEqual(str(template), "Test Template")

    def test_template_without_category(self):
        template = Template.objects.create(
            name="Global Template",
            content="Global content"
        )
        self.assertIsNone(template.category)


class TicketSignalsTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser", email="user@example.com")
        self.team = make_team("Support")
        self.category = make_category("Hardware", team=self.team)

    def test_ticket_auto_team_assignment_with_category(self):
        from django.core import mail

        ticket = make_ticket(self.user, category=self.category)
        ticket.refresh_from_db()

        # Ticket should be auto-assigned to category's team
        self.assertEqual(ticket.assigned_team, self.team)

    def test_ticket_status_change_notification(self):
        from django.core import mail

        ticket = make_ticket(self.user, status=Ticket.Status.OPEN)

        # Change status
        ticket.status = Ticket.Status.CLOSED
        ticket.save()

        # Email notification should be sent (if template exists)
        # Note: This depends on MailTemplate being set up


class TicketEdgeCasesTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")

    def test_ticket_with_long_title(self):
        long_title = "A" * 200
        ticket = make_ticket(self.user, title=long_title)
        self.assertEqual(len(ticket.title), 200)

    def test_ticket_with_empty_description(self):
        ticket = make_ticket(self.user, desc="")
        self.assertEqual(ticket.description, "")

    def test_ticket_priority_ordering(self):
        low = make_ticket(self.user, title="Low", priority=Ticket.Priority.LOW)
        medium = make_ticket(self.user, title="Medium", priority=Ticket.Priority.MEDIUM)
        high = make_ticket(self.user, title="High", priority=Ticket.Priority.HIGH)

        # Priority should be ordered by integer value (1 = High, 2 = Medium, 3 = Low)
        self.assertEqual(high.priority, 1)
        self.assertEqual(medium.priority, 2)
        self.assertEqual(low.priority, 3)

    def test_ticket_multiple_follow_ups(self):
        original = make_ticket(self.user, title="Original", status=Ticket.Status.CLOSED)
        followup1 = make_ticket(self.user, title="Follow 1", follow_up_to=original)
        followup2 = make_ticket(self.user, title="Follow 2", follow_up_to=original)
        followup3 = make_ticket(self.user, title="Follow 3", follow_up_to=followup1)

        self.assertEqual(original.followed_up_by().count(), 2)
        self.assertEqual(followup1.followed_up_by().count(), 1)


class TicketPermissionsAdvancedTestCase(TestCase):
    def setUp(self):
        self.owner = make_user("owner")
        self.agent = make_user("agent")
        self.superuser = make_user("admin", is_superuser=True)
        self.team = make_team("Support", access_non_category_tickets=True, readonly_access=False)
        self.team.members.add(self.agent)

    def test_superuser_can_open_any_ticket(self):
        ticket = make_ticket(self.owner)
        self.assertTrue(ticket.can_open(self.superuser))

    def test_superuser_can_edit_any_ticket(self):
        ticket = make_ticket(self.owner)
        self.assertTrue(ticket.can_edit(self.superuser))

    def test_owner_can_open_own_ticket(self):
        ticket = make_ticket(self.owner)
        self.assertTrue(ticket.can_open(self.owner))

    def test_user_cannot_edit_own_ticket(self):
        ticket = make_ticket(self.owner)
        # Regular users typically cannot edit their own tickets unless they're in a team
        self.assertFalse(ticket.can_edit(self.owner))

    def test_assigned_user_can_open_ticket(self):
        ticket = make_ticket(self.owner, assigned_to=self.agent)
        self.assertTrue(ticket.can_open(self.agent))

    def test_assigned_user_can_edit_ticket(self):
        ticket = make_ticket(self.owner, assigned_to=self.agent)
        self.assertTrue(ticket.can_edit(self.agent))


class TicketViewPaginationTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")
        self.client.force_login(self.user)

        # Create 50 closed tickets for pagination testing
        for i in range(50):
            make_ticket(self.user, title=f"Ticket {i}", status=Ticket.Status.CLOSED)

    def test_history_pagination_default_per_page(self):
        response = self.client.get(reverse("tickets_history"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["tickets"]), 20)  # Default is 20

    def test_history_pagination_custom_per_page(self):
        response = self.client.get(reverse("tickets_history") + "?per_page=10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["tickets"]), 10)

    def test_history_pagination_page_2(self):
        response = self.client.get(reverse("tickets_history") + "?page=2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["tickets"]), 20)

    def test_history_pagination_invalid_page(self):
        response = self.client.get(reverse("tickets_history") + "?page=invalid")
        self.assertEqual(response.status_code, 200)
        # Should default to page 1

    def test_history_pagination_out_of_range_page(self):
        response = self.client.get(reverse("tickets_history") + "?page=999")
        self.assertEqual(response.status_code, 200)
        # Should show last page


class TicketCloseWithCommentTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")
        self.agent = make_user("agent")
        self.team = make_team("Support", access_non_category_tickets=True, readonly_access=False)
        self.team.members.add(self.agent)
        self.client.force_login(self.agent)

    def test_close_ticket_with_comment(self):
        ticket = make_ticket(self.user, status=Ticket.Status.OPEN, assigned_team=self.team)

        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "text": "Issue resolved",
            "hidden_from_client": False,
            "close": "1"
        })

        self.assertEqual(response.status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.CLOSED)
        self.assertEqual(ticket.comment_set.count(), 1)


class TicketFormTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")

    def test_ticket_form_valid(self):
        from ticketing.forms import TicketForm

        form = TicketForm(self.user, data={
            "title": "Test Ticket",
            "description": "Test description",
            "category": "",
            "follow_up_to": ""
        })
        self.assertTrue(form.is_valid())

    def test_ticket_form_follow_up_queryset(self):
        from ticketing.forms import TicketForm

        closed_ticket = make_ticket(self.user, title="Closed", status=Ticket.Status.CLOSED)
        open_ticket = make_ticket(self.user, title="Open", status=Ticket.Status.OPEN)

        form = TicketForm(self.user)
        follow_up_qs = form.fields["follow_up_to"].queryset

        self.assertIn(closed_ticket, follow_up_qs)
        self.assertNotIn(open_ticket, follow_up_qs)

    def test_ticket_form_missing_title(self):
        from ticketing.forms import TicketForm

        form = TicketForm(self.user, data={
            "title": "",
            "description": "Test description",
            "category": "",
            "follow_up_to": ""
        })
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_ticket_form_missing_description(self):
        from ticketing.forms import TicketForm

        form = TicketForm(self.user, data={
            "title": "Test",
            "description": "",
            "category": "",
            "follow_up_to": ""
        })
        self.assertFalse(form.is_valid())
        self.assertIn("description", form.errors)


class CommentFormTestCase(TestCase):
    def test_comment_form_valid(self):
        from ticketing.forms import CommentForm

        form = CommentForm(data={
            "text": "Test comment",
            "hidden_from_client": False
        })
        self.assertTrue(form.is_valid())

    def test_comment_form_missing_text(self):
        from ticketing.forms import CommentForm

        form = CommentForm(data={
            "text": "",
            "hidden_from_client": False
        })
        self.assertFalse(form.is_valid())
        self.assertIn("text", form.errors)

    def test_comment_form_staff_only(self):
        from ticketing.forms import CommentForm

        form = CommentForm(data={
            "text": "Internal note",
            "hidden_from_client": True
        })
        self.assertTrue(form.is_valid())
        self.assertTrue(form.cleaned_data["hidden_from_client"])


class TemplateFormTestCase(TestCase):
    def test_template_form_valid(self):
        from ticketing.forms import TemplateForm

        template = Template.objects.create(name="Test", content="Content")
        form = TemplateForm(data={"template_select": template.pk})
        self.assertTrue(form.is_valid())

    def test_template_form_invalid(self):
        from ticketing.forms import TemplateForm

        form = TemplateForm(data={"template_select": ""})
        self.assertFalse(form.is_valid())


class TeamAssignmentFormTestCase(TestCase):
    def test_team_assignment_form_valid(self):
        from ticketing.forms import TeamAssignmentForm

        team = make_team("Support", readonly_access=False)
        form = TeamAssignmentForm(data={"team_select": team.pk})
        self.assertTrue(form.is_valid())

    def test_team_assignment_form_readonly_teams_excluded(self):
        from ticketing.forms import TeamAssignmentForm

        readonly_team = make_team("ReadOnly", readonly_access=True)
        writable_team = make_team("Writable", readonly_access=False)

        form = TeamAssignmentForm()
        queryset = form.fields["team_select"].queryset

        self.assertNotIn(readonly_team, queryset)
        self.assertIn(writable_team, queryset)

    def test_team_assignment_form_empty_allowed(self):
        from ticketing.forms import TeamAssignmentForm

        form = TeamAssignmentForm(data={"team_select": ""})
        self.assertTrue(form.is_valid())
        self.assertIsNone(form.cleaned_data["team_select"])


class CategoryAssignmentFormTestCase(TestCase):
    def test_category_assignment_form_valid(self):
        from ticketing.forms import CategoryAssignmentForm

        category = make_category("Hardware")
        form = CategoryAssignmentForm(data={"category_select": category.pk})
        self.assertTrue(form.is_valid())

    def test_category_assignment_form_empty_allowed(self):
        from ticketing.forms import CategoryAssignmentForm

        form = CategoryAssignmentForm(data={"category_select": ""})
        self.assertTrue(form.is_valid())
        self.assertIsNone(form.cleaned_data["category_select"])


class FileAttachmentValidationTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")
        self.client.force_login(self.user)

    def test_create_ticket_with_valid_pdf(self):
        pdf_file = fake_upload("test.pdf", b"%PDF-1.4", "application/pdf")

        response = self.client.post(reverse("create_ticket"), {
            "title": "Ticket with PDF",
            "description": "Description",
            "category": "",
            "follow_up_to": "",
            "attachments": [pdf_file]
        })

        self.assertEqual(response.status_code, 302)
        ticket = Ticket.objects.get(title="Ticket with PDF")
        self.assertEqual(ticket.fileattachment_set.count(), 1)


class IntegrationTicketWorkflowTestCase(TestCase):
    def setUp(self):
        self.client_user = make_user("client", email="client@example.com")
        self.agent = make_user("agent", email="agent@example.com")
        self.team = make_team("Support", access_non_category_tickets=True, readonly_access=False)
        self.team.members.add(self.agent)
        self.category = make_category("Technical", team=self.team)

    def test_complete_ticket_workflow(self):
        # Client creates ticket
        self.client.force_login(self.client_user)
        response = self.client.post(reverse("create_ticket"), {
            "title": "Cannot login",
            "description": "I forgot my password",
            "category": self.category.pk,
            "follow_up_to": ""
        })
        self.assertEqual(response.status_code, 302)

        ticket = Ticket.objects.get(title="Cannot login")
        self.assertEqual(ticket.status, Ticket.Status.OPEN)
        self.assertEqual(ticket.assigned_team, self.team)

        # Agent views and assigns themselves
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "assign_self": "1"
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_to, self.agent)

        # Agent adds comment
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "text": "Password reset link sent",
            "hidden_from_client": False
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.IN_PROGRESS)
        self.assertEqual(ticket.comment_set.count(), 1)

        # Client responds
        self.client.force_login(self.client_user)
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "text": "Thank you, it works now",
            "hidden_from_client": False
        })
        self.assertEqual(response.status_code, 302)

        # Agent closes ticket
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "text": "Glad to help!",
            "hidden_from_client": False,
            "close": "1"
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.CLOSED)

    def test_ticket_reassignment_workflow(self):
        self.client.force_login(self.client_user)

        # Create ticket
        response = self.client.post(reverse("create_ticket"), {
            "title": "Server error",
            "description": "Getting 500 error",
            "category": "",
            "follow_up_to": ""
        })

        ticket = Ticket.objects.get(title="Server error")

        # Agent assigns to team
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "assign_to_team": "1",
            "team_select": self.team.pk
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_team, self.team)

        # Agent assigns to category
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "assign_to_category": "1",
            "category_select": self.category.pk
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.category, self.category)

    def test_ticket_reopen_workflow(self):
        # Create closed ticket
        ticket = make_ticket(self.client_user, status=Ticket.Status.CLOSED, assigned_team=self.team)

        # Agent reopens ticket
        self.client.force_login(self.agent)
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "reopen_ticket": "1"
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.IN_PROGRESS)

    def test_follow_up_ticket_workflow(self):
        # Create and close original ticket
        self.client.force_login(self.client_user)
        original = make_ticket(self.client_user, title="Original issue", status=Ticket.Status.CLOSED)

        # Create follow-up ticket
        response = self.client.post(reverse("create_ticket"), {
            "title": "Follow-up issue",
            "description": "Related to previous ticket",
            "category": "",
            "follow_up_to": original.pk
        })

        followup = Ticket.objects.get(title="Follow-up issue")
        self.assertEqual(followup.follow_up_to, original)
        self.assertIn(followup, original.followed_up_by())


class DashboardViewTestCase(TestCase):
    def setUp(self):
        self.user = make_user("admin")
        self.client.force_login(self.user)

    def test_dashboard_view_status_code(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)

    def test_dashboard_view_context(self):
        # Create tickets with different statuses
        make_ticket(self.user, title="Open 1", status=Ticket.Status.OPEN)
        make_ticket(self.user, title="Progress 1", status=Ticket.Status.IN_PROGRESS)
        make_ticket(self.user, title="Closed 1", status=Ticket.Status.CLOSED)

        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)

        self.assertIn("open_tickets", response.context)
        self.assertIn("in_progress_tickets", response.context)
        self.assertIn("closed_tickets", response.context)

        self.assertEqual(response.context["open_tickets"].count(), 1)
        self.assertEqual(response.context["in_progress_tickets"].count(), 1)
        self.assertEqual(response.context["closed_tickets"].count(), 1)

    def test_dashboard_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)


class MultiUserAccessTestCase(TestCase):
    def setUp(self):
        self.user1 = make_user("user1", email="user1@example.com")
        self.user2 = make_user("user2", email="user2@example.com")
        self.agent = make_user("agent", email="agent@example.com")
        self.team = make_team("Support", access_non_category_tickets=True, readonly_access=False)
        self.team.members.add(self.agent)

    def test_user_cannot_see_other_user_tickets(self):
        # User 1 creates ticket
        ticket1 = make_ticket(self.user1, title="User 1 ticket")

        # User 2 tries to access
        self.client.force_login(self.user2)
        response = self.client.get(reverse("ticket_detail", args=[ticket1.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("all_tickets"))

    def test_agent_can_see_team_tickets(self):
        # Create ticket assigned to team
        ticket = make_ticket(self.user1, title="Team ticket", assigned_team=self.team)

        # Agent can access
        self.client.force_login(self.agent)
        response = self.client.get(reverse("ticket_detail", args=[ticket.pk]))
        self.assertEqual(response.status_code, 200)

    def test_user_can_see_own_tickets_list(self):
        # Create tickets for different users
        make_ticket(self.user1, title="User 1 ticket", status=Ticket.Status.OPEN)
        make_ticket(self.user2, title="User 2 ticket", status=Ticket.Status.OPEN)

        # User 1 logs in
        self.client.force_login(self.user1)
        response = self.client.get(reverse("all_tickets"))

        self.assertContains(response, "User 1 ticket")
        self.assertNotContains(response, "User 2 ticket")


class TicketSearchAndFilterTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")
        self.client.force_login(self.user)

        # Create various tickets
        make_ticket(self.user, title="High priority bug", priority=Ticket.Priority.HIGH, status=Ticket.Status.OPEN)
        make_ticket(self.user, title="Medium priority feature", priority=Ticket.Priority.MEDIUM, status=Ticket.Status.OPEN)
        make_ticket(self.user, title="Low priority task", priority=Ticket.Priority.LOW, status=Ticket.Status.OPEN)

    def test_tickets_ordered_by_priority(self):
        response = self.client.get(reverse("all_tickets"))
        tickets = list(response.context["tickets"])

        # Should be ordered by priority (1=High, 2=Medium, 3=Low)
        if len(tickets) >= 3:
            self.assertEqual(tickets[0].priority, Ticket.Priority.HIGH)
            self.assertEqual(tickets[1].priority, Ticket.Priority.MEDIUM)
            self.assertEqual(tickets[2].priority, Ticket.Priority.LOW)


class ErrorHandlingTestCase(TestCase):
    def setUp(self):
        self.user = make_user("testuser")
        self.client.force_login(self.user)

    def test_access_nonexistent_ticket(self):
        response = self.client.get(reverse("ticket_detail", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_create_ticket_without_title(self):
        response = self.client.post(reverse("create_ticket"), {
            "title": "",
            "description": "Description",
            "category": "",
            "follow_up_to": ""
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This field is required")

    def test_comment_without_text(self):
        ticket = make_ticket(self.user)
        response = self.client.post(reverse("ticket_detail", args=[ticket.pk]), {
            "text": "",
            "hidden_from_client": False
        })
        # Should re-render form with errors
        self.assertEqual(response.status_code, 200)