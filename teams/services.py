"""Teams: founding, membership, leadership and invitations.

Roles: the captain (Team.captain, with a role=captain membership) owns the team and can do everything; vice
captains help with invitations and remove ordinary players; players can view, answer invitations and leave.
Every rule is checked here, not just in templates. Notifications go out after the change is committed.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications import routing
from notifications.models import Notification
from notifications.services import after_commit, notify, notify_many

from .models import SQUAD_LIMIT, Invite, Membership, Team

MAX_MEMBERS = SQUAD_LIMIT
Role = Membership.Role


class TeamError(Exception):
    pass


def _check_player_account(user, message="الفرق للاعبين. سجّل بحساب لاعب."):
    """Only player accounts found, join or get invited to teams; the other account types have their own desks."""
    if user.is_stadium_owner:
        raise TeamError(message)
    if user.is_scout:
        raise TeamError("حساب الكشّاف لاكتشاف المواهب، ما ينضم للفرق.")
    if user.has_own_desk:
        raise TeamError("الفرق للاعبين. حساب المنظم ومقدم الخدمة يديرون شغلهم من لوحتهم.")


def _lock(team):
    return Team.objects.select_for_update().get(pk=team.pk)


def _require_active(team):
    if not team.is_active:
        raise TeamError("الفريق موقوف. القائد يقدر يرجّعه من إعدادات الفريق.")


def leaders(team):
    return [m.player for m in team.memberships.filter(role__in=[Role.CAPTAIN, Role.VICE]).select_related("player")]


def members(team):
    return [m.player for m in team.memberships.select_related("player")]


# ---- founding and editing ----

def create_team(*, captain, team=None, **fields):
    """Found a team (an unsaved Team, e.g. from a form, or field values); the founder is its captain and first member."""
    _check_player_account(captain)
    team = team or Team(**fields)
    team.captain = captain
    team.created_by = captain
    with transaction.atomic():
        team.save()
        Membership.objects.create(team=team, player=captain, role=Role.CAPTAIN)
    return team


NOTICE_FIELDS = {"name": "الاسم", "city": "المدينة", "is_public": "الظهور", "is_open": "طريقة الانضمام", "formation": "التشكيلة"}


def update_team(team, *, by, changed=()):
    """Save a team edited by its captain (the form already validated it) and tell the squad what changed."""
    if not team.is_captain(by):
        raise TeamError("تعديل بيانات الفريق للقائد بس.")
    count = team.memberships.count()
    if team.max_members < count:
        raise TeamError(f"في الفريق {count} لاعب، ما تقدر تخلي الحد أقل منهم.")
    team.save()
    labels = [NOTICE_FIELDS[f] for f in changed if f in NOTICE_FIELDS]
    if labels:
        after_commit(lambda: notify_many(
            members(team), Notification.Kind.TEAM, f"تحديث في {team}", f"القائد غيّر: {'، '.join(labels)}.",
            team.get_absolute_url(), exclude=[by], event="team.updated",
        ))
    return team


def set_active(team, *, by, active):
    """The captain pauses or brings back a team. A paused team is hidden and can't invite or register."""
    from tournaments.models import Entry, Tournament

    if not team.is_captain(by) and not by.is_staff:
        raise TeamError("إيقاف الفريق للقائد بس.")
    if not active:
        busy = Entry.objects.filter(team=team, status__in=Entry.ACTIVE).exclude(
            tournament__status__in=[Tournament.Status.FINISHED, Tournament.Status.CANCELLED])
        if busy.exists():
            raise TeamError("الفريق مسجّل في بطولة ما خلصت. انسحب منها أول أو انتظر لين تنتهي.")
    with transaction.atomic():
        team.is_active = active
        team.save(update_fields=["is_active"])
        if not active:
            team.invites.filter(status=Invite.Status.PENDING).update(status=Invite.Status.CANCELLED, answered_at=timezone.now())
    title = f"{team} رجع نشط 💪" if active else f"{team} موقوف مؤقتًا"
    after_commit(lambda: notify_many(members(team), Notification.Kind.TEAM, title, "قرار من قائد الفريق.", team.get_absolute_url(),
                                     exclude=[by], event="team.active" if active else "team.paused"))
    return team


