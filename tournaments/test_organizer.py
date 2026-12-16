"""The organizer's own area: dashboard and side nav, profile, assistant, and the tournament crew."""
from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from assistant import tools as assistant_tools
from assistant.agent import ORGANIZER_SYSTEM, SYSTEM, system_for
from professionals import policy
from professionals.models import Kind, ProRequest, ProReview
from professionals.services import move
from professionals.tests.helpers import person, pro
from stadiums.tests import make_user

from .models import Tournament
from .testutils import CupCase


def _when(days=12):
    return (timezone.localtime() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


class OrganizerAreaTests(CupCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.organizer)

    def test_dashboard_is_the_organizers_own(self):
        response = self.client.get(reverse("player:home"))
        self.assertTemplateUsed(response, "organizer/home.html")
        self.assertContains(response, "لوحة المنظم")
        self.assertContains(response, reverse("tournaments:create"))
        for url in (reverse("matches:list"), reverse("bookings:mine"), reverse("teams:mine"), reverse("player:passport"),
                    reverse("scouts_me:inbox"), reverse("professionals:dashboard")):
            self.assertNotContains(response, f'href="{url}"')
        self.assertContains(response, "مساعد المنظم")
        self.assertContains(response, "طاقم المباريات")

    def test_player_pages_send_the_organizer_back(self):
        self.assertRedirects(self.client.get(reverse("teams:mine")), reverse("player:home"))
        self.assertRedirects(self.client.get(reverse("teams:create")), reverse("player:home"))
        self.assertRedirects(self.client.get(reverse("scouts_me:inbox")), reverse("player:home"))
        self.assertRedirects(self.client.get(reverse("player:passport")), reverse("accounts:profile"))
        self.assertRedirects(self.client.get(reverse("professionals:dashboard")), reverse("player:home"))
        response = self.client.get(reverse("passport", args=[self.organizer.username]))
        self.assertRedirects(response, reverse("accounts:public_profile", args=[self.organizer.username]))

    def test_players_keep_their_pages(self):
        player = make_user("player1")
        self.client.force_login(player)
        response = self.client.get(reverse("player:home"))
        self.assertTemplateUsed(response, "player/home.html")
        self.assertContains(response, reverse("player:passport"))
        self.assertEqual(self.client.get(reverse("teams:mine")).status_code, 200)

    def test_profile_has_no_player_fields_or_passport(self):
        Tournament.objects.filter(pk=self.t.pk).update(status=Tournament.Status.OPEN)
        response = self.client.get(reverse("accounts:profile"))
        self.assertTemplateUsed(response, "organizer/profile.html")
        self.assertNotContains(response, "جواز اللاعب")
        self.assertNotContains(response, "القدم المفضلة")
        self.assertContains(response, self.t.name)

        form = self.client.get(reverse("accounts:profile_edit")).context["profile_form"]
        for name in ("position", "preferred_foot", "skill_level", "date_of_birth"):
            self.assertNotIn(name, form.fields)
        self.assertEqual(form.fields["bio"].label, "نبذة عنك كمنظم بطولات")

        response = self.client.post(reverse("accounts:profile_edit"), {
            "first_name": "منظم", "last_name": "البطولات", "username": self.organizer.username,
            "email": self.organizer.email, "phone": "0551234567", "city": "الرياض", "bio": "أنظم بطولات خماسي.",
        })
        self.assertRedirects(response, reverse("accounts:profile"))
        self.organizer.refresh_from_db()
        self.assertEqual(self.organizer.profile.bio, "أنظم بطولات خماسي.")
        self.assertEqual(self.organizer.profile.position, "")


@override_settings(PRO_REQUESTS_PER_DAY=0)
class TournamentCrewTests(CupCase):
    def setUp(self):
        super().setUp()
        self.ref = pro(person("ref1"), Kind.REFEREE, display_name="حكم الاختبار")
        self.photo = pro(person("photo1"), Kind.PHOTOGRAPHER, display_name="مصور الاختبار")
        self.url = reverse("tournaments:crew", args=[self.t.pk])
        self.client.force_login(self.organizer)

    def invite(self, profile, service, **extra):
        return self.client.post(self.url, {"profile": profile.pk, "service": service, "starts_at": _when(), **extra})

    def test_organizer_invites_crew_for_the_tournament(self):
        response = self.client.get(f"{self.url}?kind=referee")
        self.assertContains(response, "حكم الاختبار")
        self.invite(self.ref, "ref_main", note="تحكيم دور الثمانية")
        item = ProRequest.objects.get(profile=self.ref)
        self.assertEqual(item.tournament, self.t)
        self.assertEqual(item.requester, self.organizer)
        self.assertEqual(item.service_type, "ref_main")
        # Once invited they leave the candidates list.
        self.assertNotContains(self.client.get(f"{self.url}?kind=referee"), f'name="profile" value="{self.ref.pk}"')

    def test_wrong_role_and_duplicates_are_refused(self):
        self.invite(self.ref, "photo_tournament")
        self.assertFalse(ProRequest.objects.exists())
        self.invite(self.ref, "ref_main")
        self.invite(self.ref, "ref_assistant")
        self.assertEqual(ProRequest.objects.count(), 1)

    def test_only_the_organizer_runs_the_crew(self):
        other = make_user("other-org", User.Role.ORGANIZER)
        self.client.force_login(other)
        Tournament.objects.filter(pk=self.t.pk).update(status=Tournament.Status.OPEN)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.invite(self.ref, "ref_main").status_code, 403)
        self.assertFalse(ProRequest.objects.exists())

    def test_confirmed_crew_shows_on_the_tournament_and_gets_rated(self):
        Tournament.objects.filter(pk=self.t.pk).update(status=Tournament.Status.OPEN)
        self.invite(self.photo, "photo_tournament")
        item = ProRequest.objects.get()
        visitor = self.client_class()
        self.assertNotContains(visitor.get(self.t.get_absolute_url()), "مصور الاختبار")
        move(self.photo.user, item, ProRequest.Status.ACCEPTED)
        self.assertContains(visitor.get(self.t.get_absolute_url()), "مصور الاختبار")

        ProRequest.objects.filter(pk=item.pk).update(status=ProRequest.Status.COMPLETED, starts_at=timezone.now() - timedelta(hours=3))
        self.assertContains(self.client.get(self.url), "أرسل التقييم")
        response = self.client.post(reverse("professionals:review", args=[item.pk]),
                                    {"rating": 5, "comment": "شغل مرتب", "next": self.url})
        self.assertRedirects(response, self.url)
        self.assertEqual(ProReview.objects.get().rating, 5)

    def test_review_next_must_stay_on_site(self):
        self.invite(self.photo, "photo_tournament")
        item = ProRequest.objects.get()
        ProRequest.objects.filter(pk=item.pk).update(status=ProRequest.Status.COMPLETED)
        response = self.client.post(reverse("professionals:review", args=[item.pk]), {"rating": 4, "next": "https://evil.example/"})
        self.assertRedirects(response, item.get_absolute_url(), fetch_redirect_response=False)

    def test_organizers_hire_crew_but_have_no_crew_profile(self):
        self.assertFalse(policy.can_have_profile(self.organizer))
        self.assertTrue(policy.can_hire(self.organizer, self.ref))
        self.assertTrue(policy.can_have_profile(self.ref.user))


