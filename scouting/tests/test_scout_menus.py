from django.test import TestCase
from django.urls import reverse

from .helpers import make_player, make_scout


class ScoutStaysOffTheFieldTests(TestCase):
    """A scout's account is for discovering talent: no match or tournament pages, and no links to them."""

    def test_match_and_tournament_pages_send_the_scout_back(self):
        self.client.force_login(make_scout("eyes"))
        for name in ("matches:list", "matches:choose", "tournaments:list", "tournaments:create"):
            page = self.client.get(reverse(name))
            self.assertRedirects(page, reverse("scouting:dashboard"), fetch_redirect_response=False)
        self.assertRedirects(self.client.post(reverse("matches:join", args=[1])), reverse("scouting:dashboard"),
                             fetch_redirect_response=False)

    def test_menus_have_no_matches_or_tournaments(self):
        self.client.force_login(make_scout("eyes2"))
        page = self.client.get(reverse("scouting:dashboard"))
        self.assertNotContains(page, reverse("matches:list"))
        self.assertNotContains(page, reverse("tournaments:list"))
        self.assertNotContains(page, f'href="{reverse("stadiums:list")}"')

    def test_players_still_see_them(self):
        self.client.force_login(make_player("legs"))
        self.assertEqual(self.client.get(reverse("matches:list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("tournaments:list")).status_code, 200)
        self.assertContains(self.client.get(reverse("home")), reverse("tournaments:list"))
