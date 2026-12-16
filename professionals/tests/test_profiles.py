from django.urls import reverse

from accounts.models import User
from professionals.models import Kind, ProfessionalProfile, Specialty

from .helpers import ProCase, minor, person, pro


class ProfileAccessTests(ProCase):
    def test_player_creates_profile_and_publishes(self):
        user = person("lens")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("professionals:edit", args=["photographer"])).status_code, 200)
        spec = Specialty.objects.filter(group="photo").first()
        page = self.client.post(reverse("professionals:edit", args=["photographer"]), {
            "display_name": "عدسة", "city": "الرياض", "years_experience": 3, "availability": "available",
            "specialties": [spec.pk], "is_published": "on",
        })
        self.assertRedirects(page, reverse("professionals:dashboard"), fetch_redirect_response=False)
        profile = ProfessionalProfile.objects.get(user=user, kind=Kind.PHOTOGRAPHER)
        self.assertTrue(profile.is_published)
        self.assertEqual(list(profile.specialties.all()), [spec])
        self.client.logout()
        self.assertContains(self.client.get(profile.get_absolute_url()), "عدسة")

    def test_one_profile_per_kind_but_several_kinds(self):
        user = person("multi")
        pro(user, Kind.PHOTOGRAPHER)
        pro(user, Kind.REFEREE)
        self.assertEqual(user.pro_profiles.count(), 2)

    def test_scouts_and_stadium_owners_cannot_have_profiles(self):
        for role in (User.Role.SCOUT, User.Role.STADIUM_OWNER):
            user = person(f"r-{role}", role=role)
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("professionals:edit", args=["photographer"])).status_code, 403)

    def test_minor_cannot_publish_or_be_seen(self):
        kid = minor("kid")
        self.client.force_login(kid)
        self.client.post(reverse("professionals:edit", args=["commentator"]), {
            "display_name": "صوت صغير", "city": "الرياض", "years_experience": 0, "availability": "available", "is_published": "on",
        })
        profile = ProfessionalProfile.objects.get(user=kid)
        self.assertFalse(profile.is_published)
        self.client.logout()
        self.assertEqual(self.client.get(profile.get_absolute_url()).status_code, 404)
        self.assertNotIn(profile, ProfessionalProfile.objects.published())

    def test_unpublished_profile_hidden_but_owner_previews(self):
        user = person("draft")
        profile = pro(user, published=False)
        self.assertEqual(self.client.get(profile.get_absolute_url()).status_code, 404)
        self.client.force_login(user)
        self.assertContains(self.client.get(profile.get_absolute_url()), "ملفك مو ظاهر للناس")

    def test_contact_info_never_on_public_profile(self):
        profile = pro(person("hidden"), contact_info="0555123456")
        self.assertNotContains(self.client.get(profile.get_absolute_url()), "0555123456")


class DiscoveryTests(ProCase):
    def setUp(self):
        super().setUp()
        self.photo = pro(person("p1"), Kind.PHOTOGRAPHER, display_name="مصور جدة", city="جدة")
        self.comm = pro(person("c1"), Kind.COMMENTATOR, display_name="معلق الرياض", languages="العربية، English")
        self.ref = pro(person("r1"), Kind.REFEREE, display_name="حكم الدمام", city="الدمام")
        self.hidden = pro(person("h1"), Kind.PHOTOGRAPHER, display_name="مخفي", published=False)
        self.kid = pro(minor("k1"), Kind.PHOTOGRAPHER, display_name="صغير")

    def test_lists_only_public_adults(self):
        page = self.client.get(reverse("professionals:discover"))
        self.assertContains(page, "مصور جدة")
        self.assertContains(page, "معلق الرياض")
        self.assertNotContains(page, "مخفي")
        self.assertNotContains(page, "صغير")

    def test_filters(self):
        page = self.client.get(reverse("professionals:discover"), {"kind": "photographer", "city": "جدة"})
        self.assertContains(page, "مصور جدة")
        self.assertNotContains(page, "حكم الدمام")
        page = self.client.get(reverse("professionals:discover"), {"kind": "referee"})
        self.assertContains(page, "حكم الدمام")
        self.assertNotContains(page, "مصور جدة")
        page = self.client.get(reverse("professionals:discover"), {"q": "معلق"})
        self.assertContains(page, "معلق الرياض")
        self.assertNotContains(page, "حكم الدمام")

    def test_bad_filter_values_are_ignored(self):
        page = self.client.get(reverse("professionals:discover"), {"kind": "pilot", "rating": "abc", "score": "x", "page": "99"})
        self.assertEqual(page.status_code, 200)

    def test_pagination(self):
        for i in range(30):
            pro(person(f"bulk{i}"), Kind.PHOTOGRAPHER, display_name=f"مصور {i}")
        page = self.client.get(reverse("professionals:discover"), {"kind": "photographer"})
        self.assertTrue(page.context["page"].has_other_pages())
        self.assertEqual(self.client.get(reverse("professionals:discover"), {"kind": "photographer", "page": 2}).status_code, 200)


class PagesRenderTests(ProCase):
    def test_owner_pages_render(self):
        user = person("pages")
        pro(user, Kind.PHOTOGRAPHER)
        pro(user, Kind.COMMENTATOR)
        pro(user, Kind.REFEREE)
        self.client.force_login(user)
        for name, args in [("dashboard", []), ("badges", []), ("requests", []), ("portfolio", []), ("commentary", []),
                           ("recordings", []), ("referee", []), ("edit", ["referee"]), ("edit", ["commentator"]),
                           ("discover", [])]:
            page = self.client.get(reverse(f"professionals:{name}", args=args))
            self.assertEqual(page.status_code, 200, name)
        self.assertEqual(self.client.get(reverse("professionals:requests") + "?show=sent").status_code, 200)

    def test_unknown_kind_is_404(self):
        self.client.force_login(person("nope"))
        self.assertEqual(self.client.get(reverse("professionals:edit", args=["pilot"])).status_code, 404)

    def test_nav_links(self):
        self.client.force_login(person("navver"))
        page = self.client.get(reverse("professionals:discover"))
        self.assertContains(page, reverse("professionals:dashboard"))
        self.client.force_login(person("scoutnav", role=User.Role.SCOUT))
        self.assertNotContains(self.client.get(reverse("home")), 'href="/pro/"')
