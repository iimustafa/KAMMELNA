from datetime import time, timedelta
from decimal import Decimal

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from notifications.models import Notification
from professionals.models import Kind
from professionals.tests.helpers import ProCase, image_upload, person, pro
from stadiums.tests import make_user
from tournaments.models import Tournament

from . import services
from .models import BlockedDay, Category, RequestEvent, Service, ServiceOption, ServiceQuote, ServiceRequest, ServiceReview
from .services import MarketError, act, actions, move, place_request

S = ServiceRequest.Status


class MarketCase(ProCase):
    def setUp(self):
        super().setUp()
        self.provider = make_user("pro", User.Role.PROVIDER, first_name="مقدم")
        self.player = make_user("pl", first_name="لاعب")
        self.organizer = make_user("org", User.Role.ORGANIZER)
        self.service = Service.objects.create(
            provider=self.provider, category=Category.PHOTOGRAPHER, title="تصوير مباريات", description="تصوير",
            city="الرياض", price=Decimal("300"), duration_minutes=120,
        )
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def place(self, service=None, by=None, **extra):
        data = {"needed_on": self.tomorrow, "details": "مباراة الخميس", "start_time": time(20)}
        data.update(extra)
        with self.captureOnCommitCallbacks(execute=True):
            return place_request(service or self.service, by=by or self.player, **data)

    def do(self, user, item, action, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return act(user, item, action, **extra)

    def later(self, item, hours=1):
        return item.starts_at + timedelta(hours=hours)


class BookingFlowTests(MarketCase):
    def test_fixed_price_flow_needs_customer_confirmation(self):
        item = self.place()
        self.assertEqual(item.status, S.PENDING)
        self.assertEqual(item.estimated_price, Decimal("300"))
        self.assertTrue(Notification.objects.filter(user=self.provider, kind=Notification.Kind.SERVICE).exists())
        self.assertIn("accept", dict(actions(self.provider, item)))
        self.assertNotIn("accept", dict(actions(self.player, item)))
        with self.assertRaises(MarketError):
            act(self.player, item, "accept")
        item = self.do(self.provider, item, "accept", note="أبشر")
        self.assertEqual(item.status, S.ACCEPTED)  # not booked until the customer confirms
        self.assertEqual(item.agreed_price, Decimal("300"))
        self.assertTrue(Notification.objects.filter(user=self.player, title__contains="قبل").exists())
        item = self.do(self.player, item, "confirm")
        self.assertEqual(item.status, S.CONFIRMED)
        with self.assertRaises(MarketError):  # can't complete before it starts
            act(self.provider, item, "complete")
        with self.captureOnCommitCallbacks(execute=True):
            item = act(self.provider, item, "complete", now=self.later(item))
        self.assertEqual(item.status, S.COMPLETED)
        with self.assertRaises(MarketError):  # completed is final
            act(self.player, item, "cancel", now=self.later(item))
        self.assertEqual([e.action for e in item.events.order_by("pk")], ["created", "accepted", "confirmed", "completed"])

    def test_quote_flow(self):
        self.service.pricing, self.service.price = Service.Pricing.QUOTE, None
        self.service.save()
        item = self.place()
        self.assertIsNone(item.estimated_price)
        self.assertNotIn("accept", dict(actions(self.provider, item)))  # nothing to accept at: quote first
        new_day = self.tomorrow + timedelta(days=2)
        item = self.do(self.provider, item, "quote", price=Decimal("450"), proposed_day=new_day, proposed_time=time(18))
        self.assertEqual(item.status, S.QUOTED)
        self.assertTrue(Notification.objects.filter(user=self.player, title__contains="عرض").exists())
        item = self.do(self.player, item, "reject_quote")
        self.assertEqual(item.status, S.PENDING)
        item = self.do(self.provider, item, "quote", price=Decimal("400"), proposed_day=new_day, proposed_time=time(18))
        item = self.do(self.player, item, "accept_quote")
        self.assertEqual(item.status, S.CONFIRMED)
        self.assertEqual(item.agreed_price, Decimal("400"))
        self.assertEqual(item.needed_on, new_day)  # the reschedule suggestion was taken
        self.assertEqual(item.start_time, time(18))
        statuses = list(item.quotes.order_by("pk").values_list("status", flat=True))
        self.assertEqual(statuses, [ServiceQuote.Status.REJECTED, ServiceQuote.Status.ACCEPTED])

    def test_decline_and_cancel(self):
        item = self.do(self.provider, self.place(), "decline", note="مشغول")
        self.assertEqual(item.status, S.DECLINED)
        self.assertEqual(actions(self.player, item), [])
        other = self.place(needed_on=self.tomorrow + timedelta(days=1))
        other = self.do(self.player, other, "cancel", note="تغيرت الخطة")
        self.assertEqual(other.status, S.CANCELLED)
        self.assertEqual(other.cancelled_by, self.player)
        self.assertTrue(Notification.objects.filter(user=self.provider, title="الحجز انلغى").exists())

    def test_late_cancellation_by_customer_is_blocked(self):
        item = self.do(self.provider, self.place(), "accept")
        item = self.do(self.player, item, "confirm")
        close = item.starts_at - timedelta(hours=2)
        self.assertNotIn("cancel", dict(actions(self.player, item, now=close)))
        self.assertIn("cancel", dict(actions(self.provider, item, now=close)))
        with self.assertRaises(MarketError):
            act(self.player, item, "cancel", now=close)

    def test_strangers_cannot_act(self):
        item = self.place()
        stranger = make_user("stranger")
        self.assertEqual(actions(stranger, item), [])
        with self.assertRaises(MarketError):
            act(stranger, item, "cancel")

    def test_legacy_move_still_works(self):
        item = self.place()
        with self.captureOnCommitCallbacks(execute=True):
            move(item, by=self.player, to=S.CANCELLED)
        item.refresh_from_db()
        self.assertEqual(item.status, S.CANCELLED)


class BookingRulesTests(MarketCase):
    def test_basic_rules(self):
        with self.assertRaises(MarketError):  # own service
            self.place(by=self.provider)
        with self.assertRaises(MarketError):  # past date
            self.place(needed_on=self.tomorrow - timedelta(days=3))
        for role in (User.Role.STADIUM_OWNER, User.Role.SCOUT):
            with self.assertRaises(MarketError):
                self.place(by=make_user(f"x-{role}", role))
        self.service.status = Service.Status.PAUSED
        self.service.save()
        with self.assertRaises(MarketError):
            self.place()

    def test_duplicate_open_request_blocked(self):
        self.place()
        with self.assertRaises(MarketError):
            self.place(start_time=time(10))

    def test_working_days_and_blocked_days(self):
        self.service.available_days = Service.pack([(self.tomorrow.weekday() + 1) % 7])
        self.service.save()
        with self.assertRaises(MarketError):
            self.place()
        self.service.available_days = ""
        self.service.save()
        BlockedDay.objects.create(provider=self.provider, day=self.tomorrow)
        with self.assertRaises(MarketError):
            self.place()

    def test_overlap_with_confirmed_booking(self):
        first = self.do(self.provider, self.place(), "accept")
        self.do(self.player, first, "confirm")
        other = make_user("other")
        with self.assertRaises(MarketError):  # 20:00-22:00 already booked
            self.place(by=other, start_time=time(21))
        later = self.place(by=other, start_time=time(23))
        self.assertEqual(later.status, S.PENDING)

    def test_options_add_to_the_estimate_or_force_a_quote(self):
        video = ServiceOption.objects.create(service=self.service, name="فيديو ملخص", price=Decimal("100"))
        item = self.place(options=[video])
        self.assertEqual(item.estimated_price, Decimal("400"))
        custom = ServiceOption.objects.create(service=self.service, name="طائرة درون")
        item = self.place(by=make_user("p2"), options=[custom])
        self.assertIsNone(item.estimated_price)
        foreign = ServiceOption.objects.create(
            service=Service.objects.create(provider=make_user("p3", User.Role.PROVIDER), category=Category.OTHER, title="x",
                                           description="x", city="الرياض", price=1), name="x", price=1)
        with self.assertRaises(MarketError):
            self.place(by=make_user("p4"), options=[foreign])

    @override_settings(MARKET_REQUESTS_PER_DAY=2)
    def test_daily_limit(self):
        self.place()
        self.place(needed_on=self.tomorrow + timedelta(days=1))
        with self.assertRaises(MarketError):
            self.place(needed_on=self.tomorrow + timedelta(days=2))

    def test_tournament_link_only_for_its_organizer(self):
        today = timezone.localdate()
        cup = Tournament.objects.create(name="كأس", organizer=self.organizer, city="الرياض", starts_on=today + timedelta(days=5),
                                        registration_closes=today + timedelta(days=3), max_teams=8, min_players=3)
        with self.assertRaises(MarketError):
            self.place(tournament=cup)
        item = self.place(by=self.organizer, tournament=cup)
        self.assertEqual(item.tournament, cup)


class EventIntegrationTests(MarketCase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        self.cup = Tournament.objects.create(name="كأس", organizer=self.organizer, city="الرياض",
                                             starts_on=today + timedelta(days=5), registration_closes=today + timedelta(days=3),
                                             max_teams=8, min_players=3)

    def test_cancelling_a_tournament_cancels_its_bookings(self):
        from tournaments.services import cancel

        item = self.do(self.provider, self.place(by=self.organizer, tournament=self.cup), "accept")
        with self.captureOnCommitCallbacks(execute=True):
            cancel(self.cup, by=self.organizer, reason="ظروف")
        item.refresh_from_db()
        self.assertEqual(item.status, S.CANCELLED)
        self.assertTrue(item.events.filter(action="event_cancelled").exists())
        self.assertTrue(Notification.objects.filter(user=self.provider, title__contains="إلغاء الفعالية").exists())

    def test_changing_tournament_dates_tells_booked_providers(self):
        item = self.place(by=self.organizer, tournament=self.cup)
        with self.captureOnCommitCallbacks(execute=True):
            services.event_changed(tournament=self.cup, note="تغيّر: تاريخ البداية")
        self.assertTrue(item.events.filter(action="event_changed").exists())
        self.assertTrue(Notification.objects.filter(user=self.provider, body__contains="تاريخ البداية").exists())

    def test_reminder_sent_once(self):
        item = self.do(self.provider, self.place(), "accept")
        item = self.do(self.player, item, "confirm")
        moment = item.starts_at - timedelta(hours=3)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(services.send_reminders(now=moment), 1)
            self.assertEqual(services.send_reminders(now=moment), 0)


class ReviewTests(MarketCase):
    def completed(self):
        item = self.do(self.player, self.do(self.provider, self.place(), "accept"), "confirm")
        with self.captureOnCommitCallbacks(execute=True):
            return act(self.provider, item, "complete", now=self.later(item))

    def test_reviews_only_after_completion(self):
        item = self.place()
        with self.assertRaises(MarketError):
            services.add_review(self.player, item, rating=5)

    def test_review_response_and_report(self):
        item = self.completed()
        with self.assertRaises(MarketError):
            services.add_review(self.provider, item, rating=5)
        with self.captureOnCommitCallbacks(execute=True):
            review = services.add_review(self.player, item, rating=4, quality=5, punctuality=3, comment="ممتاز")
        with self.assertRaises(MarketError):
            services.add_review(self.player, item, rating=5)
        self.assertEqual(services.rating_for(service=self.service), (4.0, 1))
        with self.assertRaises(MarketError):
            services.respond_review(self.player, review, "x")
        services.respond_review(self.provider, review, "شكرًا")
        services.report_review(self.provider, review, "مو دقيق")
        review.refresh_from_db()
        self.assertEqual(review.response, "شكرًا")
        self.assertIsNotNone(review.reported_at)
        with self.assertRaises(MarketError):
            services.report_review(self.provider, review, "مرة ثانية")

    def test_review_page_flow(self):
        item = self.completed()
        self.client.force_login(self.player)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("market:review", args=[item.pk]), {"rating": "5", "comment": "رهيب"})
        self.assertTrue(ServiceReview.objects.filter(request=item, rating=5).exists())
        self.assertContains(self.client.get(self.service.get_absolute_url()), "رهيب")


class ListingTests(MarketCase):
    def test_hidden_listings_are_not_public(self):
        for status in (Service.Status.DRAFT, Service.Status.PAUSED, Service.Status.ARCHIVED):
            self.service.status = status
            self.service.save()
            self.assertNotContains(self.client.get(reverse("market:list")), "تصوير مباريات")
            self.assertEqual(self.client.get(self.service.get_absolute_url()).status_code, 404)
        self.client.force_login(self.provider)
        self.assertEqual(self.client.get(self.service.get_absolute_url()).status_code, 200)

    def test_status_transitions(self):
        services.set_listing_status(self.service, by=self.provider, to=Service.Status.PAUSED)
        self.assertFalse(Service.objects.active().filter(pk=self.service.pk).exists())
        with self.assertRaises(MarketError):
            services.set_listing_status(self.service, by=make_user("x", User.Role.PROVIDER), to=Service.Status.PUBLISHED)
        services.set_listing_status(self.service, by=self.provider, to=Service.Status.PUBLISHED)
        self.assertTrue(Service.objects.active().filter(pk=self.service.pk).exists())

    def test_quote_listing_has_no_price_and_priced_listing_needs_one(self):
        from django.db import IntegrityError, transaction

        with self.assertRaises(IntegrityError), transaction.atomic():
            Service.objects.create(provider=self.provider, category=Category.OTHER, title="x", description="x", city="الرياض",
                                   pricing=Service.Pricing.FIXED, price=None)
        quote = Service.objects.create(provider=self.provider, category=Category.OTHER, title="حسب الطلب", description="x",
                                       city="الرياض", pricing=Service.Pricing.QUOTE)
        self.assertTrue(quote.needs_quote)

    def test_create_listing_page(self):
        self.client.force_login(self.provider)
        response = self.client.post(reverse("market:create"), {
            "category": Category.PHOTOGRAPHER, "title": "تصوير بطولات", "description": "تصوير كامل", "city": "جدة",
            "service_area": "مكة", "pricing": Service.Pricing.FROM, "price": "500", "unit": Service.Unit.EVENT,
            "photos_count": "200", "day_choices": ["4", "5"],
        })
        listing = Service.objects.get(title="تصوير بطولات")
        self.assertRedirects(response, reverse("market:manage", args=[listing.pk]))
        self.assertEqual(listing.status, Service.Status.DRAFT)
        self.assertEqual(listing.day_list, [4, 5])
        self.assertEqual(listing.area_list, ["جدة", "مكة"])

    def test_players_without_crew_profile_cannot_list(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(reverse("market:mine")).status_code, 403)
        self.client.force_login(self.organizer)
        self.assertEqual(self.client.get(reverse("market:create")).status_code, 403)

    def test_crew_member_lists_only_their_kind_and_listing_links_profile(self):
        crew = person("crewman")
        profile = pro(crew, Kind.REFEREE)
        self.assertEqual(services.allowed_categories(crew), [Category.REFEREE])
        listing = Service(provider=crew, category=Category.REFEREE, title="تحكيم", description="x", city="الرياض", price=100)
        services.save_listing(listing, by=crew)
        self.assertEqual(listing.pro_profile, profile)
        bad = Service(provider=crew, category=Category.PHOTOGRAPHER, title="x", description="x", city="الرياض", price=1)
        with self.assertRaises(MarketError):
            services.save_listing(bad, by=crew)

    def test_gallery_images_are_validated(self):
        image = services.add_image(self.service, by=self.provider, upload=image_upload())
        self.assertTrue(image.image.name.endswith(".jpg"))
        from django.core.files.uploadedfile import SimpleUploadedFile

        with self.assertRaises(MarketError):
            services.add_image(self.service, by=self.provider, upload=SimpleUploadedFile("x.jpg", b"not an image"))
        with self.assertRaises(MarketError):
            services.add_image(self.service, by=make_user("thief", User.Role.PROVIDER), upload=image_upload())

    def test_other_provider_cannot_manage(self):
        self.client.force_login(make_user("other", User.Role.PROVIDER))
        self.assertEqual(self.client.get(reverse("market:manage", args=[self.service.pk])).status_code, 404)
        self.client.post(reverse("market:listing_action", args=[self.service.pk, "status"]), {"to": "archived"})
        self.service.refresh_from_db()
        self.assertEqual(self.service.status, Service.Status.PUBLISHED)

    def test_block_day_from_dashboard(self):
        self.client.force_login(self.provider)
        self.client.post(reverse("market:availability"), {"day": self.tomorrow.isoformat()})
        self.assertTrue(BlockedDay.objects.filter(provider=self.provider, day=self.tomorrow).exists())
        self.assertNotContains(self.client.get(reverse("market:list"), {"date": self.tomorrow.isoformat()}), "تصوير مباريات")


class DiscoveryTests(MarketCase):
    def setUp(self):
        super().setUp()
        self.cheap = Service.objects.create(provider=make_user("p2", User.Role.PROVIDER), category=Category.REFEREE,
                                            title="حكم ودي", description="x", city="جدة", price=Decimal("100"))

    def test_filters(self):
        url = reverse("market:list")
        page = self.client.get(url, {"category": Category.REFEREE})
        self.assertContains(page, "حكم ودي")
        self.assertNotContains(page, "تصوير مباريات")
        page = self.client.get(url, {"city": "جدة"})
        self.assertContains(page, "حكم ودي")
        self.assertNotContains(page, "تصوير مباريات")
        page = self.client.get(url, {"price_max": "150"})
        self.assertContains(page, "حكم ودي")
        self.assertNotContains(page, "تصوير مباريات")
        self.assertContains(self.client.get(url, {"q": "تصوير"}), "تصوير مباريات")
        self.assertNotContains(self.client.get(url, {"rating": "4"}), "حكم ودي")  # no reviews yet

    def test_sort_and_bad_input_are_safe(self):
        page = self.client.get(reverse("market:list"), {"sort": "price", "price_max": "abc", "date": "nope", "page": "x"})
        self.assertEqual(page.status_code, 200)
        content = page.content.decode()
        self.assertLess(content.index("حكم ودي"), content.index("تصوير مباريات"))

    def test_compare(self):
        page = self.client.get(reverse("market:compare"), {"ids": [self.service.pk, self.cheap.pk]})
        self.assertContains(page, "حكم ودي")
        self.assertContains(page, "تصوير مباريات")

    def test_provider_page(self):
        self.assertContains(self.client.get(reverse("market:provider", args=["pro"])), "تصوير مباريات")
        self.assertEqual(self.client.get(reverse("market:provider", args=["pl"])).status_code, 404)

    def test_crew_listing_shows_real_samples_with_honest_labels(self):
        crew = person("ref")
        pro(crew, Kind.REFEREE)
        listing = Service(provider=crew, category=Category.REFEREE, title="تحكيم دوري", description="x", city="الرياض", price=200)
        services.save_listing(listing, by=crew)
        page = self.client.get(listing.get_absolute_url())
        self.assertContains(page, "ملفه في طاقم المباريات")
        self.assertContains(page, "ما فيه مؤهل رسمي موثّق")


class RequestPagesTests(MarketCase):
    def test_request_page_is_private(self):
        item = self.place()
        self.client.force_login(make_user("stranger"))
        self.assertEqual(self.client.get(item.get_absolute_url()).status_code, 403)
        self.client.force_login(self.provider)
        page = self.client.get(item.get_absolute_url())
        self.assertContains(page, "اقبل بالسعر المعروض")
        self.assertNotContains(page, "pl@example.com")  # contact details only after confirmation

    def test_place_and_act_through_pages(self):
        self.client.force_login(self.player)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.service.get_absolute_url(), {
                "needed_on": self.tomorrow.isoformat(), "start_time": "20:00", "location": "ملعب النخيل", "details": "مباراة ودية"})
        item = ServiceRequest.objects.get(requester=self.player)
        self.assertRedirects(response, item.get_absolute_url())
        self.client.force_login(self.provider)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("market:act", args=[item.pk]), {"action": "accept"})
        self.client.force_login(self.player)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("market:act", args=[item.pk]), {"action": "confirm"})
        item.refresh_from_db()
        self.assertEqual(item.status, S.CONFIRMED)
        self.assertContains(self.client.get(item.get_absolute_url()), "pro@example.com")
        self.assertEqual(RequestEvent.objects.filter(request=item).count(), 3)

    def test_stranger_cannot_post_actions(self):
        item = self.place()
        self.client.force_login(make_user("stranger"))
        self.assertEqual(self.client.post(reverse("market:act", args=[item.pk]), {"action": "cancel"}).status_code, 403)

    def test_provider_dashboard(self):
        self.place()
        self.client.force_login(self.provider)
        page = self.client.get(reverse("market:mine"), follow=True)  # a provider's home page is the dashboard
        self.assertRedirects(page, reverse("player:home"))
        self.assertContains(page, "تنتظر ردك")
        self.assertContains(page, "لاعب")
        self.assertEqual(self.client.get(reverse("market:incoming"), {"status": "pending"}).status_code, 200)

    def test_customer_requests_page(self):
        self.place()
        self.client.force_login(self.player)
        self.assertContains(self.client.get(reverse("market:requests")), "تصوير مباريات")
        self.assertNotContains(self.client.get(reverse("market:requests"), {"show": "history"}), "تصوير مباريات")


