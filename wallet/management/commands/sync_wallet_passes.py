from django.core.management.base import BaseCommand

from wallet import services


class Command(BaseCommand):
    help = "Re-publish wallet cards whose content changed (run hourly from cron: finished matches add played games)."

    def handle(self, *args, **options):
        changed = services.sync_all()
        self.stdout.write(f"wallet: {changed} card(s) updated")