class OrganizerAssistantTests(CupCase):
    def test_organizer_gets_their_own_prompt_and_tools(self):
        self.assertIs(system_for(self.organizer), ORGANIZER_SYSTEM)
        self.assertIs(system_for(make_user("p1")), SYSTEM)
        names = {t["name"] for t in assistant_tools.tools_for(self.organizer)}
        self.assertIn("my_tournaments", names)
        self.assertIn("search_crew", names)
        self.assertNotIn("search_matches", names)
        self.assertNotIn("my_profile", names)
        text, is_error = assistant_tools.run(self.organizer, "search_matches", {})
        self.assertTrue(is_error)
        text, is_error = assistant_tools.run(make_user("p2"), "my_tournaments", {})
        self.assertTrue(is_error)

    def test_organizer_tools_read_only_their_tournaments(self):
        self.enter(2)
        data = assistant_tools.my_tournaments(self.organizer)
        self.assertEqual(data["tournaments"][0]["teams_approved"], 2)
        overview = assistant_tools.tournament_overview(self.organizer, self.t.pk)
        self.assertEqual(len(overview["teams_approved"]), 2)
        text, is_error = assistant_tools.run(make_user("org2", User.Role.ORGANIZER), "tournament_overview", {"tournament_id": self.t.pk})
        self.assertTrue(is_error)

    def test_search_crew_returns_published_crew(self):
        pro(person("ref9"), Kind.REFEREE, display_name="حكم منشور")
        pro(person("ref8"), Kind.REFEREE, display_name="حكم مخفي", published=False)
        names = [row["name"] for row in assistant_tools.search_crew(self.organizer, "referee", "الرياض")["crew"]]
        self.assertEqual(names, ["حكم منشور"])


