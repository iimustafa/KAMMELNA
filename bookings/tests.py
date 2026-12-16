from datetime import time, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from stadiums.models import Stadium
from stadiums.tests import PASSWORD, local, make_stadium, make_user

from .models import Booking
from .services import (
    BookingError, accept_booking, add_review, cancel_booking, create_booking, record_attendance, reject_booking,
    reply_review,
)


class BookingServiceTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(22)), price_per_hour=Decimal("200"))
        self.day = timezone.localdate() + timedelta(days=2)

    def book(self, hour=18, slots=1, player=None, day=None, stadium=None, **kw):
        day = day or self.day
        return create_booking(player=player or self.player, stadium=stadium or self.stadium, day=day,
                              start=local(day, hour), slot_count=slots, **kw)

    def test_create_booking(self):
        booking = self.book(hour=18, slots=2)
        self.assertEqual(booking.end - booking.start, timedelta(hours=2))
        self.assertEqual(booking.total_price, Decimal("400.00"))
        self.assertTrue(booking.reference.startswith("KM-"))
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)

    def test_overlapping_booking_rejected(self):
        self.book(hour=18, slots=2)
        other = make_user("other")
        with self.assertRaisesMessage(BookingError, "فيه حجز ثاني"):
            self.book(hour=19, player=other)
        with self.assertRaisesMessage(BookingError, "فيه حجز ثاني"):
            self.book(hour=17, slots=2, player=other)
        # Back-to-back is fine.
        self.assertEqual(self.book(hour=20, player=other).start, local(self.day, 20))

    def test_cancelled_booking_frees_the_slot(self):
        booking = self.book()
        cancel_booking(booking, by=self.player)
        self.assertEqual(self.book(player=make_user("other")).start, booking.start)

    def test_player_cannot_double_book_themselves(self):
        self.book(hour=18)
        second = make_stadium(self.owner, name="ثاني", hours=(time(16), time(22)))
        with self.assertRaisesMessage(BookingError, "عندك حجز ثاني بنفس الوقت"):
            self.book(hour=18, stadium=second)

    def test_slot_must_match_schedule(self):
        with self.assertRaisesMessage(BookingError, "مو من أوقات الملعب"):
            create_booking(player=self.player, stadium=self.stadium, day=self.day, start=local(self.day, 18, 30), slot_count=1)
        with self.assertRaisesMessage(BookingError, "مو من أوقات الملعب"):
            self.book(hour=10)

    def test_cannot_book_past_closing(self):
        with self.assertRaisesMessage(BookingError, "تتعدى وقت قفل"):
            self.book(hour=21, slots=2)

    def test_slot_count_limits(self):
        with self.assertRaises(BookingError):
            self.book(slots=0)
        with self.assertRaises(BookingError):
            self.book(hour=16, slots=5)

    def test_cannot_book_past_slot(self):
        today = timezone.localdate()
        stadium = make_stadium(self.owner, name="صباحي", hours=(time(0), time(23)))
        now = local(today, 12)
        with self.assertRaisesMessage(BookingError, "فات"):
            create_booking(player=self.player, stadium=stadium, day=today, start=local(today, 10), slot_count=1, now=now)

    def test_cannot_book_old_date(self):
        old = timezone.localdate() - timedelta(days=5)
        with self.assertRaisesMessage(BookingError, "بتاريخ فات"):
            self.book(day=old)

    @override_settings(BOOKING_WINDOW_DAYS=7)
    def test_booking_window(self):
        with self.assertRaisesMessage(BookingError, "7 يوم"):
            self.book(day=timezone.localdate() + timedelta(days=8))

    def test_closed_or_unapproved_stadium(self):
        self.stadium.is_active = False
        self.stadium.save()
        with self.assertRaisesMessage(BookingError, "ما يستقبل حجوزات"):
            self.book()
        self.stadium.is_active = True
        self.stadium.status = Stadium.Status.PENDING
        self.stadium.save()
        with self.assertRaises(BookingError):
            self.book()

    def test_overnight_booking(self):
        stadium = make_stadium(self.owner, name="ليلي", hours=(time(22), time(2)))
        booking = create_booking(player=self.player, stadium=stadium, day=self.day,
                                 start=local(self.day + timedelta(days=1), 1), slot_count=1)
        self.assertEqual(booking.end, local(self.day + timedelta(days=1), 2))

    def test_database_blocks_duplicate_confirmed_slot(self):
        self.book()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Booking.objects.create(stadium=self.stadium, player=make_user("x"), start=local(self.day, 18),
                                   end=local(self.day, 19), total_price=200)


class CancellationTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.stadium = make_stadium(self.owner, hours=(time(0), time(23, 59)))
        self.now = timezone.now()

    def booking_in(self, hours):
        start = (self.now + timedelta(hours=hours)).replace(minute=0, second=0, microsecond=0)
        return Booking.objects.create(stadium=self.stadium, player=self.player, start=start, end=start + timedelta(hours=1), total_price=200)

    def test_player_can_cancel_before_deadline(self):
        booking = cancel_booking(self.booking_in(24), by=self.player, reason="ما اكتملنا")
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertEqual(booking.cancelled_by, self.player)

    def test_player_cannot_cancel_after_deadline(self):
        with self.assertRaisesMessage(BookingError, "الإلغاء متاح قبل الموعد"):
            cancel_booking(self.booking_in(2), by=self.player)

    def test_owner_can_cancel_late(self):
        booking = cancel_booking(self.booking_in(2), by=self.owner, reason="صيانة")
        self.assertTrue(booking.is_cancelled)

    def test_stranger_cannot_cancel(self):
        with self.assertRaises(BookingError):
            cancel_booking(self.booking_in(24), by=make_user("stranger"))

    def test_cannot_cancel_twice_or_after_start(self):
        booking = cancel_booking(self.booking_in(24), by=self.player)
        with self.assertRaisesMessage(BookingError, "ملغي من قبل"):
            cancel_booking(booking, by=self.player)
        with self.assertRaisesMessage(BookingError, "بدأ أو خلص"):
            cancel_booking(self.booking_in(-3), by=self.owner)


class BookingViewTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(22)))
        self.day = timezone.localdate() + timedelta(days=2)
        self.start = local(self.day, 18)
        self.params = {"date": self.day.isoformat(), "start": self.start.isoformat(), "slots": 2}
        self.url = reverse("bookings:new", args=[self.stadium.pk])

    def test_login_required(self):
        response = self.client.get(self.url, self.params)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_confirm_then_book(self):
        self.client.login(username="player", password=PASSWORD)
        response = self.client.get(self.url, self.params)
        self.assertContains(response, "أكّد حجزك")
        self.assertEqual(response.context["total"], Decimal("400.00"))
        self.assertFalse(Booking.objects.exists())

        response = self.client.post(self.url, {**self.params, "note": "نبي كورة"})
        booking = Booking.objects.get()
        self.assertRedirects(response, booking.get_absolute_url())
        self.assertEqual(booking.player, self.player)
        self.assertEqual(booking.note, "نبي كورة")

    def test_taken_slot_redirects_back_with_error(self):
        Booking.objects.create(stadium=self.stadium, player=self.owner, start=self.start, end=self.start + timedelta(hours=1), total_price=200)
        self.client.login(username="player", password=PASSWORD)
        response = self.client.post(self.url, self.params, follow=True)
        self.assertContains(response, "فيه حجز ثاني")
        self.assertEqual(Booking.objects.count(), 1)

    def test_bad_input(self):
        self.client.login(username="player", password=PASSWORD)
        response = self.client.get(self.url, {"date": "nope"}, follow=True)
        self.assertContains(response, "اختر يوم ووقت")

    def test_my_bookings_tabs(self):
        upcoming = Booking.objects.create(stadium=self.stadium, player=self.player, start=self.start, end=self.start + timedelta(hours=1), total_price=200)
        past_start = timezone.now() - timedelta(days=2)
        Booking.objects.create(stadium=self.stadium, player=self.player, start=past_start, end=past_start + timedelta(hours=1), total_price=200)
        self.client.login(username="player", password=PASSWORD)
        response = self.client.get(reverse("bookings:mine"))
        self.assertEqual(list(response.context["page"].object_list), [upcoming])
        self.assertEqual(response.context["counts"], {"upcoming": 1, "past": 1, "cancelled": 0})
        self.assertEqual(len(self.client.get(reverse("bookings:mine"), {"show": "past"}).context["page"].object_list), 1)

    def test_detail_permissions(self):
        booking = Booking.objects.create(stadium=self.stadium, player=self.player, start=self.start, end=self.start + timedelta(hours=1), total_price=200)
        make_user("stranger")
        self.client.login(username="stranger", password=PASSWORD)
        self.assertEqual(self.client.get(booking.get_absolute_url()).status_code, 403)
        self.client.login(username="owner", password=PASSWORD)
        self.assertContains(self.client.get(booking.get_absolute_url()), "صاحب الحجز")
        self.client.login(username="player", password=PASSWORD)
        self.assertContains(self.client.get(booking.get_absolute_url()), "تبي تلغي؟")

    def test_cancel_view(self):
        booking = Booking.objects.create(stadium=self.stadium, player=self.player, start=self.start, end=self.start + timedelta(hours=1), total_price=200)
        self.client.login(username="player", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("bookings:cancel", args=[booking.reference])).status_code, 405)
        self.client.post(reverse("bookings:cancel", args=[booking.reference]))
        booking.refresh_from_db()
        self.assertTrue(booking.is_cancelled)

    def test_owner_must_give_reason(self):
        booking = Booking.objects.create(stadium=self.stadium, player=self.player, start=self.start, end=self.start + timedelta(hours=1), total_price=200)
        self.client.login(username="owner", password=PASSWORD)
        self.client.post(reverse("bookings:cancel", args=[booking.reference]), {"reason": " "})
        booking.refresh_from_db()
        self.assertFalse(booking.is_cancelled)
        self.client.post(reverse("bookings:cancel", args=[booking.reference]), {"reason": "صيانة"})
        booking.refresh_from_db()
        self.assertEqual(booking.cancel_reason, "صيانة")

    def test_owner_sees_stadium_bookings(self):
        Booking.objects.create(stadium=self.stadium, player=self.player, start=self.start, end=self.start + timedelta(hours=1), total_price=200)
        self.client.login(username="owner", password=PASSWORD)
        response = self.client.get(reverse("stadiums:bookings", args=[self.stadium.pk]), follow=True)
        self.assertEqual(response.redirect_chain[-1][0], f"{reverse('owner:bookings')}?stadium={self.stadium.pk}")
        self.assertEqual(len(response.context["page"].object_list), 1)


class OwnerCannotBookTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.stadium = make_stadium(make_user("someone", User.Role.STADIUM_OWNER), hours=(time(16), time(22)))
        self.day = timezone.localdate() + timedelta(days=2)

    def test_service_refuses_owner(self):
        with self.assertRaisesMessage(BookingError, "حساب مالك الملعب"):
            create_booking(player=self.owner, stadium=self.stadium, day=self.day, start=local(self.day, 18), slot_count=1)

    def test_view_refuses_owner(self):
        self.client.force_login(self.owner)
        url = reverse("bookings:new", args=[self.stadium.pk])
        response = self.client.post(url, {"date": self.day.isoformat(), "start": local(self.day, 18).isoformat(), "slots": 1})
        self.assertRedirects(response, self.stadium.get_absolute_url())
        self.assertFalse(Booking.objects.exists())
        self.assertContains(self.client.get(self.stadium.get_absolute_url()), "حساب مالك ملعب")


class ApprovalAndPaymentTests(TestCase):
    """Per-stadium approval, recording payment, and what counts as collected."""

    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.other = make_user("other")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(22)), requires_approval=True)
        self.day = timezone.localdate() + timedelta(days=2)

    def book(self, player=None, hour=18):
        return create_booking(player=player or self.player, stadium=self.stadium, day=self.day,
                              start=local(self.day, hour), slot_count=1)

    def test_request_holds_slot_until_answered(self):
        booking = self.book()
        self.assertEqual(booking.status, Booking.Status.PENDING)
        self.assertEqual(booking.state, "pending")
        with self.assertRaisesMessage(BookingError, "فيه حجز ثاني"):
            self.book(player=self.other)
        accept_booking(booking, by=self.owner)
        self.assertEqual(booking.status, Booking.Status.CONFIRMED)

    def test_reject_frees_slot(self):
        booking = self.book()
        reject_booking(booking, by=self.owner, reason="فعالية")
        self.assertEqual(booking.state, "rejected")
        self.assertEqual(self.book(player=self.other).status, Booking.Status.PENDING)

    def test_only_the_stadium_answers_and_only_before_start(self):
        booking = self.book()
        with self.assertRaises(BookingError):
            accept_booking(booking, by=self.player)
        with self.assertRaises(BookingError):
            accept_booking(booking, by=self.owner, now=booking.start + timedelta(minutes=1))

    def test_player_withdraws_request_any_time_before_start(self):
        booking = self.book()
        cancel_booking(booking, by=self.player, now=booking.start - timedelta(minutes=30))
        self.assertEqual(booking.status, Booking.Status.CANCELLED)

    def test_instant_stadium_confirms(self):
        self.stadium.requires_approval = False
        self.stadium.save()
        self.assertEqual(self.book().status, Booking.Status.CONFIRMED)

    def test_record_attendance_after_start_only(self):
        self.stadium.requires_approval = False
        self.stadium.save()
        booking = self.book()
        with self.assertRaisesMessage(BookingError, "بعد ما يبدأ"):
            record_attendance(booking, by=self.owner, attendance="paid")
        later = booking.end + timedelta(minutes=5)
        self.assertIn(booking, Booking.objects.due(later))
        record_attendance(booking, by=self.owner, attendance="paid", now=later)
        self.assertTrue(booking.is_paid)
        self.assertIn(booking, Booking.objects.paid())
        with self.assertRaises(BookingError):
            record_attendance(booking, by=self.player, attendance="no_show", now=later)

    def test_owner_cancel_deadline_is_per_stadium(self):
        self.stadium.requires_approval = False
        self.stadium.cancel_hours = 24
        self.stadium.save()
        booking = self.book()
        with self.assertRaisesMessage(BookingError, "24"):
            cancel_booking(booking, by=self.player, now=booking.start - timedelta(hours=5))


class PricingTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.stadium = make_stadium(
            self.owner, hours=(time(16), time(2)), price_per_hour=Decimal("200"),
            peak_price_per_hour=Decimal("300"), peak_starts_at=time(21), weekend_price_per_hour=Decimal("250"),
        )

    def next_day(self, weekday):
        day = timezone.localdate() + timedelta(days=1)
        while day.weekday() != weekday:
            day += timedelta(days=1)
        return day

    def test_slot_prices(self):
        monday, friday = self.next_day(0), self.next_day(4)
        prices = {timezone.localtime(s["start"]).hour: s["price"] for s in self.stadium.slots_for(monday)}
        self.assertEqual(prices[18], Decimal("200.00"))
        self.assertEqual(prices[21], Decimal("300.00"))
        self.assertEqual(prices[1], Decimal("300.00"))  # after midnight is still peak
        friday_prices = {timezone.localtime(s["start"]).hour: s["price"] for s in self.stadium.slots_for(friday)}
        self.assertEqual(friday_prices[18], Decimal("250.00"))

    def test_booking_total_sums_slots(self):
        day = self.next_day(0)
        booking = create_booking(player=self.player, stadium=self.stadium, day=day, start=local(day, 20), slot_count=2)
        self.assertEqual(booking.total_price, Decimal("500.00"))

    def test_minimum_slots(self):
        self.stadium.min_slots = 2
        self.stadium.save()
        day = self.next_day(0)
        with self.assertRaisesMessage(BookingError, "أقل مدة"):
            create_booking(player=self.player, stadium=self.stadium, day=day, start=local(day, 18), slot_count=1)


class ClosureTests(TestCase):
    def setUp(self):
        from stadiums.models import Closure

        self.Closure = Closure
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.stadium = make_stadium(self.owner, hours=(time(16), time(2)))
        self.day = timezone.localdate() + timedelta(days=3)

    def form(self, **data):
        from stadiums.forms import ClosureForm

        base = {"kind": "maintenance", "first_day": self.day.isoformat()}
        base.update(data)
        return ClosureForm(base, stadium=self.stadium)

    def test_blocked_hours_cannot_be_booked(self):
        form = self.form(from_time="18:00", to_time="20:00")
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        slots = {timezone.localtime(s["start"]).hour: s for s in self.stadium.slots_for(self.day)}
        self.assertTrue(slots[18]["closed"])
        self.assertFalse(slots[18]["available"])
        self.assertTrue(slots[20]["available"])
        with self.assertRaisesMessage(BookingError, "مقفل"):
            create_booking(player=self.player, stadium=self.stadium, day=self.day, start=local(self.day, 19), slot_count=1)

    def test_whole_day_covers_after_midnight(self):
        form = self.form(kind="holiday", all_day="on")
        self.assertTrue(form.is_valid(), form.errors)
        closure = form.save()
        self.assertEqual(timezone.localtime(closure.end), local(self.day + timedelta(days=1), 2))
        self.assertFalse(any(s["available"] for s in self.stadium.slots_for(self.day)))

    def test_refused_over_existing_booking(self):
        create_booking(player=self.player, stadium=self.stadium, day=self.day, start=local(self.day, 19), slot_count=1)
        form = self.form(from_time="18:00", to_time="21:00")
        self.assertFalse(form.is_valid())
        self.assertIn("فيه حجز", str(form.errors))


class ReviewAndNotificationTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player")
        self.stadium = make_stadium(self.owner)
        start = timezone.now() - timedelta(hours=3)
        self.booking = Booking.objects.create(stadium=self.stadium, player=self.player, start=start,
                                              end=start + timedelta(hours=1), total_price=200)

    def test_review_once_after_playing(self):
        add_review(self.booking, by=self.player, overall=4, cleanliness=5, pitch=4, facilities=3, comment="حلو")
        self.booking.refresh_from_db()
        with self.assertRaises(BookingError):
            add_review(self.booking, by=self.player, overall=5, cleanliness=5, pitch=5, facilities=5)

    def test_no_review_for_no_show_or_others(self):
        other = make_user("other")
        with self.assertRaises(BookingError):
            add_review(self.booking, by=other, overall=4, cleanliness=4, pitch=4, facilities=4)
        record_attendance(self.booking, by=self.owner, attendance="no_show")
        with self.assertRaises(BookingError):
            add_review(self.booking, by=self.player, overall=1, cleanliness=1, pitch=1, facilities=1)

    def test_review_through_page(self):
        self.client.force_login(self.player)
        url = reverse("bookings:review", args=[self.booking.reference])
        self.assertEqual(self.client.post(url, {"overall": 9}).status_code, 400)
        response = self.client.post(url, {"overall": 5, "cleanliness": 4, "pitch": 5, "facilities": 4})
        self.assertRedirects(response, self.booking.get_absolute_url())
        self.assertEqual(self.stadium.reviews.count(), 1)
        self.assertContains(self.client.get(self.stadium.get_absolute_url()), "تقييمات اللاعبين")

    def test_owner_reply(self):
        review = add_review(self.booking, by=self.player, overall=4, cleanliness=4, pitch=4, facilities=4)
        with self.assertRaises(BookingError):
            reply_review(review, by=self.player, text="ههه")
        reply_review(review, by=self.owner, text="شكرًا")
        self.assertEqual(review.reply, "شكرًا")
        self.assertIsNotNone(review.replied_at)

    @override_settings(NOTIFY_BY_EMAIL=True, NOTIFY_BY_SMS=True)
    def test_emails(self):
        from django.core import mail

        stadium = make_stadium(self.owner, name="بموافقة", requires_approval=True)
        day = timezone.localdate() + timedelta(days=2)
        with self.captureOnCommitCallbacks(execute=True):
            booking = create_booking(player=self.player, stadium=stadium, day=day, start=local(day, 18), slot_count=1)
        to_owner = [m for m in mail.outbox if m.to == [self.owner.email]]
        to_player = [m for m in mail.outbox if m.to == [self.player.email]]
        self.assertIn("ينتظر موافقتك", to_owner[-1].body)
        self.assertIn("طلبك وصل للملعب", to_player[-1].subject)
        with self.captureOnCommitCallbacks(execute=True):
            accept_booking(booking, by=self.owner)
        self.assertEqual(mail.outbox[-1].to, [self.player.email])
        self.assertIn("الملعب وافق", mail.outbox[-1].subject)
        self.owner.profile.notify_cancellations = False
        self.owner.profile.save()
        sent = len(mail.outbox)
        with self.captureOnCommitCallbacks(execute=True):
            cancel_booking(booking, by=self.player)
        # Only the player's own confirmation goes out; the owner opted out.
        self.assertEqual([m.to for m in mail.outbox[sent:]], [[self.player.email]])
