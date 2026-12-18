import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from professionals import services
from professionals.models import Album, Kind, PortfolioItem, ProRequest

from .helpers import ProCase, image_upload, person, pro


class PhotoUploadTests(ProCase):
    def setUp(self):
        super().setUp()
        self.user = person("shooter")
        self.profile = pro(self.user, Kind.PHOTOGRAPHER)
        self.client.force_login(self.user)

    def upload(self, *files, **data):
        return self.client.post(reverse("professionals:portfolio"), {"photos": list(files), **data})

    def test_upload_makes_preview_and_thumb_without_exif(self):
        self.upload(image_upload("a.jpg", size=(2400, 1600)), image_upload("b.png", "PNG"))
        self.assertEqual(PortfolioItem.objects.filter(profile=self.profile).count(), 2)
        item = PortfolioItem.objects.filter(profile=self.profile).order_by("pk").first()
        with Image.open(item.preview.path) as preview:
            self.assertLessEqual(max(preview.size), 1600)
            self.assertNotIn(0x010F, preview.getexif())
        with Image.open(item.thumb.path) as thumb:
            self.assertLessEqual(max(thumb.size), 480)
        self.assertEqual((item.width, item.height), (2400, 1600))

    def test_rejects_non_images_and_saves_nothing(self):
        fake = SimpleUploadedFile("evil.jpg", b"<?php echo 1; ?>", content_type="image/jpeg")
        page = self.upload(image_upload("ok.jpg"), fake)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(PortfolioItem.objects.count(), 0)

    def test_rejects_gif(self):
        buf = io.BytesIO()
        Image.new("RGB", (50, 50)).save(buf, "GIF")
        self.upload(SimpleUploadedFile("a.gif", buf.getvalue(), content_type="image/gif"))
        self.assertEqual(PortfolioItem.objects.count(), 0)

    def test_too_many_files(self):
        with self.settings(PRO_PHOTOS_PER_UPLOAD=2):
            self.upload(image_upload("1.jpg"), image_upload("2.jpg"), image_upload("3.jpg"))
        self.assertEqual(PortfolioItem.objects.count(), 0)

    def test_albums_feature_archive_delete(self):
        self.client.post(reverse("professionals:portfolio"), {"title": "نهائي الحي", "is_public": "on"})
        album = Album.objects.get(profile=self.profile)
        self.upload(image_upload("a.jpg"), image_upload("b.jpg"), album=album.pk)
        first, second = PortfolioItem.objects.filter(album=album).order_by("order", "pk")
        self.client.post(reverse("professionals:item_action", args=[first.pk, "feature"]))
        first.refresh_from_db()
        self.assertTrue(first.is_featured)
        self.client.post(reverse("professionals:item_action", args=[second.pk, "archive"]))
        second.refresh_from_db()
        self.assertTrue(second.is_archived)
        path = second.original.path
        self.client.post(reverse("professionals:item_action", args=[second.pk, "delete"]))
        self.assertFalse(PortfolioItem.objects.filter(pk=second.pk).exists())
        import os
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.client.get(reverse("professionals:album_edit", args=[album.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("professionals:item_edit", args=[first.pk])).status_code, 200)

    def test_cannot_touch_someone_elses_photo(self):
        self.upload(image_upload("a.jpg"))
        item = PortfolioItem.objects.get()
        other = person("other")
        pro(other, Kind.PHOTOGRAPHER)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("professionals:item_action", args=[item.pk, "delete"])).status_code, 404)
        self.assertTrue(PortfolioItem.objects.filter(pk=item.pk).exists())


class PhotoVisibilityTests(ProCase):
    def setUp(self):
        super().setUp()
        self.user = person("vis")
        self.profile = pro(self.user, Kind.PHOTOGRAPHER)
        self.item = services.add_photos(self.profile, [image_upload("a.jpg")])[0]

    def url(self, size):
        return reverse("professionals:photo", args=[self.item.pk, size])

    def test_public_gets_preview_never_original(self):
        self.assertEqual(self.client.get(self.url("thumb")).status_code, 200)
        self.assertEqual(self.client.get(self.url("preview")).status_code, 200)
        self.assertEqual(self.client.get(self.url("original")).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url("original")).status_code, 200)

    def test_hidden_photo_and_unpublished_profile(self):
        self.item.is_public = False
        self.item.save()
        self.assertEqual(self.client.get(self.url("thumb")).status_code, 404)
        self.item.is_public = True
        self.item.save()
        self.profile.is_published = False
        self.profile.save()
        self.assertEqual(self.client.get(self.url("thumb")).status_code, 404)

    def test_private_album_hides_its_photos(self):
        album = Album.objects.create(profile=self.profile, title="خاص", is_public=False)
        self.item.album = album
        self.item.save()
        self.assertEqual(self.client.get(self.url("thumb")).status_code, 404)
        self.assertEqual(self.client.get(reverse("professionals:album", args=["photographer", "vis", album.pk])).status_code, 404)

    def test_staff_hidden(self):
        PortfolioItem.objects.filter(pk=self.item.pk).update(is_hidden_by_staff=True)
        self.assertEqual(self.client.get(self.url("preview")).status_code, 404)

    def test_range_requests(self):
        page = self.client.get(self.url("preview"), HTTP_RANGE="bytes=0-9")
        self.assertEqual(page.status_code, 206)
        self.assertEqual(len(b"".join(page.streaming_content) if page.streaming else page.content), 10)

    def test_verified_event_only_with_completed_request(self):
        from datetime import timedelta

        from django.utils import timezone

        from tournaments.models import Tournament
        organizer = person("org")
        cup = Tournament.objects.create(organizer=organizer, name="كأس الحي", city="الرياض", status=Tournament.Status.OPEN,
                                        starts_on=timezone.localdate() + timedelta(days=10),
                                        registration_closes=timezone.localdate() + timedelta(days=5), max_teams=4, min_players=1)
        self.item.tournament = cup
        self.item.save()
        self.assertFalse(services.verified_event(self.item))  # claimed, not proven
        job = ProRequest.objects.create(profile=self.profile, requester=organizer, service_type="photo_tournament", tournament=cup,
                                        starts_at=timezone.now() - timedelta(days=1), description="x", status="accepted")
        self.assertFalse(services.verified_event(self.item))
        ProRequest.objects.filter(pk=job.pk).update(status="completed")
        self.assertTrue(services.verified_event(self.item))
        self.assertContains(self.client.get(self.profile.get_absolute_url()), "عمل موثّق في تقسيمة")
