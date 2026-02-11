from django.test import TestCase
from django.contrib.auth.models import Group
from django.urls import reverse
from .utils.initial_data import populate_groups
from .utils.general import sanitize_username
from .models import PawUser
from django.conf import settings


class PopulateGroupTestCase(TestCase):
    def setUp(self):
        populate_groups(None, None)

    def test_groups_created(self):
        self.assertEqual(Group.objects.filter(name__in=["Client", "Supporter"]).count(), 2)
        # Run again and confirm no duplicates
        populate_groups(None, None)
        self.assertEqual(Group.objects.filter(name__in=["Client", "Supporter"]).count(), 2)

class UsernameSanitizationTestCase(TestCase):
    def test_allows_safe_chars(self):
        self.assertEqual(sanitize_username("Alice-01_@corp"), "Alice-01_@corp")

    def test_strips_spaces_and_symbols(self):
        self.assertEqual(sanitize_username(" alice.smith "), "alicesmith")
        self.assertEqual(sanitize_username("a/b\\c"), "abc")
        self.assertEqual(sanitize_username("a%b^c&d*e"), "abcde")

    def test_empty_and_only_illegal(self):
        self.assertEqual(sanitize_username(""), "")
        self.assertEqual(sanitize_username("!#$()., +="), "")

    def test_unicode_behavior(self):
        # Decide policy: currently regex drops non ASCII letters.
        self.assertEqual(sanitize_username("álïçé"), "l")

