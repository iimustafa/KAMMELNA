"""The service provider's own area: dashboard, navigation, profile, closed player pages and their assistant."""
import json
from datetime import time, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from assistant import tools as assistant_tools
from assistant.agent import system_for
from assistant.suggestions import follow_ups
from bookings.services import BookingError, create_booking
from stadiums.tests import make_stadium, make_user

from .models import Category, Service, ServiceRequest
from .services import act, add_review, place_request


@override_settings(ASSISTANT_ENABLED=False)
class ProviderAreaTests(TestCase):
    def setUp(self):
        self.provider = make_user("prov", User.Role.PROVIDER, first_name="ريان")
        self.provider.profile.city = "الرياض"
        self.provider.profile.save()
        self.service = Service.objects.create(provider=self.provider, category=Category.PHOTOGRAPHER, title="تصوير مباريات",
                                              description="x", city="الرياض", price=Decimal("300"))
        self.player = make_user("cust", first_name="سعد")
        self.client.force_login(self.provider)

    def place(self, **extra):
        data = {"needed_on": timezone.localdate() + timedelta(days=2), "details": "مباراة", "start_time": time(20)}
        data.update(extra)
        with self.captureOnCommitCallbacks(execute=True):
            return place_request(self.service, by=self.player, **data)

    def test_home_is_the_provider_dashboard(self):
        self.place()
        page = self.client.get(reverse("player:home"))
        self.assertTemplateUsed(page, "provider/home.html")
        self.assertContains(page, "لوحة مقدم الخدمة")
        self.assertContains(page, "تنتظر ردك")
        self.assertContains(page, "سعد")
        self.assertContains(page, "تصوير مباريات")
        for label in ("الطلبات الواردة", "اعرض خدمة", "ملفي في الطاقم", "مصمم الأطقم"):
            self.assertContains(page, label)
        for label in ("استكشف المباريات", "حجوزاتي", "فرقي", "جواز اللاعب", "الكشافين وخصوصيتي"):
            self.assertNotContains(page, label)

    def test_player_pages_are_closed(self):
        home = reverse("player:home")
        for name in ("teams:mine", "bookings:mine", "scouts_me:inbox"):
            self.assertRedirects(self.client.get(reverse(name)), home, msg_prefix=name)
        self.assertRedirects(self.client.get(reverse("stadiums:list")), home)
        self.assertRedirects(self.client.get(reverse("home")), home)
        self.assertRedirects(self.client.get(reverse("player:passport")), reverse("accounts:profile"))
        self.assertRedirects(self.client.get(reverse("passport", args=["prov"])),
                             reverse("accounts:public_profile", args=["prov"]))
        self.assertRedirects(self.client.get(reverse("market:mine")), home)

    def test_provider_does_not_book_stadiums(self):
        stadium = make_stadium(make_user("owner", User.Role.STADIUM_OWNER))
        with self.assertRaises(BookingError):
            create_booking(stadium=stadium, player=self.provider, day=timezone.localdate() + timedelta(days=2),
                           start=time(18), slot_count=1)

    def test_profile_shows_services_not_player_fields(self):
        page = self.client.get(reverse("accounts:profile"))
        self.assertTemplateUsed(page, "provider/profile.html")
        self.assertContains(page, "تصوير مباريات")
        self.assertNotContains(page, "الرجل القوية")
        edit = self.client.get(reverse("accounts:profile_edit"))
        self.assertNotIn("preferred_foot", edit.context["profile_form"].fields)
        self.assertNotIn("position", edit.context["profile_form"].fields)
        self.assertEqual(edit.context["profile_form"].fields["bio"].label, "نبذة عنك وعن خدماتك")

    def test_players_keep_their_own_pages(self):
        self.client.force_login(self.player)
        self.assertTemplateUsed(self.client.get(reverse("player:home")), "player/home.html")
        self.assertEqual(self.client.get(reverse("teams:mine")).status_code, 200)


