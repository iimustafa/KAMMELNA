from django.core.management.base import BaseCommand

from notifications.push import new_vapid_keys


class Command(BaseCommand):
    help = "Create a VAPID key pair for Web Push. Put both in the server's .env; keep the private key secret."

    def handle(self, *args, **options):
        private, public = new_vapid_keys()
        self.stdout.write("Add these to the server's .env (never commit them):\n")
        self.stdout.write(f"WEBPUSH_VAPID_PUBLIC_KEY={public}")
        self.stdout.write(f"WEBPUSH_VAPID_PRIVATE_KEY={private}")
        self.stdout.write("WEBPUSH_VAPID_SUBJECT=mailto:<an address you read>")
