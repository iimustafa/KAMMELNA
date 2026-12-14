from datetime import time, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.models import Booking, Review
from stadiums.tests import PASSWORD, make_stadium, make_user

from . import stats


class OwnerAreaTestCase(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("player", phone="+966551234567")
        self.stadium = make_stadium(self.owner, name="ملعبي", hours=(time(8), time(23)))
        self.rival = make_user("rival", User.Role.STADIUM_OWNER)
        self.rival_stadium = make_stadium(self.rival, name="ملعب المنافس", hours=(time(8), time(23)))
        self.client.login(username="owner", password=PASSWORD)
        self.now = timezone.now()

    def booking(self, hours_from_now, price="200", stadium=None, player=None, **extra):
        start = self.now + timedelta(hours=hours_from_now)
        return Booking.objects.create(
            stadium=stadium or self.stadium, player=player or self.player, start=start,
            end=start + timedelta(hours=1), total_price=Decimal(price), **extra,
        )


class AccessTests(OwnerAreaTestCase):
    PAGES = ["owner:overview", "owner:bookings", "owner:calendar", "owner:customers", "owner:reports",
             "owner:reviews", "owner:settings"]

    def test_owner_pages_load(self):
        for name in self.PAGES:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_players_are_refused(self):
        self.client.force_login(self.player)
        for name in self.PAGES:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_cannot_act_on_another_owners_booking(self):
        booking = self.booking(-3, stadium=self.rival_stadium)
        url = reverse("owner:booking_action", args=[booking.reference, "paid"])
        self.assertEqual(self.client.post(url).status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.attendance, "")


class StatsTests(OwnerAreaTestCase):
    def test_collected_counts_only_recorded_payments(self):
        today = timezone.localdate()
        paid = self.booking(-30, "300", attendance="paid")
        self.booking(-28, "200")                                   # played, not recorded: due
        self.booking(-26, "150", attendance="no_show")             # lost
        self.booking(-24, "999", status=Booking.Status.CANCELLED)
        self.booking(-22, "999", stadium=self.rival_stadium, attendance="paid")
        rows = stats.bookings_between(stats.owner_bookings(self.owner), today - timedelta(days=3), today)
        s = stats.summarize(rows, self.now)
        self.assertEqual(s["collected"], Decimal("300"))
        self.assertEqual(s["due"], Decimal("200"))
        self.assertEqual(s["lost"], Decimal("150"))
        self.assertEqual(s["value"], Decimal("650"))
        self.assertEqual((s["completed"], s["due_count"], s["no_show"], s["cancelled"]), (1, 1, 1, 1))
        self.assertIn(paid, rows)

    def test_overview_lists_what_needs_action(self):
        pending = self.booking(5, status=Booking.Status.PENDING)
        due = self.booking(-5)
        response = self.client.get(reverse("owner:overview"))
        self.assertIn(pending, response.context["pending"])
        self.assertIn(due, response.context["due"])
        self.assertContains(response, "تحتاج إجراء منك")

    def test_occupancy(self):
        day = timezone.localdate() + timedelta(days=1)
        start = timezone.make_aware(timezone.datetime.combine(day, time(8)))
        bookings = [Booking.objects.create(stadium=self.stadium, player=self.player, start=start,
                                           end=start + timedelta(hours=3), total_price=600)]
        self.assertEqual(stats.occupancy([self.stadium], day, day, bookings), 20)  # 3 of 15 open hours


class BookingActionTests(OwnerAreaTestCase):
    def act(self, booking, action, **data):
        return self.client.post(reverse("owner:booking_action", args=[booking.reference, action]), data)

    def test_accept_and_reject(self):
        first = self.booking(5, status=Booking.Status.PENDING)
        second = self.booking(8, status=Booking.Status.PENDING)
        self.act(first, "accept")
        self.act(second, "reject", reason="محجوز لفعالية")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, Booking.Status.CONFIRMED)
        self.assertEqual((second.status, second.cancel_reason), (Booking.Status.REJECTED, "محجوز لفعالية"))

    def test_record_payment_and_no_show(self):
        a, b = self.booking(-5), self.booking(-3)
        self.act(a, "paid")
        self.act(b, "no_show")
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual((a.state, b.state), ("completed", "no_show"))

    def test_cancel_needs_reason(self):
        booking = self.booking(30)
        self.act(booking, "cancel")
        booking.refresh_from_db()
        self.assertFalse(booking.is_cancelled)
        self.act(booking, "cancel", reason="صيانة طارئة")
        booking.refresh_from_db()
        self.assertTrue(booking.is_cancelled)

    def test_returns_to_next(self):
        booking = self.booking(-5)
        response = self.act(booking, "paid", next="/owner/bookings/?show=due")
        self.assertRedirects(response, "/owner/bookings/?show=due")
        response = self.act(booking, "paid", next="https://evil.example/")
        self.assertRedirects(response, booking.get_absolute_url())

    def test_list_tabs_and_filters(self):
        self.booking(5, status=Booking.Status.PENDING)
        self.booking(-5)
        self.booking(-8, attendance="paid")
        self.booking(-9, stadium=self.rival_stadium)
        response = self.client.get(reverse("owner:bookings"))
        self.assertEqual(response.context["counts"]["all"], 3)
        self.assertEqual(response.context["counts"]["pending"], 1)
        self.assertEqual(response.context["counts"]["due"], 1)
        self.assertEqual(response.context["counts"]["completed"], 1)
        response = self.client.get(reverse("owner:bookings"), {"show": "due"})
        self.assertEqual(len(response.context["page"].object_list), 1)
        response = self.client.get(reverse("owner:bookings"), {"q": "0551234567"[-6:]})
        self.assertEqual(response.context["counts"]["all"], 3)
        response = self.client.get(reverse("owner:bookings"), {"stadium": self.rival_stadium.pk})
        self.assertFalse(response.context["form"].is_valid())


