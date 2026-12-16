from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from notifications import push
from notifications.categories import BY_SLUG, relevant
from notifications.services import notify


class Command(BaseCommand):
    help = ("Development only: send each account one test notification per category that applies to it, "
            "through the real delivery path (preferences, quiet hours, push). Titles say it's a test.")

    def add_arguments(self, parser):
        parser.add_argument("usernames", nargs="*", help="Accounts to test. Default: every demo_* account with a push device, plus admins.")
        parser.add_argument("--all-demo", action="store_true", help="Every demo_* account and admins, with or without a device.")

    def handle(self, usernames, all_demo, **options):
        if not settings.DEBUG:
            raise CommandError("For development only (DEBUG=True).")
        if usernames:
            users = list(User.objects.filter(username__in=usernames))
            missing = set(usernames) - {u.username for u in users}
            if missing:
                raise CommandError(f"Unknown accounts: {', '.join(sorted(missing))}")
        else:
            users = User.objects.filter(is_active=True).filter(username__startswith="demo_") | User.objects.filter(is_staff=True, is_active=True)
            if not all_demo:
                users = users.filter(push_subscriptions__isnull=False)
            users = list(users.distinct().order_by("role", "username"))
        if not users:
            raise CommandError("No accounts to test. Turn on notifications for an account first, or use --all-demo.")
        self.stdout.write("push: ready" if push.is_configured() else f"push: off ({push.config_problem()})")
        for user in users:
            sent = []
            for slug in relevant(user):
                category = BY_SLUG[slug]
                note = notify(user, category.kinds[0], f"تجربة: {category.label}",
                              f"إشعار تجريبي لحساب {user.get_role_display()}. يوصلك لأن «{category.label}» من إشعاراتك.",
                              "/notifications/", event="test")
                if note:
                    sent.append(category.label)
            devices = user.push_subscriptions.count()
            self.stdout.write(f"{user.username} ({user.get_role_display()}{', إدارة' if user.is_staff else ''}): "
                              f"{len(sent)} إشعار [{'، '.join(sent) or 'لا شي'}] · أجهزة التنبيه: {devices}")
