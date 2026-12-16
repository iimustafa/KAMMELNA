from django.core.management.base import BaseCommand

from professionals import badges, jobs
from professionals.models import Assessment


class Command(BaseCommand):
    help = ("Run queued commentary assessments (and retry stuck ones), and expire badges past their validity. "
            "Safe to run often, e.g. every 10 minutes from cron.")

    def handle(self, *args, **options):
        done = 0
        for assessment in jobs.pending():
            if assessment.status == Assessment.Status.PROCESSING:  # stuck: put it back first
                Assessment.objects.filter(pk=assessment.pk).update(status=Assessment.Status.QUEUED)
            result = jobs.assess(assessment.pk)
            done += result is not None
        expired = badges.expire_due()
        self.stdout.write(f"assessments processed: {done}; badges expired: {expired}")
