from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from notifications.models import Notification
from stadiums.tests import make_user

from .models import Invite, Membership
from .services import (
    TeamError, answer_invite, create_team, invite, join_open_team, leave_team, make_captain, remove_member,
)


class TeamServiceTests(TestCase):
    def setUp(self):
        self.captain = make_user("cap")
        self.player = make_user("pl")
        self.team = create_team(captain=self.captain, name="صقور", city="الرياض")

    def test_founder_is_captain_and_member(self):
        self.assertTrue(self.team.is_captain(self.captain))
        self.assertTrue(self.team.is_member(self.captain))

    def test_owner_cannot_found_team(self):
        with self.assertRaises(TeamError):
            create_team(captain=make_user("own", User.Role.STADIUM_OWNER), name="x", city="الرياض")

    def test_invite_and_accept(self):
        with self.captureOnCommitCallbacks(execute=True):
            item = invite(self.team, by=self.captain, player=self.player)
        self.assertTrue(Notification.objects.filter(user=self.player, kind=Notification.Kind.TEAM).exists())
        with self.assertRaises(TeamError):  # one pending invite
            invite(self.team, by=self.captain, player=self.player)
        with self.assertRaises(TeamError):  # not for someone else to answer
            answer_invite(item, by=self.captain, accept=True)
        answer_invite(item, by=self.player, accept=True)
        self.assertTrue(self.team.is_member(self.player))
        with self.assertRaises(TeamError):
            answer_invite(item, by=self.player, accept=False)

    def test_decline(self):
        item = answer_invite(invite(self.team, by=self.captain, player=self.player), by=self.player, accept=False)
        self.assertEqual(item.status, Invite.Status.DECLINED)
        self.assertFalse(self.team.is_member(self.player))

    def test_only_captain_invites(self):
        with self.assertRaises(TeamError):
            invite(self.team, by=self.player, player=make_user("x"))

    def test_open_team(self):
        with self.assertRaises(TeamError):
            join_open_team(self.team, self.player)
        self.team.is_open = True
        self.team.save()
        join_open_team(self.team, self.player)
        self.assertTrue(self.team.is_member(self.player))

    def test_captain_hands_over_before_leaving(self):
        Membership.objects.create(team=self.team, player=self.player)
        with self.assertRaises(TeamError):
            leave_team(self.team, self.captain)
        with self.assertRaises(TeamError):
            make_captain(self.team, by=self.player, player=self.player)
        make_captain(self.team, by=self.captain, player=self.player)
        self.team.refresh_from_db()
        self.assertTrue(self.team.is_captain(self.player))
        leave_team(self.team, self.captain)
        self.assertFalse(self.team.is_member(self.captain))

    def test_remove_member(self):
        Membership.objects.create(team=self.team, player=self.player)
        with self.assertRaises(TeamError):
            remove_member(self.team, by=self.player, player=self.captain)
        remove_member(self.team, by=self.captain, player=self.player)
        self.assertFalse(self.team.is_member(self.player))


class TeamViewTests(TestCase):
    def test_pages(self):
        captain = make_user("cap")
        team = create_team(captain=captain, name="صقور", city="الرياض")
        self.client.force_login(captain)
        self.assertContains(self.client.get(reverse("teams:mine")), "صقور")
        self.assertContains(self.client.get(team.get_absolute_url()), "صقور")
        self.assertEqual(self.client.get(reverse("teams:balance", args=[team.pk])).status_code, 200)

    def test_create_view(self):
        user = make_user("new")
        self.client.force_login(user)
        response = self.client.post(reverse("teams:create"), {"name": "نجوم", "city": "جدة", "sport": "football", "max_members": 20, "description": "", "is_open": "on", "is_public": "on"})
        self.assertEqual(response.status_code, 302)
        team = user.captained_teams.get()
        self.assertEqual(team.name, "نجوم")
        self.assertTrue(team.is_member(user))


class TeamNameIdeasTests(TestCase):
    def test_create_form_offers_name_ideas(self):
        from .names import NAME_IDEAS

        self.client.force_login(make_user("namer"))
        response = self.client.get(reverse("teams:create"))
        self.assertContains(response, 'list="team-name-ideas"')
        self.assertContains(response, f'<option value="{NAME_IDEAS[0]}">', html=False)