# ---- invitations ----

def invite(team, *, by, player):
    if not team.is_leader(by):
        raise TeamError("الدعوات من القائد أو نائبه بس.")
    _require_active(team)
    _check_player_account(player, "هالحساب لمالك ملعب، ما ينضم للفرق.")
    if not player.is_active:
        raise TeamError("هالحساب موقوف.")
    if team.is_member(player):
        raise TeamError(f"{player} عضو في الفريق من قبل.")
    if team.is_full:
        raise TeamError(f"الفريق وصل الحد ({team.max_members} لاعب).")
    try:
        with transaction.atomic():
            item = Invite.objects.create(team=team, invited=player, invited_by=by)
    except IntegrityError:
        raise TeamError(f"أرسلت دعوة لـ{player} من قبل، وتنتظر رده.")
    after_commit(lambda: notify(
        player, Notification.Kind.TEAM, f"فريق {team} يبونك معهم، وش تقول؟ 🤝",
        f"{by} يدعوك تنضم لفريق {team}.", "/teams/invites/",
        key=f"team-invite-{item.pk}", event="team.invite",
        details=[("الفريق", team), ("المدينة", team.city), ("القائد", team.captain), ("عدد الأعضاء", team.memberships.count()),
                 ("الرد", "اقبل أو ارفض من صفحة دعواتك.")],
        email=(f"دعوة لفريق {team}", [f"{by} يدعوك تنضم لفريق {team} في {team.city}.", "تقدر تقبل أو ترفض من صفحة دعواتك في تقسيمة."], "شوف الدعوة"),
    ))
    return item


def cancel_invite(item, *, by):
    if not item.team.is_leader(by):
        raise TeamError("إلغاء الدعوات للقائد أو نائبه.")
    if item.status != Invite.Status.PENDING:
        raise TeamError("الدعوة مو معلّقة.")
    item.status = Invite.Status.CANCELLED
    item.answered_at = timezone.now()
    item.save(update_fields=["status", "answered_at"])
    return item


def answer_invite(item, *, by, accept, now=None):
    if item.invited_id != by.pk:
        raise TeamError("هالدعوة مو لك.")
    with transaction.atomic():
        item = Invite.objects.select_for_update().get(pk=item.pk)
        if item.status != Invite.Status.PENDING:
            raise TeamError("رديت على هالدعوة من قبل." if item.status in (Invite.Status.ACCEPTED, Invite.Status.DECLINED)
                            else "هالدعوة انلغت.")
        team = _lock(item.team)
        if accept:
            _require_active(team)
            if team.memberships.count() >= team.max_members:
                raise TeamError(f"الفريق اكتمل ({team.max_members} لاعب). كلّم القائد.")
            Membership.objects.get_or_create(team=team, player=by)
        item.status = Invite.Status.ACCEPTED if accept else Invite.Status.DECLINED
        item.answered_at = now or timezone.now()
        item.save(update_fields=["status", "answered_at"])
    if accept:
        after_commit(lambda: notify_many(
            leaders(team), Notification.Kind.TEAM, "أبشر! صار عندكم لاعب جديد 💪", f"{by} قبل الدعوة وصار واحد من {team}.",
            team.get_absolute_url(), key=f"team-joined-{team.pk}-{item.pk}", event="team.joined"))
    else:
        after_commit(lambda: notify(
            item.invited_by, Notification.Kind.TEAM, f"{by} اعتذر عن دعوة {team}", "تقدر تدعو لاعب ثاني.",
            team.get_absolute_url(), key=f"team-declined-{item.pk}", event="team.declined"))
    return item


