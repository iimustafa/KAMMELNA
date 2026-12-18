"""Match rules: opening a booking to players, joining, the waiting list, check-in, ratings and MVP votes."""
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.formats import date_format

from bookings.models import Booking
from notifications.models import Notification
from notifications import routing
from notifications.services import notify

from .models import Match, MvpVote, Participant, PlayerRating


class MatchError(Exception):
    pass


def when(match):
    start = timezone.localtime(match.start)
    hour = date_format(start, "g:i A").replace("AM", "ص").replace("PM", "م")
    return f"{date_format(start, 'l j F')}، {hour}"


def match_facts(match, *extra):
    """The match at a glance, for the notification center."""
    joined = match.participants.filter(status=Participant.Status.JOINED).count()
    return [
        ("المباراة", match.display_title),
        ("الملعب", f"{match.stadium} — {match.stadium.city}، {match.stadium.district}"),
        ("الموعد", when(match)),
        ("المستوى", match.get_level_display()),
        ("اللاعبين", f"{joined} من {match.capacity}"),
        ("الرسوم", f"{match.fee.normalize():f} ر.س" if match.fee else "مجانية"),
        ("المنظم", match.organizer),
        *extra,
    ]


def _overlapping_entry(player, match):
    return (
        Participant.objects.filter(player=player, status=Participant.Status.JOINED, match__status=Match.Status.OPEN)
        .exclude(match=match)
        .filter(match__start__lt=match.end, match__end__gt=match.start)
        .select_related("match", "match__stadium")
        .first()
    )


# ---- Organizer ----

def open_match(*, booking, by, title="", level="any", capacity=None, fee=0, description="", team=None, now=None):
    """Open a confirmed booking as a match, with the organizer as its first player.

    A booking has one match at most. If its match was cancelled, that same match is opened again from scratch:
    its old player list is cleared, so it starts with the organizer alone, and its link keeps working for
    the players who were told about the cancellation.
    """
    now = now or timezone.now()
    if booking.player_id != by.pk:
        raise MatchError("تقدر تفتح مباراة من حجزك أنت بس.")
    if not booking.is_confirmed:
        raise MatchError("لازم يكون الحجز مؤكد قبل ما تفتحه للاعبين.")
    if booking.start <= now:
        raise MatchError("وقت الحجز بدأ أو خلص.")
    if Match.objects.filter(booking=booking, status=Match.Status.OPEN).exists():
        raise MatchError("هالحجز مفتوح كمباراة من قبل.")
    if team is not None and not team.is_member(by):
        raise MatchError("تقدر تربط المباراة بفريق أنت عضو فيه بس.")
    capacity = capacity or booking.stadium.players
    fields = {"title": title.strip(), "level": level, "capacity": capacity, "fee": fee,
              "description": description.strip(), "team": team}
    with transaction.atomic():
        match = Match.objects.select_for_update().filter(booking=booking).first()
        if match is None:
            match = Match.objects.create(
                booking=booking, organizer=by, stadium=booking.stadium, start=booking.start, end=booking.end, **fields,
            )
        else:
            if match.is_open:  # opened by another request in the meantime
                raise MatchError("هالحجز مفتوح كمباراة من قبل.")
            # Reopen the cancelled match as a new one. It never started (the booking is still ahead),
            # so it has no ratings or votes; only its old player list goes.
            match.participants.all().delete()
            for name, value in fields.items():
                setattr(match, name, value)
            match.organizer, match.status, match.cancel_reason = by, Match.Status.OPEN, ""
            match.save()
        Participant.objects.create(match=match, player=by, status=Participant.Status.JOINED, queued_at=now)
    return match


