from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from notifications.models import Notification
from professionals import services
from professionals.models import Kind, ProRequest, ProReview

from .helpers import ProCase, minor, person, pro


class HiringBase(ProCase):
    def setUp(self):
        super().setUp()
        self.pro_user = person("snap")
        self.profile = pro(self.pro_user, Kind.PHOTOGRAPHER, contact_info="0555000111")
        self.client_user = person("captain", role=User.Role.ORGANIZER)

    def hire(self, **extra):
        data = dict(service_type="photo_match", starts_at=self.soon(), description="تصوير نهائي الحي", venue="ملعب النرجس")
        data.update(extra)
        return services.create_request(self.client_user, self.profile, **data)

    def past(self, item):
        ProRequest.objects.filter(pk=item.pk).update(starts_at=timezone.now() - timedelta(hours=3))
        item.refresh_from_db()
        return item


class HiringTests(HiringBase):
    def test_request_notifies_the_professional(self):
        item = self.hire()
        self.assertEqual(item.status, ProRequest.Status.PENDING)
        self.assertTrue(Notification.objects.filter(user=self.pro_user, kind="pro").exists())
        self.assertFalse(Notification.objects.filter(user=self.client_user, kind="pro").exists())

    def test_validation(self):
        with self.assertRaises(services.ProError):
            self.hire(service_type="ref_main")
        with self.assertRaises(services.ProError):
            self.hire(starts_at=timezone.now() - timedelta(hours=1))
        with self.assertRaises(services.ProError):
            services.create_request(self.pro_user, self.profile, service_type="photo_match", starts_at=self.soon(), description="x")
        when = self.soon()
        self.hire(starts_at=when)
        with self.assertRaises(services.ProError):
            self.hire(starts_at=when)  # same pending request

    def test_cannot_hire_unpublished_minor_or_as_scout(self):
        kid = pro(minor("kidcam"), Kind.PHOTOGRAPHER)
        with self.assertRaises(services.ProError):
            services.create_request(self.client_user, kid, service_type="photo_match", starts_at=self.soon(), description="x")
        scout = person("eyes", role=User.Role.SCOUT)
        with self.assertRaises(services.ProError):
            services.create_request(scout, self.profile, service_type="photo_match", starts_at=self.soon(), description="x")

    def test_full_lifecycle_and_contact_reveal(self):
        item = self.hire(requester_contact="0599888777")
        self.client.force_login(self.client_user)
        url = reverse("professionals:request", args=[item.pk])
        self.assertNotContains(self.client.get(url), "0555000111")
        with self.assertRaises(services.ProError):
            services.move(self.client_user, item, ProRequest.Status.ACCEPTED)  # only the professional accepts
        services.move(self.pro_user, item, ProRequest.Status.ACCEPTED, "حاضر")
        self.assertContains(self.client.get(url), "0555000111")
        self.assertTrue(Notification.objects.filter(user=self.client_user, title__contains="وافق").exists())
        with self.assertRaises(services.ProError):
            services.move(self.pro_user, item, ProRequest.Status.COMPLETED)  # the job hasn't happened yet
        item = self.past(item)
        services.move(self.pro_user, item, ProRequest.Status.COMPLETED)
        item.refresh_from_db()
        self.assertEqual(item.status, ProRequest.Status.COMPLETED)
        self.assertEqual(services.completed_jobs(self.profile), 1)

    def test_decline_hides_contact(self):
        item = self.hire()
        services.move(self.pro_user, item, ProRequest.Status.DECLINED, "مشغول")
        item.refresh_from_db()
        self.assertFalse(services.contact_visible(self.client_user, item))

    def test_requester_late_cancel_blocked(self):
        item = self.hire(starts_at=timezone.now() + timedelta(hours=3))
        services.move(self.pro_user, item, ProRequest.Status.ACCEPTED)
        item.refresh_from_db()
        with self.assertRaises(services.ProError):
            services.move(self.client_user, item, ProRequest.Status.CANCELLED)

    def test_strangers_cannot_see_requests(self):
        item = self.hire()
        self.client.force_login(person("nosy"))
        self.assertEqual(self.client.get(reverse("professionals:request", args=[item.pk])).status_code, 404)
        self.client.post(reverse("professionals:request_move", args=[item.pk]), {"to": "accepted"})
        item.refresh_from_db()
        self.assertEqual(item.status, ProRequest.Status.PENDING)

    def test_hire_page(self):
        self.client.force_login(self.client_user)
        url = reverse("professionals:hire", args=["photographer", "snap"])
        self.assertEqual(self.client.get(url).status_code, 200)
        page = self.client.post(url, {"service_type": "photo_match", "starts_at": self.soon().strftime("%Y-%m-%dT%H:%M"),
                                      "description": "تصوير", "venue": "ملعب"})
        item = ProRequest.objects.get()
        self.assertRedirects(page, item.get_absolute_url(), fetch_redirect_response=False)

    def test_reminders_once(self):
        item = self.hire(starts_at=timezone.now() + timedelta(hours=20))
        services.move(self.pro_user, item, ProRequest.Status.ACCEPTED)
        self.assertEqual(services.send_reminders(), 2)
        self.assertEqual(services.send_reminders(), 0)


class ReviewTests(HiringBase):
    def completed(self):
        item = self.hire()
        services.move(self.pro_user, item, ProRequest.Status.ACCEPTED)
        item = self.past(item)
        services.move(self.pro_user, item, ProRequest.Status.COMPLETED)
        item.refresh_from_db()
        return item

    def test_review_only_after_completion(self):
        item = self.hire()
        with self.assertRaises(services.ProError):
            services.add_review(self.client_user, item, 5)

    def test_one_review_per_job_by_requester_only(self):
        item = self.completed()
        with self.assertRaises(services.ProError):
            services.add_review(self.pro_user, item, 5)
        services.add_review(self.client_user, item, 4, "ممتاز")
        with self.assertRaises(services.ProError):
            services.add_review(self.client_user, item, 5)
        self.assertEqual(services.rating(self.profile), (4.0, 1))
        self.assertContains(self.client.get(self.profile.get_absolute_url()), "ممتاز")

    def test_rating_bounds(self):
        item = self.completed()
        with self.assertRaises(services.ProError):
            services.add_review(self.client_user, item, 9)

    def test_report_and_hide(self):
        item = self.completed()
        review = services.add_review(self.client_user, item, 1, "سيء")
        with self.assertRaises(services.ProError):
            services.report_review(self.client_user, review, "x")
        services.report_review(self.pro_user, review, "غير صحيح")
        ProReview.objects.filter(pk=review.pk).update(is_hidden=True)
        self.assertNotContains(self.client.get(self.profile.get_absolute_url()), "سيء")
