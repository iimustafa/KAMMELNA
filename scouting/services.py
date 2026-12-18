"""Everything that changes scouting data. Views call these; each checks permission itself."""
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications.models import Notification
from notifications import routing
from notifications.services import notify

from . import policy
from .models import (
    PlayerPrivacy, ScoutAuditLog, ScoutBlock, ScoutProfile, ScoutRequest, Watchlist, WatchEntry,
)


class ScoutError(Exception):
    pass


def audit(actor, action, target=None, detail=""):
    ScoutAuditLog.objects.create(actor=actor, action=action, target=target, detail=detail[:200])


def throttle(user, bucket, limit, seconds):
    """True when ``user`` has gone past ``limit`` actions of this kind in the window."""
    if not limit:
        return False
    key = f"scout:{bucket}:{user.pk}"
    if cache.add(key, 1, timeout=seconds):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:
        cache.set(key, 1, timeout=seconds)
        return False


# ---- Scout role ----

def activate(user, **fields):
    if not policy.can_become_scout(user):
        raise ScoutError("الكشافين لهم حساب خاص. سجّل حساب جديد واختر «كشّاف مواهب».")
    profile, created = ScoutProfile.objects.get_or_create(user=user, defaults={
        "display_name": fields.pop("display_name", "") or user.get_full_name() or user.username,
        # Scout accounts are verified as soon as they're created; staff can withdraw it from the admin.
        "verification": ScoutProfile.Verification.VERIFIED, "verified_at": timezone.now(), **fields})
    if not created and not profile.is_active:
        profile.is_active = True
        profile.save(update_fields=["is_active"])
    if created:
        Watchlist.objects.get_or_create(scout=user, name="قائمتي")
        audit(user, ScoutAuditLog.Action.ROLE_ON)
    return profile


def decide_verification(profile, *, by, approve, note=""):
    """Staff only: restore (approve) or withdraw (reject) a scout's verification. A scout whose verification is
    withdrawn can no longer find or contact players."""
    if not by.is_staff:
        raise ScoutError("التوثيق من إدارة تقسيمة بس.")
    profile.verification = ScoutProfile.Verification.VERIFIED if approve else ScoutProfile.Verification.REJECTED
    profile.verification_note = note[:250]
    profile.verified_at = timezone.now() if approve else None
    profile.verified_by = by if approve else None
    profile.save(update_fields=["verification", "verification_note", "verified_at", "verified_by"])
    audit(by, ScoutAuditLog.Action.VERIFIED if approve else ScoutAuditLog.Action.REJECTED, profile.user, note)
    notify(profile.user, Notification.Kind.SCOUT,
           "أبشر! حسابك صار موثّق ✅" if approve else "انوقف توثيق حسابك ككشّاف",
           note or ("تقدر تكتشف اللاعبين وتتواصل معهم من جديد." if approve else "تواصل مع إدارة تقسيمة لو عندك استفسار."),
           "/scouting/profile/")


# ---- Player privacy ----

def save_privacy(user, data):
    """``data``: field -> bool. Turning on discovery needs an adult date of birth in the profile."""
    if data.get("discoverable") and not policy.is_adult(user):
        raise ScoutError("الظهور للكشافين متاح بس لمن عمره ١٨ وفوق. حط تاريخ ميلادك في ملفك الشخصي.")
    privacy, _ = PlayerPrivacy.objects.get_or_create(user=user)
    changed = []
    for field, value in data.items():
        if getattr(privacy, field) != value:
            setattr(privacy, field, value)
            changed.append(f"{field}={'on' if value else 'off'}")
    if changed:
        privacy.save()
        audit(user, ScoutAuditLog.Action.PRIVACY, user, ", ".join(changed))
    return privacy


def block(player, scout_user):
    ScoutBlock.objects.get_or_create(player=player, scout=scout_user)
    ScoutRequest.objects.filter(player=player, scout=scout_user, status=ScoutRequest.Status.PENDING).update(
        status=ScoutRequest.Status.DECLINED, responded_at=timezone.now())
    audit(player, ScoutAuditLog.Action.BLOCK, scout_user)


def unblock(player, scout_user):
    ScoutBlock.objects.filter(player=player, scout=scout_user).delete()
    audit(player, ScoutAuditLog.Action.UNBLOCK, scout_user)


# ---- Watchlists ----

def _own_list(scout, watchlist):
    if watchlist.scout_id != scout.pk:
        audit(scout, ScoutAuditLog.Action.DENIED, detail=f"watchlist {watchlist.pk}")
        raise ScoutError("هالقائمة مو لك.")


