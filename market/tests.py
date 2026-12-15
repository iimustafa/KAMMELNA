from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from notifications.models import Notification
from stadiums.tests import make_user

from .models import Category, Service, ServiceRequest
from .services import MarketError, move, place_request

S = ServiceRequest.Status


class MarketTests(TestCase):
    def setUp(self):
        self.provider = make_user("pro", User.Role.PROVIDER)
        self.player = make_user("pl")
        self.service = Service.objects.create(
            provider=self.provider, category=Category.choices[0][0], title="تصوير مباريات", description="تصوير",
            city="الرياض", price=Decimal("300"),
        )
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def test_request_flow(self):
        request = place_request(self.service, by=self.player, needed_on=self.tomorrow, details="مباراة الخميس")
        self.assertTrue(Notification.objects.filter(user=self.provider, kind=Notification.Kind.SERVICE).exists())
        with self.assertRaises(MarketError):  # the requester can't accept their own request
            move(request, by=self.player, to=S.ACCEPTED)
        move(request, by=self.provider, to=S.ACCEPTED, note="أبشر")
        self.assertEqual(request.provider_note, "أبشر")
        self.assertTrue(Notification.objects.filter(user=self.player, title__contains="انقبل").exists())
        move(request, by=self.provider, to=S.COMPLETED)
        with self.assertRaises(MarketError):  # completed is final
            move(request, by=self.player, to=S.CANCELLED)

    def test_rules(self):
        with self.assertRaises(MarketError):
            place_request(self.service, by=self.provider, needed_on=self.tomorrow, details="x")
        with self.assertRaises(MarketError):
            place_request(self.service, by=self.player, needed_on=self.tomorrow - timedelta(days=3), details="x")
        request = place_request(self.service, by=self.player, needed_on=self.tomorrow, details="x")
        with self.assertRaises(MarketError):
            move(request, by=make_user("stranger"), to=S.CANCELLED)
        move(request, by=self.player, to=S.CANCELLED)

    def test_request_page_private(self):
        request = place_request(self.service, by=self.player, needed_on=self.tomorrow, details="x")
        self.client.force_login(make_user("stranger"))
        self.assertEqual(self.client.get(reverse("market:request", args=[request.pk])).status_code, 403)
        self.client.force_login(self.provider)
        self.assertEqual(self.client.get(reverse("market:request", args=[request.pk])).status_code, 200)

    def test_list(self):
        self.assertContains(self.client.get(reverse("market:list")), "تصوير مباريات")
