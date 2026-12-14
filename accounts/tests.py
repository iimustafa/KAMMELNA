from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.views import View

from .models import Profile, User
from .permissions import RoleRequiredMixin, role_required

PASSWORD = "Strong-pass-2026"


def make_user(username="ali", role=User.Role.PLAYER, **extra):
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=PASSWORD, role=role, **extra
    )


class UserModelTests(TestCase):
    def test_profile_created_automatically(self):
        user = make_user()
        self.assertTrue(Profile.objects.filter(user=user).exists())

    def test_has_role(self):
        owner = make_user("owner", role=User.Role.STADIUM_OWNER)
        self.assertTrue(owner.has_role(User.Role.STADIUM_OWNER))
        self.assertFalse(owner.has_role(User.Role.PLAYER))
        self.assertTrue(owner.is_stadium_owner)

    def test_staff_passes_every_role(self):
        staff = make_user("staff", is_staff=True)
        self.assertTrue(staff.has_role(User.Role.ORGANIZER))

    def test_profile_completion(self):
        profile = make_user().profile
        self.assertEqual(profile.completion, 0)
        profile.city = "الرياض"
        profile.position = Profile.Position.FORWARD
        profile.bio = "مهاجم سريع"
        self.assertEqual(profile.completion, 50)


class SignUpTests(TestCase):
    def data(self, **overrides):
        data = {
            "first_name": "مراد",
            "last_name": "الشهري",
            "username": "murad",
            "email": "murad@example.com",
            "phone": "+966500000000",
            "role": User.Role.PLAYER,
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(overrides)
        return data

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(reverse("accounts:signup"), self.data())
        self.assertRedirects(response, reverse("accounts:profile_edit"))
        user = User.objects.get(username="murad")
        self.assertEqual(user.role, User.Role.PLAYER)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_signup_with_owner_role(self):
        self.client.post(reverse("accounts:signup"), self.data(role=User.Role.STADIUM_OWNER))
        self.assertEqual(User.objects.get(username="murad").role, User.Role.STADIUM_OWNER)

    def test_duplicate_email_rejected(self):
        User.objects.create_user(username="other", email="murad@example.com", password=PASSWORD)
        response = self.client.post(reverse("accounts:signup"), self.data(email="MURAD@example.com"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="murad").exists())

    def test_invalid_role_rejected(self):
        response = self.client.post(reverse("accounts:signup"), self.data(role="admin"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="murad").exists())

    def test_logged_in_user_redirected_from_signup(self):
        self.client.force_login(make_user())
        self.assertRedirects(self.client.get(reverse("accounts:signup")), reverse("accounts:profile"))


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_login_with_username(self):
        response = self.client.post(reverse("accounts:login"), {"username": "ali", "password": PASSWORD})
        self.assertRedirects(response, reverse("accounts:profile"))

    def test_login_with_email(self):
        response = self.client.post(reverse("accounts:login"), {"username": "ALI@example.com", "password": PASSWORD})
        self.assertRedirects(response, reverse("accounts:profile"))

    def test_wrong_password(self):
        response = self.client.post(reverse("accounts:login"), {"username": "ali", "password": "nope"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("accounts:logout")), reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class ProfileViewTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_my_profile_requires_login(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:profile')}")

    def test_public_profile(self):
        response = self.client.get(reverse("accounts:public_profile", args=["ali"]))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["is_owner"])

    def test_inactive_profile_hidden(self):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.client.get(reverse("accounts:public_profile", args=["ali"])).status_code, 404)

    def test_edit_profile(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "first_name": "علي",
                "last_name": "أحمد",
                "email": "ali@example.com",
                "phone": "",
                "city": "جدة",
                "position": Profile.Position.MIDFIELDER,
                "preferred_foot": Profile.Foot.LEFT,
                "skill_level": 4,
                "bio": "",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "علي")
        self.assertEqual(self.user.profile.city, "جدة")
        self.assertEqual(self.user.profile.skill_level, 4)

    def test_skill_level_out_of_range(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {"first_name": "a", "last_name": "b", "email": "ali@example.com", "skill_level": 9},
        )
        self.assertEqual(response.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.skill_level, 3)


class PermissionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.player = make_user("player")
        self.owner = make_user("owner", role=User.Role.STADIUM_OWNER)

        class OwnersOnly(RoleRequiredMixin, View):
            allowed_roles = [User.Role.STADIUM_OWNER]

            def get(self, request):
                return HttpResponse("ok")

        @role_required(User.Role.STADIUM_OWNER)
        def owners_only(request):
            return HttpResponse("ok")

        self.cbv = OwnersOnly.as_view()
        self.fbv = owners_only

    def request_as(self, user):
        request = self.factory.get("/owners/")
        request.user = user
        return request

    def test_allowed_role_passes(self):
        self.assertEqual(self.cbv(self.request_as(self.owner)).status_code, 200)
        self.assertEqual(self.fbv(self.request_as(self.owner)).status_code, 200)

    def test_other_role_denied(self):
        with self.assertRaises(PermissionDenied):
            self.cbv(self.request_as(self.player))
        with self.assertRaises(PermissionDenied):
            self.fbv(self.request_as(self.player))

    def test_anonymous_redirected_to_login(self):
        from django.contrib.auth.models import AnonymousUser

        self.assertEqual(self.cbv(self.request_as(AnonymousUser())).status_code, 302)
        self.assertEqual(self.fbv(self.request_as(AnonymousUser())).status_code, 302)


class PagesTests(TestCase):
    def test_home(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "كملنا")

    def test_auth_pages_render(self):
        for name in ("accounts:login", "accounts:signup"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