def cancel_match(match, *, reason="", cause="لأن حجز الملعب انلغى"):
    """Called when the booking behind a match is cancelled or rejected: everyone who joined hears about it."""
    if not match.is_open:
        return
    match.status = Match.Status.CANCELLED
    match.cancel_reason = reason[:250]
    match.save(update_fields=["status", "cancel_reason"])
    from market.services import event_cancelled

    event_cancelled(match=match, reason=reason)
    gone = (Participant.Status.LEFT, Participant.Status.REMOVED)
    for entry in match.participants.exclude(player=match.organizer).exclude(status__in=gone).select_related("player"):
        notify(
            entry.player, Notification.Kind.MATCH, "للأسف المباراة انلغت، نعوضها بغيرها ❌",
            f"{match.display_title} يوم {when(match)} انلغت {cause}.", match.get_absolute_url(),
            email=("للأسف المباراة انلغت", [f"نعتذر، {match.display_title} في {match.stadium} يوم {when(match)} انلغت {cause}.",
                                      *([f"السبب: {reason}"] if reason else []),
                                      "دوّر مباراة ثانية من تقسيمة."], "دوّر مباراة"),
        )


def _organizer_only(match, by, now):
    if by.pk != match.organizer_id:
        raise MatchError("هذا للمنظم بس.")
    if not match.is_open:
        raise MatchError("هالمباراة انلغت.")
    if match.has_started(now):
        raise MatchError("المباراة بدأت، ما تقدر تعدّل عليها.")


def _promote_waiting(match, slots):
    promoted = []
    for entry in match.participants.filter(status=Participant.Status.WAITING).order_by("queued_at", "pk")[:max(slots, 0)]:
        entry.status = Participant.Status.JOINED
        entry.save(update_fields=["status"])
        promoted.append(entry)
    return promoted


def _announce_promotions(match, promoted):
    for entry in promoted:
        notify(
            entry.player, Notification.Kind.WAITLIST, "يا سلام! طلعت من الدكة للملعب 🎉",
            f"فضى مكان في {match.display_title} يوم {when(match)}، وصرت من اللاعبين.", match.get_absolute_url(),
            email=("يا سلام! طلعت من الدكة للملعب", [
                f"فضى مكان في {match.display_title}، وأنت الحين من اللاعبين.",
                f"الملعب: {match.stadium}", f"الموعد: {when(match)}",
                "ما تقدر تحضر؟ انسحب من صفحة المباراة عشان ياخذ مكانك غيرك.",
            ], "افتح المباراة"),
            sms=f"فضى مكان لك في {match.display_title} بـ{match.stadium} يوم {when(match)}. صرت من اللاعبين!",
        )


def update_match(match, *, by, title="", level="any", capacity, fee=0, description="", now=None):
    now = now or timezone.now()
    with transaction.atomic():
        match = Match.objects.select_for_update().get(pk=match.pk)
        _organizer_only(match, by, now)
        joined = match.participants.filter(status=Participant.Status.JOINED).count()
        if capacity < joined:
            raise MatchError(f"فيه {joined} لاعب منضمين، ما تقدر تخلي العدد أقل منهم. استبعد أحد أول.")
        labels = {"title": "الاسم", "level": "المستوى", "capacity": "عدد اللاعبين", "fee": "الرسوم", "description": "الوصف"}
        new = {"title": title.strip(), "level": level, "capacity": capacity, "fee": fee, "description": description.strip()}
        changed = [labels[name] for name, value in new.items() if getattr(match, name) != value]
        match.title, match.level, match.capacity = title.strip(), level, capacity
        match.fee, match.description = fee, description.strip()
        match.save(update_fields=["title", "level", "capacity", "fee", "description"])
        promoted = _promote_waiting(match, capacity - joined)
    _announce_promotions(match, promoted)
    routing.match_updated(match, changed)
    return match, promoted


def organizer_cancel(match, *, by, reason="", now=None):
    now = now or timezone.now()
    _organizer_only(match, by, now)
    cancel_match(match, reason=reason.strip(), cause="لأن المنظم ألغاها")
    return match