class CalendarTests(OwnerAreaTestCase):
    def test_views(self):
        day = timezone.localdate() + timedelta(days=1)
        start = timezone.make_aware(timezone.datetime.combine(day, time(10)))
        booking = Booking.objects.create(stadium=self.stadium, player=self.player, start=start,
                                         end=start + timedelta(hours=1), total_price=200)
        for view in ("day", "week", "month"):
            with self.subTest(view=view):
                response = self.client.get(reverse("owner:calendar"), {"view": view, "date": day.isoformat()})
                self.assertEqual(response.status_code, 200)
                if view != "month":
                    self.assertContains(response, booking.get_absolute_url())
        response = self.client.get(reverse("owner:calendar"), {"view": "day", "date": day.isoformat()})
        states = {s["state"] for s in response.context["d"]["slots"]}
        self.assertIn("booked", states)

    def test_other_owners_stadium_not_shown(self):
        response = self.client.get(reverse("owner:calendar"), {"stadium": self.rival_stadium.pk})
        self.assertEqual(response.context["stadium"], self.stadium)

    def test_add_closure_from_calendar(self):
        day = timezone.localdate() + timedelta(days=4)
        next_url = f"{reverse('owner:calendar')}?view=day&date={day.isoformat()}"
        response = self.client.post(reverse("stadiums:closure_add", args=[self.stadium.pk]), {
            "kind": "maintenance", "first_day": day.isoformat(), "from_time": "10:00", "to_time": "12:00", "next": next_url,
        })
        self.assertRedirects(response, next_url)
        self.assertEqual(self.stadium.closures.count(), 1)
        closure = self.stadium.closures.get()
        self.client.post(reverse("stadiums:closure_delete", args=[self.stadium.pk, closure.pk]))
        self.assertFalse(self.stadium.closures.exists())


class CustomersAndReportsTests(OwnerAreaTestCase):
    def test_customers_are_only_people_who_booked_here(self):
        self.booking(-5, "300", attendance="paid")
        self.booking(-30, "200", attendance="no_show")
        stranger = make_user("stranger")
        self.booking(-5, stadium=self.rival_stadium, player=stranger)
        response = self.client.get(reverse("owner:customers"))
        rows = list(response.context["page"].object_list)
        self.assertEqual([r["user"] for r in rows], [self.player])
        self.assertEqual((rows[0]["spent"], rows[0]["no_shows"]), (Decimal("300"), 1))
        self.assertEqual(self.client.get(reverse("owner:customer", args=[self.player.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("owner:customer", args=[stranger.pk])).status_code, 404)

    def test_report_and_export(self):
        paid = self.booking(-5, "300", attendance="paid")
        self.booking(-3, "200")
        today = timezone.localdate()
        params = {"first_day": (today - timedelta(days=2)).isoformat(), "last_day": today.isoformat()}
        response = self.client.get(reverse("owner:reports"), params)
        totals = response.context["totals"]
        self.assertEqual(totals["collected"], Decimal("300"))
        self.assertEqual(totals["due"], Decimal("200"))
        export = self.client.get(reverse("owner:reports"), {**params, "export": "csv"})
        self.assertEqual(export["Content-Type"], "text/csv; charset=utf-8")
        body = export.content.decode("utf-8")
        self.assertTrue(body.startswith("﻿"))
        self.assertIn(paid.reference, body)
        self.assertIn("حضر ودفع", body)

    def test_report_rejects_backwards_range(self):
        response = self.client.get(reverse("owner:reports"), {"first_day": "2026-05-10", "last_day": "2026-05-01"})
        self.assertContains(response, "قبل")


class ReviewPageTests(OwnerAreaTestCase):
    def test_averages_and_reply(self):
        booking = self.booking(-5, attendance="paid")
        review = Review.objects.create(booking=booking, stadium=self.stadium, player=self.player,
                                       overall=4, cleanliness=5, pitch=3, facilities=4, comment="زين")
        response = self.client.get(reverse("owner:reviews"))
        self.assertEqual(response.context["averages"]["overall"], 4)
        self.client.post(reverse("owner:review_reply", args=[review.pk]), {"reply": "شكرًا"})
        review.refresh_from_db()
        self.assertEqual(review.reply, "شكرًا")

    def test_cannot_reply_to_other_stadiums(self):
        booking = self.booking(-5, stadium=self.rival_stadium, attendance="paid")
        review = Review.objects.create(booking=booking, stadium=self.rival_stadium, player=self.player,
                                       overall=2, cleanliness=2, pitch=2, facilities=2)
        self.assertEqual(self.client.post(reverse("owner:review_reply", args=[review.pk]), {"reply": "x"}).status_code, 404)