def create_list(scout, name, description=""):
    name = name.strip()[:60]
    if not name:
        raise ScoutError("اكتب اسم للقائمة.")
    try:
        with transaction.atomic():
            wl = Watchlist.objects.create(scout=scout, name=name, description=description.strip()[:200])
    except IntegrityError:
        raise ScoutError("عندك قائمة بهالاسم.")
    audit(scout, ScoutAuditLog.Action.WATCHLIST, detail=f"create {wl.pk}")
    return wl


def rename_list(scout, watchlist, name, description=None):
    _own_list(scout, watchlist)
    name = name.strip()[:60]
    if not name:
        raise ScoutError("اكتب اسم للقائمة.")
    watchlist.name = name
    if description is not None:
        watchlist.description = description.strip()[:200]
    try:
        with transaction.atomic():
            watchlist.save()
    except IntegrityError:
        raise ScoutError("عندك قائمة بهالاسم.")


def delete_list(scout, watchlist):
    _own_list(scout, watchlist)
    audit(scout, ScoutAuditLog.Action.WATCHLIST, detail=f"delete {watchlist.pk}")
    watchlist.delete()


def add_player(scout, watchlist, player, priority=WatchEntry.Priority.MEDIUM):
    _own_list(scout, watchlist)
    if not policy.can_view(scout, player):
        audit(scout, ScoutAuditLog.Action.DENIED, player, "add to watchlist")
        raise ScoutError("هاللاعب مو متاح للكشافين.")
    entry, created = WatchEntry.objects.get_or_create(watchlist=watchlist, player=player, defaults={"priority": priority})
    if not created:
        raise ScoutError(f"اللاعب موجود في «{watchlist.name}» من قبل.")
    audit(scout, ScoutAuditLog.Action.WATCHLIST, player, f"add to {watchlist.pk}")
    return entry


def _own_entry(scout, entry):
    _own_list(scout, entry.watchlist)


def update_entry(scout, entry, *, priority=None, notes=None, notify_on=None):
    _own_entry(scout, entry)
    if priority in WatchEntry.Priority.values:
        entry.priority = priority
    if notes is not None:
        entry.notes = notes.strip()[:300]
    if notify_on is not None:
        entry.notify = notify_on
    entry.save()


def move_entry(scout, entry, target):
    _own_entry(scout, entry)
    _own_list(scout, target)
    if target.pk == entry.watchlist_id:
        return entry
    if WatchEntry.objects.filter(watchlist=target, player=entry.player_id).exists():
        entry.delete()  # already there: moving just removes it from the old list
        return None
    entry.watchlist = target
    entry.save(update_fields=["watchlist"])
    return entry


def remove_entry(scout, entry):
    _own_entry(scout, entry)
    audit(scout, ScoutAuditLog.Action.WATCHLIST, entry.player, f"remove from {entry.watchlist_id}")
    entry.delete()


# ---- Contact requests and trial invitations ----

def send_request(scout, player, kind, **fields):
    profile = policy.scout_profile(scout)
    if profile is None:
        raise ScoutError("فعّل دور الكشّاف أول.")
    what = "contact" if kind == ScoutRequest.Kind.CONTACT else "trial"
    if not policy.allowed(scout, player, what):
        audit(scout, ScoutAuditLog.Action.DENIED, player, f"{kind} request")
        raise ScoutError("اللاعب ما يستقبل هالنوع من الطلبات.")
    if throttle(scout, "requests", settings.SCOUT_REQUESTS_PER_DAY, 86400):
        raise ScoutError("وصلت حد الطلبات اليومي. جرّب بكرة.")
    if kind == ScoutRequest.Kind.TRIAL and fields.get("proposed_at") and fields["proposed_at"] <= timezone.now():
        raise ScoutError("الموعد المقترح لازم يكون بعد الحين.")
    expire_old()
    try:
        with transaction.atomic():
            request = ScoutRequest.objects.create(scout=scout, player=player, kind=kind,
                                                  organization=fields.pop("organization", "") or profile.organization, **fields)
    except IntegrityError:
        raise ScoutError("أرسلت له طلب من نفس النوع وللحين ما رد.")
    audit(scout, ScoutAuditLog.Action.REQUEST, player, kind)
    _announce_request(request, profile)
    return request


def _when(moment):
    from django.utils.formats import date_format

    moment = timezone.localtime(moment)
    return f"{date_format(moment, 'l j F Y')}، {date_format(moment, 'g:i A').replace('AM', 'ص').replace('PM', 'م')}"


