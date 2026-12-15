from django.core.management.base import BaseCommand

from wallet import apple, google


class Command(BaseCommand):
    help = "Show whether Apple Wallet and Google Wallet are configured (setting names only, never secrets)."

    def add_arguments(self, parser):
        parser.add_argument("--google-class", action="store_true", help="create or update the Google Wallet class")

    def handle(self, *args, **options):
        problem = apple.config_problem()
        if problem:
            self.stdout.write(f"Apple Wallet: off ({problem})")
        else:
            apple.credentials()  # raises if the certificate or password is wrong
            url = apple.web_service_url()
            self.stdout.write("Apple Wallet: ready, certificate loads" + ("" if url else " (no HTTPS web service URL: cards won't auto-update)"))
        problem = google.config_problem()
        self.stdout.write(f"Google Wallet: off ({problem})" if problem else f"Google Wallet: ready, class {google.class_id()}")
        if options["google_class"] and not problem:
            google.ensure_class(update=True)
            self.stdout.write("Google Wallet class created/updated")