class CategoryOptionsTests(MarketCase):
    """«اعرض خدمة» keeps each category to its own options."""

    def post(self, **data):
        self.client.force_login(self.provider)
        base = {"title": "خدمة", "description": "وصف", "city": "الرياض", "pricing": Service.Pricing.FIXED, "price": "200"}
        base.update(data)
        return self.client.post(reverse("market:create"), base)

    def test_referee_keeps_only_referee_options(self):
        self.post(category=Category.REFEREE, title="حكم ساحة", unit=Service.Unit.MATCH, duration_minutes="90",
                  feature_choices=["center", "cards", "drone", "production"], pitch_choices=["5", "7"],
                  kit_type_choices=["home"], photos_count="300", revisions="3", delivery_days="4")
        listing = Service.objects.get(title="حكم ساحة")
        self.assertEqual(listing.features_display(), ["حكم ساحة", "معي صافرة وكروت"])  # a photographer's drone is dropped
        self.assertEqual(listing.pitch_sizes_display(), ["خماسي", "سباعي"])
        self.assertEqual(listing.kit_types, "")
        self.assertIsNone(listing.photos_count)
        self.assertIsNone(listing.revisions)
        self.assertIsNone(listing.delivery_days)
        self.assertEqual(listing.duration_minutes, 90)

    def test_kit_designer_keeps_design_options(self):
        self.post(category=Category.KIT_DESIGNER, title="تصميم", unit=Service.Unit.PROJECT, revisions="3", delivery_days="5",
                  kit_type_choices=["home", "goalkeeper"], feature_choices=["production", "center"], duration_minutes="90",
                  pitch_choices=["5"], day_choices=["4"])
        listing = Service.objects.get(title="تصميم")
        self.assertEqual(listing.kit_types_display(), ["طقم أساسي", "طقم حارس"])
        self.assertEqual(listing.features_display(), ["تصميم وتنفيذ"])
        self.assertEqual((listing.revisions, listing.delivery_days, listing.duration_minutes), (3, 5, None))
        self.assertEqual((listing.pitch_sizes, listing.available_days), ("", ""))

    def test_units_must_fit_the_category(self):
        response = self.post(category=Category.REFEREE, title="حكم بالقطعة", unit=Service.Unit.ITEM)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Service.objects.filter(title="حكم بالقطعة").exists())

    def test_form_page_groups_options_by_category(self):
        self.client.force_login(self.provider)
        page = self.client.get(reverse("market:create")).content.decode()
        self.assertIn('data-for="referee"', page)
        self.assertIn('data-for="kit_designer" data-field="kit_type_choices"', page)
        self.assertIn('id="listing-config"', page)

    def test_features_shown_and_filtered(self):
        self.service.features, self.service.pitch_sizes = ",photos,drone,", ",11,"
        self.service.save()
        self.assertContains(self.client.get(self.service.get_absolute_url()), "تصوير درون")
        url, link = reverse("market:list"), f'href="{self.service.get_absolute_url()}"'
        self.assertContains(self.client.get(url, {"category": "photographer", "feature": "drone"}), link)
        self.assertNotContains(self.client.get(url, {"category": "photographer", "feature": "live"}), link)
        self.assertNotContains(self.client.get(url, {"category": "photographer", "pitch": "5"}), link)