def _announce_request(request, profile):
    """The player sees who is asking and why, the scout's message, and how to reach the scout. Nothing about
    the player goes the other way: the player decides whether to get in touch."""
    trial = request.kind == ScoutRequest.Kind.TRIAL
    name = profile.display_name
    who = name
    if trial:
        title = f"{name} يبيك تجرّب معهم ⚽"
        body = " · ".join(part for part in (request.title or request.get_trial_type_display(), request.organization) if part)
    else:
        title = f"{name} عينه عليك 👀"
        body = request.organization or "كشّاف مستقل"
    details = [
        ("الكشّاف", who),
        ("الجهة", request.organization),
        ("سبب التواصل", request.reason),
        ("نوع الدعوة", request.get_trial_type_display() if trial else ""),
        ("الفرصة", request.title),
        ("الموعد المقترح", _when(request.proposed_at) if request.proposed_at else ""),
        ("المكان", request.venue),
        ("الرسالة", request.message),
        ("تعليمات إضافية", request.instructions),
        ("طريقة التواصل مع الكشّاف", request.scout_contact),
        ("ملاحظة", "رقمك وإيميلك ما ينعطون للكشّاف. إذا تبي، تواصل معه أنت على طريقته، أو رد على الطلب من «الكشافين وخصوصيتي»."),
    ]
    notify(request.player, Notification.Kind.SCOUT, title, body, "/me/scouts/",
           key=f"scout-request-{request.pk}", event=f"scout.{request.kind}", details=details)


def expire_old(now=None):
    now = now or timezone.now()
    cutoff = now - timedelta(days=settings.SCOUT_REQUEST_EXPIRY_DAYS)
    ScoutRequest.objects.filter(status=ScoutRequest.Status.PENDING, created_at__lt=cutoff).update(status=ScoutRequest.Status.EXPIRED)
    ScoutRequest.objects.filter(status=ScoutRequest.Status.PENDING, kind=ScoutRequest.Kind.TRIAL,
                                proposed_at__lt=now).update(status=ScoutRequest.Status.EXPIRED)


RESPONSE_TITLES = {  # (is a trial, accepted)
    (False, True): "أبشر! اللاعب وافق يتواصل معك 🤝",
    (False, False): "اللاعب اعتذر عن التواصل هالمرة",
    (True, True): "ممتاز! اللاعب وافق على فرصة التجربة 🔥",
    (True, False): "اللاعب اعتذر عن فرصة التجربة",
}


def respond(player, request, accept):
    if request.player_id != player.pk:
        audit(player, ScoutAuditLog.Action.DENIED, request.scout, f"respond {request.pk}")
        raise ScoutError("هالطلب مو لك.")
    expire_old()
    request.refresh_from_db()
    if request.status != ScoutRequest.Status.PENDING:
        raise ScoutError("هالطلب ما عاد ينتظر رد.")
    request.status = ScoutRequest.Status.ACCEPTED if accept else ScoutRequest.Status.DECLINED
    request.responded_at = timezone.now()
    request.save(update_fields=["status", "responded_at"])
    audit(player, ScoutAuditLog.Action.RESPONSE, request.scout, request.status)
    name = player.get_full_name() or player.username
    notify(request.scout, Notification.Kind.SCOUT,
           RESPONSE_TITLES[(request.kind == ScoutRequest.Kind.TRIAL, accept)],
           f"{name} — بيكلّمك على طريقة التواصل اللي كتبتها." if accept else f"{name} — فيه مواهب غيره في «اكتشاف».",
           "/scouting/requests/", event=f"scout.{request.kind}.{request.status}", details=[
               ("اللاعب", name),
               ("الطلب", request.title or request.reason or request.get_kind_display()),
               ("أرسلته", _when(request.created_at)),
               ("طريقة التواصل اللي كتبتها", request.scout_contact if accept else ""),
           ])


def cancel_request(scout, request):
    if request.scout_id != scout.pk:
        raise ScoutError("هالطلب مو لك.")
    if request.status != ScoutRequest.Status.PENDING:
        raise ScoutError("ما تقدر تلغي طلب انرد عليه.")
    request.status = ScoutRequest.Status.CANCELLED
    request.save(update_fields=["status"])


def report(player, request, reason):
    if request.player_id != player.pk:
        raise ScoutError("هالطلب مو لك.")
    request.reported, request.report_reason = True, reason.strip()[:250] or "بدون سبب"
    if request.status == ScoutRequest.Status.PENDING:
        request.status, request.responded_at = ScoutRequest.Status.DECLINED, timezone.now()
    request.save(update_fields=["reported", "report_reason", "status", "responded_at"])
    block(player, request.scout)
    audit(player, ScoutAuditLog.Action.REPORT, request.scout, request.report_reason)
    routing.scout_reported(request)
