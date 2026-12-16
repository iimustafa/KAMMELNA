from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.services import BookingError, create_booking
from matches.services import MatchError, join_match, open_match
from notifications.models import Notification
from scouting import policy, selectors, services
from scouting.models import ScoutAuditLog, ScoutProfile, Watchlist
from stadiums.tests import local, make_user

from .helpers import ScoutCase, make_player, open_all


class ScoutAccountTests(ScoutCase):
    def test_signup_as_scout(self):
        response = self.client.post(reverse("accounts:signup"), {
            "first_name": "فهد", "last_name": "الكشاف", "phone": "551112223", "email": "fahad@scout.sa",
            "role": "scout", "password1": "Strong-pass-2026", "password2": "Strong-pass-2026",
        })
        self.assertRedirects(response, reverse("scouting:profile"), fetch_redirect_response=False)
        user = User.objects.get(email="fahad@scout.sa")
        self.assertTrue(user.is_scout)
        profile = ScoutProfile.objects.get(user=user)
        self.assertTrue(profile.is_verified)  # verified straight away
        self.assertIsNotNone(profile.verified_at)
        self.assertTrue(Watchlist.objects.filter(scout=user).exists())
        self.assertTrue(ScoutAuditLog.objects.filter(actor=user, action="role_on").exists())
        self.assertEqual(user.home_url, reverse("scouting:dashboard"))

    def test_scout_has_own_area(self):
        self.client.force_login(self.scout)
        self.assertRedirects(self.client.get(reverse("player:home")), reverse("scouting:dashboard"))
        self.assertRedirects(self.client.get(reverse("scouts_me:privacy")), reverse("scouting:dashboard"))
        self.assertRedirects(self.client.get(reverse("accounts:profile")), reverse("scouting:profile"))
        page = self.client.get(reverse("scouting:dashboard"))
        self.assertContains(page, "قوائم المتابعة")  # the scout sidebar
        self.assertNotContains(page, reverse("bookings:mine"))  # no player items
        self.assertNotContains(page, reverse("player:passport"))
        for url in (reverse("notifications:center"), reverse("player:settings"), reverse("accounts:profile_edit")):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_players_cannot_open_scout_pages(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(reverse("scouting:dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("scouting:discover")).status_code, 403)
        self.assertEqual(self.client.get(reverse("scouting:join")).status_code, 403)
        page = self.client.get(reverse("player:home"))
        self.assertNotContains(page, reverse("scouting:discover"))
        self.assertContains(page, reverse("scouts_me:inbox"))
        with self.assertRaises(services.ScoutError):
            services.activate(self.player)

    def test_scout_cannot_book_or_play(self):
        day = timezone.localdate() + timedelta(days=2)
        with self.assertRaises(BookingError):
            create_booking(player=self.scout, stadium=self.stadium, day=day, start=local(day, 18), slot_count=1)
        organizer = make_player("org9")
        booking = create_booking(player=organizer, stadium=self.stadium, day=day, start=local(day, 20), slot_count=1)
        match = open_match(booking=booking, by=organizer, capacity=10)
        with self.assertRaises(MatchError):
            join_match(match, self.scout)

    def test_scouts_never_listed_as_players(self):
        other = make_user("scout_dob", User.Role.SCOUT)
        other.profile.date_of_birth = self.player.profile.date_of_birth
        other.profile.save()
        open_all(other)
        self.assertNotIn(other, list(selectors.discover(self.scout)))
        self.assertEqual(self.client.get(reverse("passport", args=["scout_dob"])).status_code, 404)

    def test_update_profile(self):
        self.client.force_login(self.scout)
        self.client.post(reverse("scouting:profile"), {"display_name": "اسم جديد", "country": "السعودية", "positions": ["gk"]})
        profile = ScoutProfile.objects.get(user=self.scout)
        self.assertEqual(profile.display_name, "اسم جديد")
        self.assertEqual(profile.positions, ["gk"])

    def test_only_staff_can_withdraw_verification(self):
        scout = make_user("s2", User.Role.SCOUT)
        profile = services.activate(scout)
        self.assertTrue(profile.is_verified)
        with self.assertRaises(services.ScoutError):
            services.decide_verification(profile, by=scout, approve=False)
        staff = make_user("staff", is_staff=True)
        services.decide_verification(profile, by=staff, approve=False)
        profile.refresh_from_db()
        self.assertFalse(profile.is_verified)
        self.assertFalse(policy.can_view(scout, self.player))  # players are verified-only by default
        self.assertTrue(Notification.objects.filter(user=scout, kind="scout").exists())
        services.decide_verification(profile, by=staff, approve=True)
        self.assertTrue(policy.can_view(scout, self.player))

    def test_privacy_page_has_no_verified_only_switch(self):
        self.client.force_login(self.player)
        self.assertNotContains(self.client.get(reverse("scouts_me:privacy")), "verified_only")

    def test_scout_account_without_profile_sets_it_up(self):
        scout = make_user("s4", User.Role.SCOUT)
        self.client.force_login(scout)
        self.assertRedirects(self.client.get(reverse("scouting:dashboard")), reverse("scouting:join"))
        self.client.post(reverse("scouting:join"), {"display_name": "س٤", "country": "السعودية"})
        self.assertTrue(policy.is_scout(scout))
