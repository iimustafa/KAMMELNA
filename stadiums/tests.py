from datetime import datetime, time, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import PitchSize, Stadium, WorkingHours, create_default_hours

PASSWORD = "Strong-pass-2026"


def make_user(username, role=User.Role.PLAYER, **extra):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password=PASSWORD, role=role, **extra)


def make_stadium(owner, hours=(time(16), time(0)), **extra):
    data = {
        "name": "ملعب الاختبار", "city": "الرياض", "district": "النرجس", "price_per_hour": Decimal("200"),
        "status": Stadium.Status.APPROVED,
    }
    data.update(extra)
    stadium = Stadium.objects.create(owner=owner, **data)
    create_default_hours(stadium)
    WorkingHours.objects.filter(stadium=stadium).update(opens_at=hours[0], closes_at=hours[1])
    return stadium


def local(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


class StadiumModelTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.day = timezone.localdate() + timedelta(days=2)

    def test_default_hours_for_every_day(self):
        stadium = make_stadium(self.owner)
        self.assertEqual(stadium.working_hours.count(), 7)

    def test_slots_follow_working_hours(self):
        stadium = make_stadium(self.owner, hours=(time(16), time(20)))
        slots = stadium.slots_for(self.day)
        self.assertEqual([s["start"] for s in slots], [local(self.day, h) for h in (16, 17, 18, 19)])
        self.assertTrue(all(s["available"] for s in slots))

    def test_overnight_hours_continue_after_midnight(self):
        stadium = make_stadium(self.owner, hours=(time(22), time(2)))
        slots = stadium.slots_for(self.day)
        self.assertEqual(len(slots), 4)
        self.assertEqual(slots[-1]["end"], local(self.day + timedelta(days=1), 2))

    def test_ninety_minute_slots_do_not_pass_closing(self):
        stadium = make_stadium(self.owner, hours=(time(16), time(20)), slot_minutes=90)
        self.assertEqual(len(stadium.slots_for(self.day)), 2)  # 16:00, 17:30; 19:00 would end after 20:00

    def test_closed_day_has_no_slots(self):
        stadium = make_stadium(self.owner)
        WorkingHours.objects.filter(stadium=stadium, weekday=self.day.weekday()).update(is_closed=True)
        self.assertEqual(stadium.slots_for(self.day), [])
        self.assertFalse(stadium.has_free_slot(self.day))

    def test_past_slots_not_available(self):
        stadium = make_stadium(self.owner, hours=(time(16), time(20)))
        now = local(self.day, 17, 30)
        slots = stadium.slots_for(self.day, now=now)
        self.assertEqual([s["available"] for s in slots], [False, False, True, True])

    def test_booked_slot_marked_taken(self):
        from bookings.models import Booking

        stadium = make_stadium(self.owner, hours=(time(16), time(20)))
        player = make_user("p")
        Booking.objects.create(stadium=stadium, player=player, start=local(self.day, 17), end=local(self.day, 19), total_price=400)
        taken = [s["taken"] for s in stadium.slots_for(self.day)]
        self.assertEqual(taken, [False, True, True, False])

    def test_players_from_pitch_size(self):
        self.assertEqual(make_stadium(self.owner, size=PitchSize.SEVEN).players, 14)

    def test_price_for_minutes(self):
        stadium = make_stadium(self.owner, price_per_hour=Decimal("250"), slot_minutes=90)
        self.assertEqual(stadium.slot_price, Decimal("375.00"))

    def test_visibility(self):
        public = make_stadium(self.owner, name="عام")
        pending = make_stadium(self.owner, name="بانتظار", status=Stadium.Status.PENDING)
        paused = make_stadium(self.owner, name="موقف", is_active=False)
        self.assertEqual(list(Stadium.objects.public()), [public])
        stranger = make_user("x")
        self.assertEqual(set(Stadium.objects.visible_to(stranger)), {public})
        self.assertEqual(set(Stadium.objects.visible_to(self.owner)), {public, pending, paused})


class StadiumListTests(TestCase):
    def setUp(self):
        owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.riyadh = make_stadium(owner, name="النخبة", price_per_hour=Decimal("250"), has_parking=True)
        self.jeddah = make_stadium(owner, name="الكورنيش", city="جدة", price_per_hour=Decimal("600"))
        self.indoor = make_stadium(owner, name="صالة حطين", size=PitchSize.SEVEN, price_per_hour=Decimal("180"), has_lighting=False)
        make_stadium(owner, name="مخفي", status=Stadium.Status.PENDING)
        self.url = reverse("stadiums:list")

    def names(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return [s.name for s in response.context["page"].object_list]

    def test_lists_only_public_stadiums(self):
        self.assertNotIn("مخفي", self.names())
        self.assertEqual(len(self.names()), 3)

    def test_filters(self):
        self.assertEqual(self.names(city="جدة"), ["الكورنيش"])
        self.assertEqual(self.names(size="7"), ["صالة حطين"])
        self.assertEqual(set(self.names(max_price=300)), {"النخبة", "صالة حطين"})
        self.assertEqual(self.names(q="حطين"), ["صالة حطين"])
        self.assertEqual(self.names(parking="on"), ["النخبة"])
        self.assertNotIn("صالة حطين", self.names(lighting="on"))

    def test_sorting(self):
        self.assertEqual(self.names(sort="price"), ["صالة حطين", "النخبة", "الكورنيش"])
        self.assertEqual(self.names(sort="-price")[0], "الكورنيش")

    def test_date_filter_hides_closed_stadiums(self):
        day = timezone.localdate() + timedelta(days=3)
        WorkingHours.objects.filter(stadium=self.jeddah, weekday=day.weekday()).update(is_closed=True)
        self.assertNotIn("الكورنيش", self.names(date=day.isoformat()))

    def test_bad_filter_shows_message_not_error(self):
        response = self.client.get(self.url, {"max_price": "abc"})
        self.assertContains(response, "فيه فلتر مكتوب غلط")

    def test_empty_state(self):
        self.assertContains(self.client.get(self.url, {"city": "تبوك"}), "ما لقينا ملاعب")

    def test_pagination(self):
        owner = User.objects.get(username="owner")
        for i in range(10):
            make_stadium(owner, name=f"ملعب {i}")
        response = self.client.get(self.url)
        self.assertEqual(len(response.context["page"].object_list), 9)
        self.assertEqual(self.client.get(self.url, {"page": 2}).context["page"].number, 2)


class StadiumDetailTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.stadium = make_stadium(self.owner, hours=(time(9), time(23, 59)))

    def test_detail_shows_slots(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        response = self.client.get(self.stadium.get_absolute_url(), {"date": tomorrow.isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["day"], tomorrow)
        self.assertGreater(len(response.context["slots"]), 0)
        self.assertContains(response, "سجّل دخول عشان تحجز")

    def test_date_outside_window_falls_back_to_today(self):
        response = self.client.get(self.stadium.get_absolute_url(), {"date": "2000-01-01"})
        self.assertEqual(response.context["day"], timezone.localdate())

    def test_pending_stadium_hidden_from_public_but_visible_to_owner(self):
        self.stadium.status = Stadium.Status.PENDING
        self.stadium.save()
        self.assertEqual(self.client.get(self.stadium.get_absolute_url()).status_code, 404)
        self.client.login(username="owner", password=PASSWORD)
        self.assertContains(self.client.get(self.stadium.get_absolute_url()), "هذا ملعبك")


class OwnerManagementTests(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.client.login(username="owner", password=PASSWORD)

    def stadium_data(self, **overrides):
        data = {
            "name": "ملعب جديد", "size": "5", "surface": "artificial",
            "city": "الرياض", "district": "الملقا", "price_per_hour": "220", "slot_minutes": 60, "has_lighting": "on",
        }
        data.update(overrides)
        return data

    def test_players_cannot_manage(self):
        make_user("player")
        self.client.login(username="player", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("stadiums:create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("stadiums:mine")).status_code, 403)

    def test_anonymous_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("stadiums:mine"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('stadiums:mine')}")

    def test_create_stadium_goes_to_review(self):
        response = self.client.post(reverse("stadiums:create"), self.stadium_data())
        stadium = Stadium.objects.get(name="ملعب جديد")
        self.assertRedirects(response, reverse("stadiums:hours", args=[stadium.pk]))
        self.assertEqual(stadium.owner, self.owner)
        self.assertEqual(stadium.status, Stadium.Status.PENDING)
        self.assertEqual(stadium.working_hours.count(), 7)

    def test_create_validation(self):
        response = self.client.post(reverse("stadiums:create"), self.stadium_data(name="", price_per_hour="1"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "اكتب اسم الملعب.")
        self.assertFalse(Stadium.objects.exists())

    def test_cannot_edit_someone_elses_stadium(self):
        other = make_user("other", User.Role.STADIUM_OWNER)
        stadium = make_stadium(other)
        for name in ("edit", "hours", "photos", "bookings"):
            self.assertEqual(self.client.get(reverse(f"stadiums:{name}", args=[stadium.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("stadiums:toggle", args=[stadium.pk])).status_code, 403)

    def test_edit_rejected_stadium_returns_to_review(self):
        stadium = make_stadium(self.owner, status=Stadium.Status.REJECTED, review_note="الصور غير واضحة")
        self.client.post(reverse("stadiums:edit", args=[stadium.pk]), self.stadium_data(name="اسم معدل"))
        stadium.refresh_from_db()
        self.assertEqual(stadium.name, "اسم معدل")
        self.assertEqual(stadium.status, Stadium.Status.PENDING)

    def test_toggle_bookings(self):
        stadium = make_stadium(self.owner)
        self.client.post(reverse("stadiums:toggle", args=[stadium.pk]))
        stadium.refresh_from_db()
        self.assertFalse(stadium.is_active)
        self.assertNotIn(stadium, Stadium.objects.public())

    def hours_data(self, stadium, changes=None):
        rows = sorted(stadium.working_hours.all(), key=lambda h: h.pk)
        data = {
            "form-TOTAL_FORMS": 7, "form-INITIAL_FORMS": 7, "form-MIN_NUM_FORMS": 0, "form-MAX_NUM_FORMS": 1000,
            "price_per_hour": "200", "slot_minutes": 60, "min_slots": 1, "cancel_hours": 3,
        }
        for i, h in enumerate(rows):
            data[f"form-{i}-id"] = h.pk
            data[f"form-{i}-opens_at"] = "16:00"
            data[f"form-{i}-closes_at"] = "23:00"
            for key, value in (changes or {}).get(i, {}).items():
                data[f"form-{i}-{key}"] = value
        return data

    def test_update_hours(self):
        stadium = make_stadium(self.owner)
        response = self.client.post(reverse("stadiums:hours", args=[stadium.pk]), self.hours_data(stadium, {0: {"is_closed": "on"}}))
        self.assertRedirects(response, reverse("stadiums:hours", args=[stadium.pk]))
        self.assertEqual(stadium.working_hours.filter(is_closed=True).count(), 1)
        self.assertEqual(stadium.working_hours.filter(closes_at=time(23)).count(), 7)

    def test_hours_cannot_all_be_closed(self):
        stadium = make_stadium(self.owner)
        data = self.hours_data(stadium, {i: {"is_closed": "on"} for i in range(7)})
        self.assertContains(self.client.post(reverse("stadiums:hours", args=[stadium.pk]), data), "لازم يكون الملعب فاتح")

    def test_hours_open_equals_close_rejected(self):
        stadium = make_stadium(self.owner)
        data = self.hours_data(stadium, {2: {"opens_at": "18:00", "closes_at": "18:00"}})
        self.assertContains(self.client.post(reverse("stadiums:hours", args=[stadium.pk]), data), "نفس الشي")

    def test_my_stadiums_list(self):
        make_stadium(self.owner, name="ملعبي الأول")
        make_stadium(make_user("other", User.Role.STADIUM_OWNER), name="ملعب غيري")
        response = self.client.get(reverse("stadiums:mine"))
        self.assertContains(response, "ملعبي الأول")
        self.assertNotContains(response, "ملعب غيري")


class HomeTests(TestCase):
    def test_home_shows_featured_stadiums(self):
        owner = make_user("owner", User.Role.STADIUM_OWNER)
        make_stadium(owner, name="ملعب مميز")
        response = self.client.get(reverse("home"))
        self.assertContains(response, "ملعب مميز")
        self.assertContains(response, reverse("stadiums:list"))