@override_settings(ASSISTANT_ENABLED=False)
class ProviderAssistantTests(TestCase):
    def setUp(self):
        self.provider = make_user("prov", User.Role.PROVIDER, first_name="ريان")
        self.service = Service.objects.create(provider=self.provider, category=Category.PHOTOGRAPHER, title="تصوير مباريات",
                                              description="x", city="الرياض", price=Decimal("300"))
        self.player = make_user("cust", first_name="سعد")
        rival = make_user("rival", User.Role.PROVIDER)
        for price in (200, 400, 600):
            Service.objects.create(provider=rival, category=Category.PHOTOGRAPHER, title=f"تصوير {price}", description="x",
                                   city="الرياض", price=Decimal(price))
        Service.objects.create(provider=rival, category=Category.PHOTOGRAPHER, title="تصوير بالطلب", description="x",
                               city="الرياض", pricing=Service.Pricing.QUOTE)

    def test_provider_gets_its_own_assistant(self):
        names = {t["name"] for t in assistant_tools.tools_for(self.provider)}
        self.assertEqual(names, {"my_listings", "my_requests", "my_reviews", "market_prices", "platform_help"})
        self.assertIn("مساعد مقدم الخدمة", system_for(self.provider))
        self.assertNotIn("my_listings", {t["name"] for t in assistant_tools.tools_for(self.player)})
        # player tools are refused for a provider
        _, error = assistant_tools.run(self.provider, "search_stadiums", {})
        self.assertTrue(error)
        _, error = assistant_tools.run(self.player, "my_listings", {})
        self.assertTrue(error)

    def test_requests_tool_shows_only_own_requests_with_next_steps(self):
        day = timezone.localdate() + timedelta(days=2)
        with self.captureOnCommitCallbacks(execute=True):
            item = place_request(self.service, by=self.player, needed_on=day, details="x", start_time=time(20))
        text, error = assistant_tools.run(self.provider, "my_requests", {"show": "waiting"})
        self.assertFalse(error)
        data = json.loads(text)
        self.assertEqual(data["market_requests"][0]["customer"], "سعد")
        self.assertIn("اقبل بالسعر المعروض", data["market_requests"][0]["you_can"])
        stranger = make_user("other_prov", User.Role.PROVIDER)
        self.assertEqual(json.loads(assistant_tools.run(stranger, "my_requests", {})[0])["market_requests"], [])
        with self.captureOnCommitCallbacks(execute=True):
            act(self.provider, item, "accept")
        upcoming = json.loads(assistant_tools.run(self.provider, "my_requests", {"show": "upcoming"})[0])
        self.assertEqual(upcoming["market_requests"][0]["status"], item.Status.ACCEPTED.label)
        self.assertTrue(assistant_tools.run(self.provider, "my_requests", {"show": "everything"})[1])

    def test_listings_and_reviews(self):
        listings = json.loads(assistant_tools.run(self.provider, "my_listings", {})[0])["listings"]
        self.assertEqual([row["title"] for row in listings], ["تصوير مباريات"])
        day = timezone.localdate() + timedelta(days=1)
        with self.captureOnCommitCallbacks(execute=True):
            item = place_request(self.service, by=self.player, needed_on=day, details="x", start_time=time(20))
            item = act(self.provider, item, "accept")
            item = act(self.player, item, "confirm")
            item = act(self.provider, item, "complete", now=item.starts_at + timedelta(hours=3))
            add_review(self.player, item, rating=4, comment="ممتاز")
        reviews = json.loads(assistant_tools.run(self.provider, "my_reviews", {})[0])
        self.assertEqual(reviews["average_rating"], 4.0)
        self.assertEqual(reviews["recent"][0]["comment"], "ممتاز")

    def test_market_prices_come_from_real_listings_only(self):
        data = json.loads(assistant_tools.run(self.provider, "market_prices", {"category": "photographer", "city": "الرياض"})[0])
        self.assertEqual(data["listings_found"], 4)  # their own listing is left out
        self.assertEqual((data["lowest_sar"], data["median_sar"], data["highest_sar"]), (200.0, 400.0, 600.0))
        self.assertEqual(data["quote_only"], 1)
        empty = json.loads(assistant_tools.run(self.provider, "market_prices", {"category": "referee"})[0])
        self.assertEqual(empty["listings_found"], 0)
        self.assertIsNone(empty["median_sar"])

    def test_help_and_suggestions(self):
        facts = json.loads(assistant_tools.run(self.provider, "platform_help", {"topic": "requests"})[0])["facts"]
        self.assertTrue(any("ما يستلم مدفوعات" in f for f in facts))
        self.assertTrue(assistant_tools.run(self.provider, "platform_help", {"topic": "booking"})[1])
        self.assertIn("كم يسعّرون غيري نفس خدمتي؟", follow_ups(["my_listings"], audience="provider"))

    def test_widget_and_chat_page_say_provider_assistant(self):
        self.client.force_login(self.provider)
        self.assertContains(self.client.get(reverse("player:home")), "مساعد مقدم الخدمة")
        self.assertContains(self.client.get(reverse("assistant:chat")), "وش الطلبات اللي تنتظر ردي؟")