class LoginViewTestCase(TestCase):
    def setUp(self):
        self.username = "testuser"
        self.password = "testpassword"
        self.user = PawUser.objects.create_user(username=self.username, password=self.password)

    def test_login_view(self):
        url = reverse("login")
        response = self.client.post(url, {"username": self.username, "password": self.password})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("home"))

    def test_login_view_invalid(self):
        url = reverse("login")
        response = self.client.post(url, {"username": self.username, "password": "invalid"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct username and password")
    
    def test_user_language(self):
        url = reverse("home")
        self.client.force_login(self.user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.client.cookies.load(response.cookies)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, self.user.language)
        self.assertEqual(response.url, reverse("all_tickets"))
    
    def test_login_sets_session(self):
        resp = self.client.post(reverse("login"), {"username": self.username, "password": self.password})
        self.assertEqual(resp.status_code, 302)
        # Access a protected view to ensure session auth holds
        resp2 = self.client.get(reverse("home"))
        self.assertIn("_auth_user_id", self.client.session)

class RegisterViewTestCase(TestCase):

    def test_register_view(self):
        url = reverse("register")
        response = self.client.post(url, {"username": "test", "email": "test@example.com", "password": "testtesttesttest", "password_confirm": "testtesttesttest"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("login"))
        self.assertEqual(PawUser.objects.count(), 1)
        user = PawUser.objects.first()
        self.assertEqual(user.username, "test")
        self.assertEqual(user.email, "test@example.com")
        self.assertTrue(user.check_password("testtesttesttest"))
        self.assertEqual(user.groups.count(), 0) # No group assigned, might want to give Client group by default

    def test_register_view_password_too_short(self):
        url = reverse("register")
        response = self.client.post(url, {"username": "test", "email": "test@example.com", "password": "123456789", "password_confirm": "123456789"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Password must be at least 10 characters long.")
    
    def test_register_view_password_mismatch(self):
        url = reverse("register")
        response = self.client.post(url, {"username": "test", "email": "test@example.com", "password": "1234567890", "password_confirm": "123456789"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Password and Confirm Password do not match.")

class SettingsViewTestCase(TestCase):

    def test_settings_view(self):
        url = reverse("settings")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "%s?next=%s" % (reverse("login"), reverse("settings")))

        user = PawUser.objects.create_user(username="test", password="testtesttesttest", email="test@example.com")
        self.client.force_login(user)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Settings")

        response = self.client.post(url, {"language": "fr", "email": "test@example.com"})
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.language, "fr")
        self.client.cookies.load(response.cookies)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "fr")

        response = self.client.post(url, {"language": "invalid", "email": "test@example.com"})
        self.assertEqual(response.status_code, 200)
        self.client.cookies.load(response.cookies)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "fr")

        response = self.client.post(url, {"language": "en", "email": "test@example.com"})
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.language, "en")
        self.client.cookies.load(response.cookies)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")


class PawUserModelTestCase(TestCase):
    def test_user_creation_defaults(self):
        user = PawUser.objects.create_user(username="testuser", email="test@example.com", password="testpass123")
        self.assertEqual(user.username, "testuser")
        self.assertEqual(user.email, "test@example.com")
        self.assertEqual(user.language, "en")
        self.assertFalse(user.use_darkmode)
        self.assertTrue(user.receive_email_notifications)
        self.assertIsNone(user.profile_picture.name)
        self.assertIsNone(user.telegram_username)

    def test_user_str_method(self):
        user = PawUser.objects.create_user(username="testuser", password="pass")
        self.assertEqual(str(user), "testuser")

    def test_user_language_change(self):
        user = PawUser.objects.create_user(username="testuser", password="pass")
        self.assertEqual(user.language, "en")
        user.language = "fr"
        user.save()
        user.refresh_from_db()
        self.assertEqual(user.language, "fr")

    def test_user_darkmode_toggle(self):
        user = PawUser.objects.create_user(username="testuser", password="pass")
        self.assertFalse(user.use_darkmode)
        user.use_darkmode = True
        user.save()
        user.refresh_from_db()
        self.assertTrue(user.use_darkmode)

    def test_user_email_notifications_toggle(self):
        user = PawUser.objects.create_user(username="testuser", password="pass")
        self.assertTrue(user.receive_email_notifications)
        user.receive_email_notifications = False
        user.save()
        user.refresh_from_db()
        self.assertFalse(user.receive_email_notifications)

    def test_user_telegram_username(self):
        user = PawUser.objects.create_user(username="testuser", password="pass")
        user.telegram_username = "telegram_user"
        user.save()
        user.refresh_from_db()
        self.assertEqual(user.telegram_username, "telegram_user")


class GoogleSSOUserModelTestCase(TestCase):
    def test_google_sso_user_creation(self):
        paw_user = PawUser.objects.create_user(username="googleuser", password="pass")
        google_sso = GoogleSSOUser.objects.create(paw_user=paw_user, google_id="123456789")
        self.assertEqual(google_sso.paw_user, paw_user)
        self.assertEqual(google_sso.google_id, "123456789")

    def test_google_sso_user_str_method(self):
        paw_user = PawUser.objects.create_user(username="googleuser", password="pass")
        google_sso = GoogleSSOUser.objects.create(paw_user=paw_user, google_id="123456789")
        self.assertEqual(str(google_sso), "googleuser")

    def test_google_sso_user_one_to_one_relationship(self):
        paw_user = PawUser.objects.create_user(username="googleuser", password="pass")
        google_sso = GoogleSSOUser.objects.create(paw_user=paw_user, google_id="123456789")

        # Test reverse relationship
        self.assertEqual(paw_user.googlessouser, google_sso)

    def test_google_sso_user_cascade_deletion(self):
        paw_user = PawUser.objects.create_user(username="googleuser", password="pass")
        google_sso = GoogleSSOUser.objects.create(paw_user=paw_user, google_id="123456789")

        # Delete paw_user should cascade delete google_sso
        paw_user.delete()
        self.assertEqual(GoogleSSOUser.objects.count(), 0)


class MailTemplateModelTestCase(TestCase):
    def test_mail_template_creation(self):
        template = MailTemplate.objects.create(
            event="test_event",
            language="en",
            name="Test Template",
            subject="Test Subject",
            content="Test Content"
        )
        self.assertEqual(template.event, "test_event")
        self.assertEqual(template.language, "en")
        self.assertEqual(template.name, "Test Template")
        self.assertEqual(template.subject, "Test Subject")
        self.assertEqual(template.content, "Test Content")

    def test_mail_template_str_method(self):
        template = MailTemplate.objects.create(
            event="test_event",
            language="en",
            name="Test Template",
            subject="Test Subject",
            content="Test Content"
        )
        self.assertEqual(str(template), "Test Template - [test_event]")

    def test_mail_template_get_template(self):
        # Create templates in different languages
        MailTemplate.objects.create(
            event="welcome",
            language="en",
            name="Welcome EN",
            subject="Welcome",
            content="Welcome to our service"
        )
        MailTemplate.objects.create(
            event="welcome",
            language="fr",
            name="Welcome FR",
            subject="Bienvenue",
            content="Bienvenue dans notre service"
        )

        # Get English template
        template_en = MailTemplate.get_template("welcome", "en")
        self.assertIsNotNone(template_en)
        self.assertEqual(template_en.language, "en")

        # Get French template
        template_fr = MailTemplate.get_template("welcome", "fr")
        self.assertIsNotNone(template_fr)
        self.assertEqual(template_fr.language, "fr")

    def test_mail_template_get_template_fallback_to_english(self):
        # Create only English template
        MailTemplate.objects.create(
            event="welcome",
            language="en",
            name="Welcome EN",
            subject="Welcome",
            content="Welcome to our service"
        )

        # Request template in Spanish, should fallback to English
        template = MailTemplate.get_template("welcome", "es")
        self.assertIsNotNone(template)
        self.assertEqual(template.language, "en")

    def test_mail_template_get_template_not_found(self):
        # Request non-existent template
        template = MailTemplate.get_template("nonexistent", "en")
        self.assertIsNone(template)

    def test_mail_template_send_mail(self):
        from django.core import mail

        template = MailTemplate.objects.create(
            event="test_event",
            language="en",
            name="Test Template",
            subject="Hello {username}",
            content="Welcome {username}, your email is {email}"
        )

        # Send email
        template.send_mail(
            ["test@example.com"],
            {"username": "testuser", "email": "test@example.com"}
        )

        # Check that one message was sent
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Hello testuser")
        self.assertEqual(mail.outbox[0].body, "Welcome testuser, your email is test@example.com")
        self.assertEqual(mail.outbox[0].to, ["test@example.com"])


class RegisterFormTestCase(TestCase):
    def test_register_form_username_already_exists(self):
        PawUser.objects.create_user(username="existing", email="existing@example.com", password="testpass123")
        url = reverse("register")
        response = self.client.post(url, {
            "username": "existing",
            "email": "new@example.com",
            "password": "testtesttesttest",
            "password_confirm": "testtesttesttest"
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this username already exists")

    def test_register_form_email_already_exists(self):
        PawUser.objects.create_user(username="existing", email="existing@example.com", password="testpass123")
        url = reverse("register")
        response = self.client.post(url, {
            "username": "newuser",
            "email": "existing@example.com",
            "password": "testtesttesttest",
            "password_confirm": "testtesttesttest"
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email already exists")

    def test_register_form_invalid_username(self):
        url = reverse("register")
        response = self.client.post(url, {
            "username": "invalid user!",
            "email": "test@example.com",
            "password": "testtesttesttest",
            "password_confirm": "testtesttesttest"
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Username can only have alphanumeric characters")


class LogoutViewTestCase(TestCase):
    def test_logout_view(self):
        user = PawUser.objects.create_user(username="testuser", password="testpass")
        self.client.force_login(user)

        # Verify user is logged in
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 302)

        # Logout
        response = self.client.get(reverse("logout"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("login"))

        # Verify user is logged out
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response.url)


class SettingsViewAdvancedTestCase(TestCase):
    def test_settings_profile_picture_update(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        user = PawUser.objects.create_user(username="testuser", password="testpass", email="test@example.com")
        self.client.force_login(user)

        # Create a fake image file
        image_file = SimpleUploadedFile("test.jpg", b"fake image content", content_type="image/jpeg")

        response = self.client.post(reverse("settings"), {
            "language": "en",
            "email": "test@example.com",
            "profile_picture": image_file,
            "use_darkmode": False,
            "receive_email_notifications": True
        })

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertIsNotNone(user.profile_picture.name)

    def test_settings_telegram_username_update(self):
        user = PawUser.objects.create_user(username="testuser", password="testpass", email="test@example.com")
        self.client.force_login(user)

        response = self.client.post(reverse("settings"), {
            "language": "en",
            "email": "test@example.com",
            "telegram_username": "my_telegram",
            "use_darkmode": False,
            "receive_email_notifications": True
        })

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.telegram_username, "my_telegram")

    def test_settings_darkmode_toggle(self):
        user = PawUser.objects.create_user(username="testuser", password="testpass", email="test@example.com")
        self.client.force_login(user)

        response = self.client.post(reverse("settings"), {
            "language": "en",
            "email": "test@example.com",
            "use_darkmode": True,
            "receive_email_notifications": True
        })

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.use_darkmode)

    def test_settings_email_notifications_toggle(self):
        user = PawUser.objects.create_user(username="testuser", password="testpass", email="test@example.com")
        self.client.force_login(user)

        response = self.client.post(reverse("settings"), {
            "language": "en",
            "email": "test@example.com",
            "use_darkmode": False,
            "receive_email_notifications": False
        })

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertFalse(user.receive_email_notifications)
