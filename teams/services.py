from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications.models import Notification
from notifications import routing
from notifications.services import notify

from .models import Invite, Membership, Team

MAX_MEMBERS = 30


class TeamError(Exception):
    pass


def create_team(*, captain, team=None, **fields):
    """Found a team (an unsaved Team, e.g. from a form, or field values); the founder is its captain and first member."""
    if captain.is_stadium_owner:
        raise TeamError("الفرق للاعبين. سجّل بحساب لاعب.")
    team = team or Team(**fields)
    team.captain = captain
    with transaction.atomic():
        team.save()
        Membership.objects.create(team=team, player=captain)
    return team


def invite(team, *, by, player):
    if not team.is_captain(by):
        raise TeamError("الدعوات من قائد الفريق بس.")
    if player.is_stadium_owner:
        raise TeamError("هالحساب لمالك ملعب، ما ينضم للفرق.")
    if team.is_member(player):
        raise TeamError(f"{player} عضو في الفريق من قبل.")
    if team.memberships.count() >= MAX_MEMBERS:
        raise TeamError(f"الفريق وصل الحد ({MAX_MEMBERS} لاعب).")
    try:
        with transaction.atomic():
            item = Invite.objects.create(team=team, invited=player, invited_by=by)
    except IntegrityError:
        raise TeamError(f"أرسلت دعوة لـ{player} من قبل، وتنتظر رده.")
    notify(
        player, Notification.Kind.TEAM, f"فريق {team} يبونك معهم، وش تقول؟ 🤝",
        f"{by} يدعوك تنضم لفريق {team}.", "/me/#invites",
        details=[("الفريق", team), ("المدينة", team.city), ("القائد", by), ("عدد الأعضاء", team.memberships.count()),
                 ("الرد", "اقبل أو ارفض من لوحتك.")],
        email=(f"دعوة لفريق {team}", [f"{by} يدعوك تنضم لفريق {team} في {team.city}.", "تقدر تقبل أو ترفض من لوحتك في كملنا."], "شوف الدعوة"),
    )
    return item


def answer_invite(item, *, by, accept, now=None):
    if item.invited_id != by.pk:
        raise TeamError("هالدعوة مو لك.")
    if item.status != Invite.Status.PENDING:
        raise TeamError("رديت على هالدعوة من قبل.")
    item.status = Invite.Status.ACCEPTED if accept else Invite.Status.DECLINED
    item.answered_at = now or timezone.now()
    with transaction.atomic():
        item.save(update_fields=["status", "answered_at"])
        if accept:
            Membership.objects.get_or_create(team=item.team, player=by)
    if accept:
        notify(item.team.captain, Notification.Kind.TEAM, "أبشر! صار عندكم لاعب جديد 💪", f"{by} قبل دعوتك وصار واحد من {item.team}.", item.team.get_absolute_url())
    return item


def join_open_team(team, player):
    if not team.is_open:
        raise TeamError("هالفريق ينضم له بالدعوة بس.")
    if player.is_stadium_owner:
        raise TeamError("الفرق للاعبين. سجّل بحساب لاعب.")
    if team.memberships.count() >= MAX_MEMBERS:
        raise TeamError("الفريق مكتمل.")
    _, created = Membership.objects.get_or_create(team=team, player=player)
    if not created:
        raise TeamError("أنت عضو في الفريق من قبل.")
    Invite.objects.filter(team=team, invited=player, status=Invite.Status.PENDING).update(status=Invite.Status.ACCEPTED, answered_at=timezone.now())
    notify(team.captain, Notification.Kind.TEAM, "أبشر! صار عندكم لاعب جديد 💪", f"{player} صار واحد من {team}.", team.get_absolute_url())


def leave_team(team, player):
    if team.is_captain(player):
        raise TeamError("أنت القائد. سلّم القيادة لعضو ثاني قبل ما تطلع.")
    deleted, _ = Membership.objects.filter(team=team, player=player).delete()
    if not deleted:
        raise TeamError("أنت مو عضو في هالفريق.")
    routing.team_member_left(team, player)


def remove_member(team, *, by, player):
    if not team.is_captain(by):
        raise TeamError("إدارة الأعضاء للقائد بس.")
    if player.pk == by.pk:
        raise TeamError("ما تقدر تشيل نفسك. سلّم القيادة أول.")
    if Membership.objects.filter(team=team, player=player).delete()[0]:
        routing.team_member_removed(team, player, by)


def make_captain(team, *, by, player):
    if not team.is_captain(by):
        raise TeamError("القائد بس يقدر يسلّم القيادة.")
    if not team.is_member(player):
        raise TeamError("القائد الجديد لازم يكون عضو في الفريق.")
    team.captain = player
    team.save(update_fields=["captain"])
    notify(player, Notification.Kind.TEAM, f"الشارة لك! صرت قائد {team} 🎖️", f"{by} سلّمك قيادة الفريق.", team.get_absolute_url())