class OrganizerNoBookingTests(CupCase):
    def setUp(self):
        super().setUp()
        from stadiums.tests import make_stadium

        self.stadium = make_stadium(make_user("owner1", User.Role.STADIUM_OWNER))
        self.client.force_login(self.organizer)

    def test_organizer_cannot_book(self):
        from bookings.models import Booking
        from bookings.services import BookingError, create_booking

        start = timezone.localtime() + timedelta(days=2)
        with self.assertRaises(BookingError):
            create_booking(player=self.organizer, stadium=self.stadium, day=start.date(), start=start, slot_count=1)
        response = self.client.post(reverse("bookings:new", args=[self.stadium.pk]), {"date": start.date().isoformat()})
        self.assertRedirects(response, self.stadium.get_absolute_url(), fetch_redirect_response=False)
        self.assertFalse(Booking.objects.exists())
        self.assertRedirects(self.client.get(reverse("bookings:mine")), reverse("player:home"))

    def test_no_stadium_links_for_the_organizer(self):
        response = self.client.get(reverse("player:home"))
        self.assertNotContains(response, f'href="{reverse("stadiums:list")}"')
        names = {t["name"] for t in assistant_tools.tools_for(self.organizer)}
        self.assertFalse(names & {"search_stadiums", "stadium_free_slots"})


class AssistantCrewCardsTests(CupCase):
    def test_crew_results_become_cards_on_the_answer(self):
        from assistant.agent import record
        from assistant.models import Conversation

        ref = pro(person("ref5"), Kind.REFEREE, display_name="حكم البطاقة")
        text, is_error = assistant_tools.run(self.organizer, "search_crew", {"kind": "referee"})
        self.assertFalse(is_error)
        cards = assistant_tools.cards_from("search_crew", text)
        self.assertEqual([c["url"] for c in cards], [ref.get_absolute_url()])
        self.assertEqual(assistant_tools.cards_from("my_tournaments", text), [])

        chat = Conversation(user=self.organizer, provider="claude")
        record(chat, "أبي حكام", "لقيت حكم واحد.", ["search_crew"], cards + cards)
        chat.save()
        self.assertEqual(len(chat.transcript[-1]["cards"]), 1)
        with self.settings(ASSISTANT_PROVIDER="claude"):
            self.client.force_login(self.organizer)
            response = self.client.get(reverse("assistant:chat"))
        self.assertContains(response, f'class="m-card sv-card chat-card" href="{ref.get_absolute_url()}"')
        self.assertContains(response, "حكم البطاقة")


class OrganizerWidgetAndMarketTests(CupCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.organizer)

    def test_stadium_pages_send_the_organizer_to_the_dashboard(self):
        self.assertRedirects(self.client.get(reverse("home")), reverse("player:home"))
        self.assertRedirects(self.client.get(reverse("stadiums:list")), reverse("player:home"))

    def test_assistant_is_a_floating_window_not_a_menu_item(self):
        response = self.client.get(reverse("player:home"))
        self.assertContains(response, "data-ai-toggle")
        self.assertNotContains(response, f'href="{reverse("assistant:chat")}" class=')  # no side-nav item
        panel = self.client.get(reverse("assistant:panel"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertTemplateUsed(panel, "assistant/_conversation.html")
        self.assertTemplateNotUsed(panel, "base.html")
        self.assertContains(panel, "data-chat-form")

    def test_fetch_question_errors_come_back_as_a_fragment(self):
        with self.settings(ASSISTANT_ENABLED=False):
            response = self.client.post(reverse("assistant:chat"), {"question": "أبي حكام"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateNotUsed(response, "base.html")
        self.assertContains(response, 'role="alert"')

    def test_market_referees_and_photographers_are_found(self):
        from market.models import Service

        provider = make_user("prov1", User.Role.PROVIDER)
        ref = Service.objects.create(provider=provider, category="referee", title="حكم السوق", description="حكم",
                                     city="الرياض", price=150)
        Service.objects.create(provider=provider, category="photographer", title="مصور السوق", description="تصوير",
                               city="الرياض", price=300)
        Service.objects.create(provider=provider, category="referee", title="حكم موقف", description="حكم",
                               city="الرياض", price=100, status=Service.Status.PAUSED)
        rows = assistant_tools.search_crew(self.organizer, "referee", "الرياض")["crew"]
        self.assertEqual([r["name"] for r in rows], ["حكم السوق"])
        self.assertEqual(rows[0]["source"], "السوق الرياضي")
        cards = assistant_tools.cards_from("search_crew", assistant_tools.run(self.organizer, "search_crew", {"kind": "referee"})[0])
        self.assertEqual(cards[0]["url"], ref.get_absolute_url())
