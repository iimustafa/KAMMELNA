from django.core.management.base import BaseCommand

from scouting.alerts import send_reminders


class Command(BaseCommand):
    help = "Send scouts reminders before shared player activities (run every 15 minutes from cron)."

    def handle(self, *args, **options):
        self.stdout.write(f"Sent {send_reminders()} reminder(s).")
