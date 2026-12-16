from django.core.management.base import BaseCommand

from notifications import push, routing


class Command(BaseCommand):
    help = "Reminders before matches and bookings, and MVP results after voting closes. Run every 15 minutes."

    def handle(self, *args, **options):
        reminders = routing.send_reminders()
        results = routing.announce_results()
        self.stdout.write(f"reminders sent: {reminders}; matches checked for results: {results}")
        problem = push.config_problem()
        self.stdout.write("push: ready" if not problem else f"push: off ({problem})")
