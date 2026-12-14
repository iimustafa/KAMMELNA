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
from .services import BookingError, cancel_booking, create_booking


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
        response = self.client.get(reverse("stadiums:bookings", args=[self.stadium.pk]))
        self.assertEqual(len(response.context["page"].object_list), 1)