def remove_player(match, entry, *, by, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        match = Match.objects.select_for_update().get(pk=match.pk)
        _organizer_only(match, by, now)
        entry = Participant.objects.select_related("player").get(pk=entry.pk, match=match)
        if entry.player_id == match.organizer_id:
            raise MatchError("ما تقدر تستبعد نفسك.")
        if entry.status not in (Participant.Status.JOINED, Participant.Status.WAITING):
            raise MatchError("هاللاعب مو مسجّل في المباراة.")
        was_joined = entry.is_joined
        entry.status, entry.side = Participant.Status.REMOVED, ""
        entry.save(update_fields=["status", "side"])
        promoted = _promote_waiting(match, 1) if was_joined else []
    notify(
        entry.player, Notification.Kind.MATCH, "هالمرة ما ضبطت، جرّب مباراة ثانية يا كابتن",
        f"المنظم شالك من {match.display_title} يوم {when(match)}.", match.get_absolute_url(),
    )
    _announce_promotions(match, promoted)
    return entry


def booking_gone(booking):
    match = Match.objects.filter(booking=booking).first()
    if match:
        cancel_match(match, reason=booking.cancel_reason)


# ---- Players ----

def join_match(match, player, now=None):
    now = now or timezone.now()
    if player.is_stadium_owner:
        raise MatchError("حساب مالك الملعب للإدارة بس. سجّل بحساب لاعب عشان تلعب.")
    if player.is_scout:
        raise MatchError("حساب الكشّاف لاكتشاف المواهب بس. تقدر تتابع المباراة، وعشان تلعب سجّل بحساب لاعب.")
    with transaction.atomic():
        match = Match.objects.select_for_update().get(pk=match.pk)
        if not match.is_open:
            raise MatchError("هالمباراة انلغت.")
        if match.has_started(now):
            raise MatchError("المباراة بدأت أو خلصت.")
        entry = Participant.objects.filter(match=match, player=player).first()
        if entry and entry.status == Participant.Status.REMOVED:
            raise MatchError("المنظم شالك من هالمباراة، ما تقدر ترجع لها.")
        if entry and entry.status != Participant.Status.LEFT:
            raise MatchError("أنت مسجّل في هالمباراة من قبل.")
        clash = _overlapping_entry(player, match)
        if clash:
            raise MatchError(f"عندك مباراة ثانية بنفس الوقت في {clash.match.stadium}.")
        joined = match.participants.filter(status=Participant.Status.JOINED).count()
        status = Participant.Status.JOINED if joined < match.capacity else Participant.Status.WAITING
        if entry:
            entry.status, entry.queued_at, entry.side, entry.no_show, entry.checked_in_at = status, now, "", False, None
            entry.save(update_fields=["status", "queued_at", "side", "no_show", "checked_in_at"])
        else:
            entry = Participant.objects.create(match=match, player=player, status=status, queued_at=now)

    if entry.is_joined:
        notify(
            player, Notification.Kind.MATCH, "أنت في التشكيلة! جهّز نفسك ⚽",
            f"{match.display_title} في {match.stadium} يوم {when(match)}.", match.get_absolute_url(),
            email=("أنت في التشكيلة! جهّز نفسك", [
                f"أنت الحين ضمن لاعبي {match.display_title}.",
                f"الملعب: {match.stadium} — {match.stadium.city}، {match.stadium.district}",
                f"الموعد: {when(match)}",
                f"رسوم المشاركة: {match.fee.normalize():f} ر.س" if match.fee else "المشاركة مجانية.",
                "رمز الحضور (QR) تلقاه في صفحة المباراة، ورّه للمنظم أول ما توصل.",
            ], "افتح المباراة"),
            event="match.joined", details=match_facts(match, ("عن المباراة", match.description),
                                                     ("الحضور", "رمز الحضور (QR) في صفحة المباراة، ورّه للمنظم أول ما توصل.")),
        )
    else:
        notify(
            player, Notification.Kind.WAITLIST, "فيه لاعب مدفّي الدكة ينتظر يدخل ⏳",
            f"{match.display_title} مكتملة، وأنت رقم {entry.waiting_position()} في الانتظار. أول ما يفضى مكان تدخل.", match.get_absolute_url(),
            event="match.waiting", details=match_facts(match, ("ترتيبك في الانتظار", entry.waiting_position())),
        )
    routing.match_joined(match, entry)
    return entry


def leave_match(match, player, now=None):
    now = now or timezone.now()
    promoted = None
    with transaction.atomic():
        match = Match.objects.select_for_update().get(pk=match.pk)
        entry = Participant.objects.filter(
            match=match, player=player, status__in=(Participant.Status.JOINED, Participant.Status.WAITING),
        ).first()
        if entry is None:
            raise MatchError("أنت مو مسجّل في هالمباراة.")
        if player.pk == match.organizer_id:
            raise MatchError("أنت المنظم. لو تبي توقف المباراة اضغط \"ألغِ المباراة\".")
        if match.has_started(now):
            raise MatchError("ما تقدر تنسحب بعد ما بدأت المباراة.")
        was_joined = entry.is_joined
        entry.status, entry.side = Participant.Status.LEFT, ""
        entry.save(update_fields=["status", "side"])
        if was_joined:
            promoted = next(iter(_promote_waiting(match, 1)), None)
    _announce_promotions(match, [promoted] if promoted else [])
    routing.match_left(match, player, promoted)
    return promoted


def check_in(match, code, *, by, now=None):
    """The organizer scans a player's QR code at the pitch."""
    now = now or timezone.now()
    if by.pk != match.organizer_id and not by.is_staff:
        raise MatchError("تسجيل الحضور يكون من منظم المباراة.")
    entry = match.participants.filter(checkin_code=code).select_related("player").first()
    if entry is None or not entry.is_joined:
        raise MatchError("الرمز مو صحيح لهالمباراة.")
    if not match.checkin_open(now):
        raise MatchError("تسجيل الحضور يفتح قبل المباراة بساعتين ويقفل مع نهايتها.")
    if entry.checked_in_at is None:
        entry.checked_in_at, entry.no_show = now, False
        entry.save(update_fields=["checked_in_at", "no_show"])
    return entry


def mark_no_show(match, entry, *, by, absent=True, now=None):
    now = now or timezone.now()
    if by.pk != match.organizer_id and not by.is_staff:
        raise MatchError("تسجيل الغياب يكون من منظم المباراة.")
    if not match.has_started(now):
        raise MatchError("تسجّل الغياب بعد ما تبدأ المباراة.")
    if not entry.is_joined or entry.match_id != match.pk:
        raise MatchError("هاللاعب مو من المشاركين.")
    entry.no_show = absent
    if absent:
        entry.checked_in_at = None
    entry.save(update_fields=["no_show", "checked_in_at"])
    return entry


def can_manage_sides(match, user):
    return user.is_authenticated and (user.pk == match.organizer_id or user.is_staff)


def save_sides(match, sides, *, by):
    """Confirm the organizer's split: {participant_pk: "A".."D"}. Every joined player must be in it exactly once."""
    if not can_manage_sides(match, by):
        raise MatchError("توزيع الفرق يعتمده منظم المباراة.")
    if not match.is_open:
        raise MatchError("هالمباراة انلغت.")
    valid = set(Participant.Side.values)
    with transaction.atomic():
        joined = {p.pk: p for p in Participant.objects.select_for_update().filter(match=match, status=Participant.Status.JOINED)}
        if set(sides) != set(joined) or not set(sides.values()) <= valid:
            raise MatchError("قائمة اللاعبين تغيّرت. وزّع الفرق من جديد.")
        if len(set(sides.values())) < 2:
            raise MatchError("لازم يكون فيه فريقين على الأقل.")
        for pk, entry in joined.items():
            if entry.side != sides[pk]:
                entry.side = sides[pk]
                entry.save(update_fields=["side"])


def clear_sides(match, *, by):
    """Undo a confirmed split, so the match page no longer shows teams."""
    if not can_manage_sides(match, by):
        raise MatchError("توزيع الفرق يعتمده منظم المباراة.")
    match.participants.exclude(side="").update(side="")


# ---- After the match ----

def played_together(match, a, b):
    ids = set(match.participants.filter(status=Participant.Status.JOINED, no_show=False, player__in=[a, b]).values_list("player_id", flat=True))
    return a.pk in ids and b.pk in ids


def rate_player(match, *, rater, rated, score, comment="", now=None):
    if rater.pk == rated.pk:
        raise MatchError("ما تقدر تقيّم نفسك.")
    if not match.voting_open(now):
        raise MatchError("التقييم يفتح بعد نهاية المباراة ويقفل بعد يومين.")
    if not played_together(match, rater, rated):
        raise MatchError("تقدر تقيّم بس اللاعبين اللي لعبت معهم في هالمباراة.")
    if not 1 <= int(score) <= 5:
        raise MatchError("التقييم من ١ إلى ٥.")
    try:
        with transaction.atomic():
            rating = PlayerRating.objects.create(match=match, rater=rater, rated=rated, score=int(score), comment=comment.strip()[:300])
    except IntegrityError:
        raise MatchError("قيّمت هاللاعب في هالمباراة من قبل.")
    notify(rated, Notification.Kind.RATING, "جاك تقييم جديد، شف وش قالوا عنك ⭐", f"لاعب قيّم أداءك في {match.display_title}.", "/me/passport/")
    return rating


def vote_mvp(match, *, voter, nominee, now=None):
    if voter.pk == nominee.pk:
        raise MatchError("ما تقدر تصوّت لنفسك.")
    if not match.voting_open(now):
        raise MatchError("التصويت يفتح بعد نهاية المباراة ويقفل بعد يومين.")
    if not played_together(match, voter, nominee):
        raise MatchError("تصوّت بس للاعبين اللي لعبت معهم في هالمباراة.")
    try:
        with transaction.atomic():
            vote = MvpVote.objects.create(match=match, voter=voter, nominee=nominee)
    except IntegrityError:
        raise MatchError("صوّتت في هالمباراة من قبل.")
    notify(
        nominee, Notification.Kind.MVP, "رشّحوك نجم المباراة 🏅",
        f"لاعب رشّحك أفضل لاعب في {match.display_title}. النتيجة تطلع بعد ما يقفل التصويت.",
        match.get_absolute_url(), key=f"mvp-nominated-{match.pk}",
    )
    return vote


def announce_mvp(match):
    winners = []
    for user, votes in match.mvp_winners():
        winners.append(user)
        notify(
            user, Notification.Kind.MVP, "وحش! أنت نجم المباراة 🏆",
            f"اللاعبين اختاروك MVP في {match.display_title} بـ{votes} صوت.", match.get_absolute_url(),
            key=f"mvp-won-{match.pk}",
            email=("فزت بجائزة أفضل لاعب", [f"مبروك! اللاعبين اختاروك أفضل لاعب في {match.display_title} بـ{votes} صوت.",
                                           "الجائزة انضافت لجواز اللاعب حقك."], "شوف جوازك"),
        )
    if winners:
        from player.achievements import sync_safely

        sync_safely(winners)


def bookable_for_match(user, now=None):
    """The player's confirmed upcoming bookings that aren't open as a match (never opened, or its match was cancelled)."""
    now = now or timezone.now()
    return (
        Booking.objects.filter(player=user, status=Booking.Status.CONFIRMED, start__gt=now)
        .filter(Q(match__isnull=True) | Q(match__status=Match.Status.CANCELLED))
        .select_related("stadium").order_by("start")
    )
