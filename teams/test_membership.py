"""Phase 5 teams: roles, permissions, invitations, squad size, visibility and pages."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from notifications.models import Notification
from stadiums.tests import make_user

from .models import Invite, Membership, Team
from .services import (
    TeamError, answer_invite, cancel_invite, create_team, invite, join_open_team, leave_team, make_captain, remove_member,
    set_active, set_role, update_team,
)

Role = Membership.Role


class TeamBase(TestCase):
    def setUp(self):
        self.captain = make_user("cap")
        self.vice = make_user("vice")
        self.player = make_user("pl")
        self.outsider = make_user("out")
        self.team = create_team(captain=self.captain, name="صقور", city="الرياض")
        Membership.objects.create(team=self.team, player=self.vice, role=Role.VICE)
        Membership.objects.create(team=self.team, player=self.player)

    def role(self, user):
        return Membership.objects.get(team=self.team, player=user).role


class CreationTests(TeamBase):
    def test_founder_is_captain_member_and_owner(self):
        self.assertEqual(self.role(self.captain), Role.CAPTAIN)
        self.assertEqual(self.team.created_by, self.captain)
        self.assertTrue(self.team.is_leader(self.vice))
        self.assertFalse(self.team.is_leader(self.player))

    def test_one_captain_membership_enforced_by_the_database(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            Membership.objects.filter(team=self.team, player=self.player).update(role=Role.CAPTAIN)

    def test_only_captain_edits(self):
        self.team.description = "جديد"
        with self.assertRaises(TeamError):
            update_team(self.team, by=self.vice)
        update_team(self.team, by=self.captain, changed=["name"])
        for user in (self.vice, self.player, self.outsider):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("teams:edit", args=[self.team.pk])).status_code, 403)
        self.client.force_login(self.captain)
        self.assertEqual(self.client.get(reverse("teams:edit", args=[self.team.pk])).status_code, 200)

    def test_edit_view_saves_new_fields(self):
        self.client.force_login(self.captain)
        response = self.client.post(reverse("teams:edit", args=[self.team.pk]), {
            "name": "صقور", "city": "الرياض", "sport": "futsal", "max_members": 12, "formation": "4-3-3", "play_style": "ضغط",
            "wanted_positions": ["gk", "fwd"], "is_public": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.team.refresh_from_db()
        self.assertEqual((self.team.sport, self.team.max_members, self.team.wanted_positions), ("futsal", 12, ["gk", "fwd"]))

    def test_squad_limit_cannot_go_under_members(self):
        self.client.force_login(self.captain)
        response = self.client.post(reverse("teams:edit", args=[self.team.pk]), {
            "name": "صقور", "city": "الرياض", "sport": "football", "max_members": 5, "is_public": "on"})
        self.assertEqual(response.status_code, 302)  # 3 members fit under 5
        Team.objects.filter(pk=self.team.pk).update(max_members=5)
        for i in range(3):
            Membership.objects.create(team=self.team, player=make_user(f"x{i}"))
        response = self.client.post(reverse("teams:edit", args=[self.team.pk]), {
            "name": "صقور", "city": "الرياض", "sport": "football", "max_members": 5, "is_public": "on"})
        self.assertContains(response, "6 لاعب")


class InvitationTests(TeamBase):
    def test_vice_invites_player_cannot(self):
        invite(self.team, by=self.vice, player=self.outsider)
        with self.assertRaises(TeamError):
            invite(self.team, by=self.player, player=make_user("z"))

    def test_accept_notifies_leaders(self):
        item = invite(self.team, by=self.captain, player=self.outsider)
        with self.captureOnCommitCallbacks(execute=True):
            answer_invite(item, by=self.outsider, accept=True)
        self.assertTrue(self.team.is_member(self.outsider))
        for leader in (self.captain, self.vice):
            self.assertTrue(Notification.objects.filter(user=leader, event="team.joined").exists())
        self.assertFalse(Notification.objects.filter(user=self.player, event="team.joined").exists())

    def test_reject_notifies_inviter(self):
        item = invite(self.team, by=self.vice, player=self.outsider)
        with self.captureOnCommitCallbacks(execute=True):
            answer_invite(item, by=self.outsider, accept=False)
        item.refresh_from_db()
        self.assertEqual(item.status, Invite.Status.DECLINED)
        self.assertTrue(Notification.objects.filter(user=self.vice, event="team.declined").exists())
        self.assertFalse(self.team.is_member(self.outsider))

    def test_duplicates(self):
        invite(self.team, by=self.captain, player=self.outsider)
        with self.assertRaisesMessage(TeamError, "من قبل"):
            invite(self.team, by=self.vice, player=self.outsider)
        with self.assertRaisesMessage(TeamError, "عضو"):
            invite(self.team, by=self.captain, player=self.player)

    def test_cancelled_invite_cannot_be_accepted(self):
        item = invite(self.team, by=self.captain, player=self.outsider)
        with self.assertRaises(TeamError):
            cancel_invite(item, by=self.player)
        cancel_invite(item, by=self.vice)
        with self.assertRaisesMessage(TeamError, "انلغت"):
            answer_invite(item, by=self.outsider, accept=True)

    def test_squad_size_enforced_on_invite_accept_and_join(self):
        Team.objects.filter(pk=self.team.pk).update(max_members=5, is_open=True)
        self.team.refresh_from_db()
        early = invite(self.team, by=self.captain, player=self.outsider)
        Membership.objects.create(team=self.team, player=make_user("f1"))
        Membership.objects.create(team=self.team, player=make_user("f2"))
        with self.assertRaisesMessage(TeamError, "الحد"):
            invite(self.team, by=self.captain, player=make_user("late"))
        with self.assertRaisesMessage(TeamError, "اكتمل"):
            answer_invite(early, by=self.outsider, accept=True)
        with self.assertRaisesMessage(TeamError, "مكتمل"):
            join_open_team(self.team, make_user("walkin"))

    def test_inactive_team_cannot_invite(self):
        set_active(self.team, by=self.captain, active=False)
        with self.assertRaisesMessage(TeamError, "موقوف"):
            invite(self.team, by=self.captain, player=self.outsider)


class LeadershipTests(TeamBase):
    def test_removal_rules(self):
        with self.assertRaises(TeamError):
            remove_member(self.team, by=self.player, player=self.vice)
        with self.assertRaisesMessage(TeamError, "القائد"):
            remove_member(self.team, by=self.vice, player=self.captain)
        other_vice = make_user("vice2")
        Membership.objects.create(team=self.team, player=other_vice, role=Role.VICE)
        with self.assertRaisesMessage(TeamError, "اللاعبين بس"):
            remove_member(self.team, by=self.vice, player=other_vice)
        remove_member(self.team, by=self.vice, player=self.player)
        self.assertFalse(self.team.is_member(self.player))
        remove_member(self.team, by=self.captain, player=other_vice)

    def test_roles_only_by_captain(self):
        with self.assertRaises(TeamError):
            set_role(self.team, by=self.vice, player=self.player, role=Role.VICE)
        with self.captureOnCommitCallbacks(execute=True):
            set_role(self.team, by=self.captain, player=self.player, role=Role.VICE)
        self.assertEqual(self.role(self.player), Role.VICE)
        self.assertTrue(Notification.objects.filter(user=self.player, event="team.vice").exists())
        with self.assertRaisesMessage(TeamError, "القائد"):
            set_role(self.team, by=self.captain, player=self.captain, role=Role.PLAYER)

    def test_captain_handover_keeps_exactly_one_captain(self):
        make_captain(self.team, by=self.captain, player=self.player)
        self.team.refresh_from_db()
        self.assertEqual(self.team.captain, self.player)
        self.assertEqual(self.role(self.player), Role.CAPTAIN)
        self.assertEqual(self.role(self.captain), Role.VICE)
        self.assertEqual(Membership.objects.filter(team=self.team, role=Role.CAPTAIN).count(), 1)
        with self.assertRaises(TeamError):
            make_captain(self.team, by=self.captain, player=self.vice)  # no longer captain

    def test_last_captain_protection(self):
        with self.assertRaisesMessage(TeamError, "سلّم القيادة"):
            leave_team(self.team, self.captain)
        with self.assertRaises(TeamError):
            remove_member(self.team, by=self.captain, player=self.captain)
        with self.assertRaises(TeamError):
            make_captain(self.team, by=self.captain, player=self.outsider)
        self.assertEqual(Membership.objects.filter(team=self.team, role=Role.CAPTAIN).count(), 1)

    def test_member_view_actions(self):
        self.client.force_login(self.player)
        self.client.post(reverse("teams:member", args=[self.team.pk, self.vice.pk]), {"action": "remove"})
        self.assertTrue(self.team.is_member(self.vice))
        self.client.force_login(self.captain)
        self.client.post(reverse("teams:member", args=[self.team.pk, self.player.pk]), {"action": "vice", "next": "members"})
        self.assertEqual(self.role(self.player), Role.VICE)


class VisibilityTests(TeamBase):
    def test_private_team_hidden_from_outsiders(self):
        Team.objects.filter(pk=self.team.pk).update(is_public=False)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.team.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(reverse("teams:members", args=[self.team.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("teams:discover")), "صقور")
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(self.team.get_absolute_url()).status_code, 200)

    def test_dashboard_for_members(self):
        self.client.force_login(self.outsider)
        self.assertRedirects(self.client.get(reverse("teams:dashboard", args=[self.team.pk])), self.team.get_absolute_url())
        self.client.force_login(self.vice)
        response = self.client.get(reverse("teams:dashboard", args=[self.team.pk]))
        self.assertContains(response, "ادعُ لاعبين")
        self.client.force_login(self.player)
        self.assertNotContains(self.client.get(reverse("teams:dashboard", args=[self.team.pk])), "ادعُ لاعبين")

    def test_discover_filters(self):
        create_team(captain=make_user("c2"), name="نمور", city="جدة", wanted_positions=["gk"], is_open=True)
        response = self.client.get(reverse("teams:discover"), {"city": "جدة", "position": "gk", "open": "1"})
        self.assertContains(response, "نمور")
        self.assertNotContains(response, "صقور")

    def test_invitations_page(self):
        invite(self.team, by=self.captain, player=self.outsider)
        self.client.force_login(self.outsider)
        self.assertContains(self.client.get(reverse("teams:invites")), "صقور")

    def test_deactivate_blocked_while_in_a_tournament(self):
        from tournaments.models import Entry, Tournament

        organizer = make_user("org", User.Role.ORGANIZER)
        today = timezone.localdate()
        cup = Tournament.objects.create(name="كأس", organizer=organizer, city="الرياض", status=Tournament.Status.OPEN,
                                        starts_on=today + timedelta(days=9), registration_closes=today + timedelta(days=3))
        Entry.objects.create(tournament=cup, team=self.team, registered_by=self.captain)
        with self.assertRaisesMessage(TeamError, "بطولة"):
            set_active(self.team, by=self.captain, active=False)
        with self.assertRaises(TeamError):
            set_active(self.team, by=self.vice, active=False)
