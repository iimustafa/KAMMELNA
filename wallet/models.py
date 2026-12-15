"""The player's digital passport card, and the Apple devices that hold it.

A player has at most one WalletPass. Its ``serial`` is the public membership number printed on the card
(random, never the database id). ``auth_token`` is the secret Apple Wallet sends back when it asks for updates.
"""
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no 0/O, 1/I: easy to read out loud


def new_serial():
    while True:
        serial = "KM-" + "".join(secrets.choice(ALPHABET) for _ in range(8))
        if not WalletPass.objects.filter(serial=serial).exists():
            return serial


def new_token():
    return secrets.token_urlsafe(24)


class WalletPass(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallet_pass")
    serial = models.CharField("رقم العضوية", max_length=20, unique=True, default=new_serial, editable=False)
    auth_token = models.CharField(max_length=64, default=new_token, editable=False)
    # Secret part of the home-screen card link (/wallet/card/<serial>/<card_key>/). Resetting it retires old links.
    card_key = models.CharField(max_length=64, default=new_token, editable=False)
    # Fingerprint of the card content last published, and when that content last changed (Apple's update tag).
    fingerprint = models.CharField(max_length=64, blank=True)
    content_updated_at = models.DateTimeField(default=timezone.now)
    apple_downloaded_at = models.DateTimeField("آخر تنزيل لـ Apple Wallet", null=True, blank=True)
    # Google: the save link was issued (the player may or may not have finished saving it), and the
    # content Google last received.
    google_link_issued_at = models.DateTimeField("آخر رابط Google Wallet", null=True, blank=True)
    google_fingerprint = models.CharField(max_length=64, blank=True)
    last_sync_error = models.CharField("آخر خطأ مزامنة", max_length=200, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "بطاقة محفظة"
        verbose_name_plural = "بطاقات المحفظة"

    def __str__(self):
        return f"{self.serial} · {self.user}"

    @property
    def update_tag(self):
        return str(int(self.content_updated_at.timestamp()))


class AppleDevice(models.Model):
    """A device that added a pass to Apple Wallet (it registers itself through the web service)."""
    library_id = models.CharField(max_length=128, unique=True)
    push_token = models.CharField(max_length=256)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.library_id[:12]


class AppleRegistration(models.Model):
    device = models.ForeignKey(AppleDevice, on_delete=models.CASCADE, related_name="registrations")
    wallet_pass = models.ForeignKey(WalletPass, on_delete=models.CASCADE, related_name="apple_registrations")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["device", "wallet_pass"], name="one_registration_per_device")]
