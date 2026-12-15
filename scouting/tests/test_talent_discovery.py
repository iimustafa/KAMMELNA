from datetime import date

from django.test import override_settings
from django.urls import reverse

from scouting import policy, selectors
from scouting.models import ScoutBlock

from .helpers import ScoutCase, make_player, make_scout, open_all


class DiscoveryTests(ScoutCase):
    def setUp(self):
        super().setUp()
        self.gk = make_player("gk1", first_name="سالم", city="جدة", position="gk")
        open_all(self.gk)
        self.hidden = make_player("hid", first_name="مخفي")  # never opted in
        self.minor = make_player("kid", first_name="صغير", dob=date.today().replace(year=date.today().year - 15))
        open_all(self.minor)
        self.no_dob = make_player("nodob", first_name="بدون", dob=None)
        open_all(self.no_dob)
        self.picky = make_player("picky", first_name="موثقين")
        open_all(self.picky)

    def names(self, scout=None, **filters):
        return {u.username for u in selectors.discover(scout or self.scout, **filters)}

    def test_only_opted_in_adults(self):
        self.assertEqual(self.names(), {"p1", "gk1", "picky"})

    def test_scout_with_withdrawn_verification_sees_nobody(self):
        rookie = make_scout("rookie", verified=False)  # verification withdrawn by staff
        self.assertEqual(self.names(rookie), set())

    def test_search_and_filters(self):
        self.assertEqual(self.names(q="أحم"), {"p1"})
        self.assertEqual(self.names(q="P1"), {"p1"})  # username, case-insensitive
        self.assertEqual(self.names(city="جدة"), {"gk1"})
        self.assertEqual(self.names(position="gk"), {"gk1"})
        self.assertEqual(self.names(city="الرياض", position="fwd"), {"p1", "picky"})
        self.assertEqual(self.names(rating_min=4), set())  # nobody rated: no rating is not a 0 rating
        self.assertEqual(self.names(age_group="22-25") | self.names(age_group="26-30"), {"p1", "gk1", "picky"})

    def test_blocked_scout_sees_nothing_of_that_player(self):
        ScoutBlock.objects.create(player=self.player, scout=self.scout)
        self.assertNotIn("p1", self.names())
        self.assertFalse(policy.can_view(self.scout, self.player))

    def test_pagination_and_page(self):
        for i in range(14):
            open_all(make_player(f"x{i}", first_name=f"لاعب{i}"))
        self.client.force_login(self.scout)
        page1 = self.client.get(reverse("scouting:discover"))
        self.assertEqual(len(page1.context["page"].object_list), 12)
        self.assertEqual(len(self.client.get(reverse("scouting:discover") + "?page=2").context["page"].object_list), 5)
        self.assertNotContains(page1, "مخفي")
        self.assertNotContains(page1, self.player.email)

    def test_empty_results_and_clear(self):
        self.client.force_login(self.scout)
        page = self.client.get(reverse("scouting:discover") + "?q=zzzz")
        self.assertContains(page, "ما لقينا لاعبين")
        self.assertContains(page, "امسح الفلاتر")

    def test_non_scout_forbidden(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(reverse("scouting:discover")).status_code, 403)

    def test_hidden_player_page_404(self):
        self.client.force_login(self.scout)
        self.assertEqual(self.client.get(reverse("scouting:player", args=["hid"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("scouting:player", args=["kid"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("scouting:player", args=["p1"])).status_code, 200)

    def test_player_page_never_shows_contact_details(self):
        self.client.force_login(self.scout)
        page = self.client.get(reverse("scouting:player", args=["p1"]))
        self.assertNotContains(page, self.player.email)
        self.assertContains(page, "غير متوفر")  # goals/assists are not tracked

    @override_settings(SCOUT_VIEWS_PER_HOUR=3)
    def test_rate_limit_against_scraping(self):
        self.client.force_login(self.scout)
        for _ in range(3):
            self.assertEqual(self.client.get(reverse("scouting:discover")).status_code, 200)
        self.assertEqual(self.client.get(reverse("scouting:discover")).status_code, 429)
