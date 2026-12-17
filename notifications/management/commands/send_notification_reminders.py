from django.core.management.base import BaseCommand

from notifications import push, routing


class Command(BaseCommand):
    help = "Reminders before matches, tournament games, bookings, hired professional jobs and marketplace bookings, tournament registration deadlines, and MVP results after voting closes. Run every 15 minutes."

    def handle(self, *args, **options):
        reminders = routing.send_reminders()
        results = routing.announce_results()
        from professionals import services as pro_services

        jobs = pro_services.send_reminders()
        from tournaments import services as tournament_services

        cups = tournament_services.run_scheduled()
        from player import achievements

        unlocked = achievements.sync_recent()
        from market import services as market_services

        bookings = market_services.send_reminders()
        self.stdout.write(f"reminders sent: {reminders}; matches checked for results: {results}; professional job reminders: {jobs}; "
                          f"marketplace booking reminders: {bookings}; achievements unlocked: {unlocked}")
        self.stdout.write(f"tournaments: registrations closed {cups['closed']}; closing tomorrow {cups['closing']}; "
                          f"game reminders {cups['reminded']}")
        problem = push.config_problem()
        self.stdout.write("push: ready" if not problem else f"push: off ({problem})")