def join_open_team(team, player):
    _check_player_account(player)
    with transaction.atomic():
        team = _lock(team)
        if not team.is_open:
            raise TeamError("هالفريق ينضم له بالدعوة بس.")
        _require_active(team)
        if team.memberships.count() >= team.max_members:
            raise TeamError("الفريق مكتمل.")
        _, created = Membership.objects.get_or_create(team=team, player=player)
        if not created:
            raise TeamError("أنت عضو في الفريق من قبل.")
        Invite.objects.filter(team=team, invited=player, status=Invite.Status.PENDING).update(
            status=Invite.Status.ACCEPTED, answered_at=timezone.now())
    after_commit(lambda: notify_many(
        leaders(team), Notification.Kind.TEAM, "أبشر! صار عندكم لاعب جديد 💪", f"{player} صار واحد من {team}.",
        team.get_absolute_url(), event="team.joined"))


# ---- leaving and removing ----

def leave_team(team, player):
    if team.is_captain(player):
        raise TeamError("أنت القائد. سلّم القيادة لعضو ثاني قبل ما تطلع.")
    deleted, _ = Membership.objects.filter(team=team, player=player).delete()
    if not deleted:
        raise TeamError("أنت مو عضو في هالفريق.")
    after_commit(lambda: routing.team_member_left(team, player))


def remove_member(team, *, by, player):
    by_membership = team.membership_of(by)
    if not by_membership or not by_membership.is_leader:
        raise TeamError("إدارة الأعضاء للقائد أو نائبه بس.")
    if player.pk == by.pk:
        raise TeamError("ما تقدر تشيل نفسك. سلّم القيادة أول." if by_membership.role == Role.CAPTAIN
                        else "تقدر تطلع من الفريق من زر المغادرة.")
    target = team.membership_of(player)
    if target is None:
        raise TeamError("هاللاعب مو في الفريق.")
    if target.role == Role.CAPTAIN:
        raise TeamError("ما ينشال القائد. القيادة تنتقل منه بس.")
    if by_membership.role == Role.VICE and target.role != Role.PLAYER:
        raise TeamError("نائب القائد يشيل اللاعبين بس، مو نواب القائد.")
    target.delete()
    after_commit(lambda: routing.team_member_removed(team, player, by))


# ---- leadership ----

def set_role(team, *, by, player, role):
    """The captain names or drops a vice captain."""
    if role not in (Role.VICE, Role.PLAYER):
        raise TeamError("الدور غير معروف.")
    if not team.is_captain(by):
        raise TeamError("توزيع الأدوار للقائد بس.")
    target = team.membership_of(player)
    if target is None:
        raise TeamError("هاللاعب مو في الفريق.")
    if target.role == Role.CAPTAIN:
        raise TeamError("القائد ما يتغير دوره إلا بتسليم القيادة لغيره.")
    if target.role == role:
        return target
    target.role = role
    target.save(update_fields=["role"])
    if role == Role.VICE:
        after_commit(lambda: notify(player, Notification.Kind.TEAM, f"صرت نائب قائد {team} 🎖️",
                                    f"{by} اختارك نائب للقائد. تقدر تدعو لاعبين وتساعد في إدارة الفريق.", team.get_absolute_url(),
                                    event="team.vice"))
    return target


def make_captain(team, *, by, player):
    """Hand the captaincy over. The team always has exactly one captain; the old one stays on as vice captain."""
    if not team.is_captain(by) and not by.is_staff:
        raise TeamError("القائد بس يقدر يسلّم القيادة.")
    with transaction.atomic():
        team = _lock(team)
        new = team.memberships.filter(player=player).first()
        if new is None:
            raise TeamError("القائد الجديد لازم يكون عضو في الفريق.")
        if new.player_id == team.captain_id:
            return team
        if not player.is_active:
            raise TeamError("هالحساب موقوف، ما يصير قائد.")
        team.memberships.filter(player_id=team.captain_id).update(role=Role.VICE)
        new.role = Role.CAPTAIN
        new.save(update_fields=["role"])
        team.captain = player
        team.save(update_fields=["captain"])
    after_commit(lambda: notify(player, Notification.Kind.TEAM, f"الشارة لك! صرت قائد {team} 🎖️", f"{by} سلّمك قيادة الفريق.",
                                team.get_absolute_url(), event="team.captain"))
    return team
