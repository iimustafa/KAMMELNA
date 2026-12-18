"""Tests for the homepage, role cards, football-only rules, ready-made kits and the demo league."""
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from kits import catalog, schema
from stadiums.models import Stadium, Surface

from .models import User
from .tests import make_user


class RoleEntryTests(TestCase):
    """The homepage role cards lead each visitor to the right place, and never grant access themselves."""

    def test_visitor_is_asked_to_sign_in_with_that_kind_of_account(self):
        response = self.client.get(reverse("accounts:role_entry", args=["organizer"]))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('player:home')}", fetch_redirect_response=False)

    def test_own_role_opens_its_area(self):
        self.client.force_login(make_user("own_scout", role=User.Role.SCOUT))
        response = self.client.get(reverse("accounts:role_entry", args=["scout"]))
        self.assertRedirects(response, reverse("scouting:dashboard"), fetch_redirect_response=False)

    def test_other_role_explains_and_offers_to_switch_account(self):
        self.client.force_login(make_user("a_player"))
        response = self.client.get(reverse("accounts:role_entry", args=["organizer"]))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "هذي الصفحة مو لحسابك", status_code=403)
        self.assertContains(response, "منظّم بطولات", status_code=403)
        self.assertContains(response, reverse("accounts:logout"), status_code=403)

    def test_unknown_area(self):
        self.assertEqual(self.client.get("/accounts/go/nothing/").status_code, 404)

    def test_signup_link_preselects_the_role(self):
        response = self.client.get(reverse("accounts:signup") + "?role=scout")
        self.assertEqual(response.context["form"].initial.get("role"), "scout")
        response = self.client.get(reverse("accounts:signup") + "?role=admin")
        self.assertNotEqual(response.context["form"].initial.get("role"), "admin")

    def test_homepage_cards_know_who_is_looking(self):
        self.client.force_login(make_user("cards_owner", role=User.Role.STADIUM_OWNER))
        cards = {c["area"]: c["state"] for c in self.client.get("/").context["role_cards"]}
        self.assertEqual(cards["owner"], "mine")
        self.assertEqual(cards["player"], "other")


class FootballOnlyTests(TestCase):
    def test_no_indoor_halls_or_futsal(self):
        self.assertNotIn("indoor", Surface.values)
        from teams.models import Sport

        self.assertEqual(Sport.values, ["football"])
        self.assertEqual([v for v, _ in catalog.SPORTS], ["football"])

    def test_old_futsal_kit_designs_still_open(self):
        self.assertEqual(schema.clean({"sport": "futsal"})["sport"], "football")


class ReadyKitTests(TestCase):
    def test_every_preset_is_a_valid_design(self):
        self.assertGreaterEqual(len(catalog.PRESETS), 12)
        for preset in catalog.PRESETS:
            config = catalog.preset_config(preset["id"])
            self.assertEqual(schema.clean(config), config, preset["id"])
            self.assertTrue(config["sponsor_text"])

    def test_crest_and_sponsor_are_checked(self):
        with self.assertRaises(schema.DesignError):
            schema.clean({"crest": "real-club"})
        with self.assertRaises(schema.DesignError):
            schema.clean({"sponsor_text": "<script>"})
        with self.assertRaises(schema.DesignError):
            schema.clean({"sponsor_text": "س" * 15})

    def test_editor_starts_from_a_preset(self):
        self.client.force_login(make_user("kit_fan"))
        response = self.client.get(reverse("kits:create") + "?preset=zebra")
        self.assertEqual(response.context["config"]["template"], "vstripes")
        self.assertContains(response, "المخطط الأبيض والأسود")
        unknown = self.client.get(reverse("kits:create") + "?preset=nope")
        self.assertEqual(unknown.context["config"], catalog.DEFAULT_CONFIG)

    def test_kits_page_lists_ready_kits(self):
        self.client.force_login(make_user("kit_fan2"))
        response = self.client.get(reverse("kits:list"))
        self.assertContains(response, "مستوحاة من أطقم سعودية")
        self.assertContains(response, "?preset=royal-blue")


class HomepageLiveTests(TestCase):
    def test_numbers_live_match_and_city_board_come_from_the_data(self):
        from bookings.models import Booking
        from matches.models import Match, Participant

        owner = make_user("hp_owner", role=User.Role.STADIUM_OWNER)
        player = make_user("hp_player")
        stadium = Stadium.objects.create(owner=owner, name="ملعب الاختبار", city="جدة", district="حي", price_per_hour=Decimal("200"),
                                         status=Stadium.Status.APPROVED)
        now = timezone.now()

        def match(start, title):
            booking = Booking.objects.create(stadium=stadium, player=player, start=start, end=start + timedelta(hours=1),
                                             total_price=Decimal("200"))
            made = Match.objects.create(booking=booking, organizer=player, stadium=stadium, start=booking.start, end=booking.end,
                                        title=title, capacity=10)
            Participant.objects.create(match=made, player=player)
            return made

        live = match(now - timedelta(minutes=30), "الحين")
        match(now + timedelta(days=2), "بعدين")
        response = self.client.get("/")
        self.assertEqual(response.context["live"], live)
        self.assertEqual(response.context["pulse"]["stadiums"], 1)
        self.assertEqual([c["city"] for c in response.context["board"]], ["جدة"])
        self.assertContains(response, "بعدين")


class BrandTests(TestCase):
    def test_app_icon_is_drawn(self):
        from wallet import images

        png = images.app_icon(192)
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_name_tagline_and_page_change_screen(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, '<span class="logo__ar">تقسيمة</span>', html=False)
        self.assertContains(response, "وابدأ التقسيمة")
        self.assertContains(response, "data-loader")
        self.assertContains(response, 'class="loader__name">تقسيمة<')
        self.assertNotContains(response, "كملنا")
        self.assertNotContains(response, "{#")  # template comments never reach the page


class DemoLeagueTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_league_is_demo_only_and_runs_once(self):
        from player.league_demo import seed_league
        from teams.models import Team
        from tournaments.models import Tournament

        real = make_user("real_person")
        with override_settings(MEDIA_ROOT=self.media):
            seed_league()
            counts = (User.objects.count(), Team.objects.count(), Stadium.objects.count(), Tournament.objects.count())
            seed_league()
        self.assertEqual(counts, (User.objects.count(), Team.objects.count(), Stadium.objects.count(), Tournament.objects.count()))
        made = User.objects.exclude(pk=real.pk)
        self.assertGreaterEqual(made.count(), 240)
        self.assertFalse(made.exclude(email__endswith="@kammelna.test").exists())
        self.assertFalse(made.filter(first_name__in=["سارة", "ريم", "نورة", "فاطمة"]).exists())
        self.assertGreaterEqual(Stadium.objects.exclude(cover="").count(), 24)
        self.assertEqual(set(Tournament.objects.values_list("status", flat=True)), {"finished", "ongoing", "open"})
        self.assertGreaterEqual(len({s.city for s in Stadium.objects.all()}), 12)
        real.refresh_from_db()
        self.assertEqual(real.first_name, "")
