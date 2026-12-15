from django.urls import reverse

from scouting import services
from scouting.models import ScoutingNote, ScoutRequest

from .helpers import ScoutCase


class PageSmokeTests(ScoutCase):
    def test_every_scout_page_opens(self):
        services.add_player(self.scout, self.watchlist, self.player)
        note = ScoutingNote.objects.create(scout=self.scout, player=self.player, title="n")
        services.send_request(self.scout, self.player, ScoutRequest.Kind.TRIAL, trial_type="club", title="t",
                              message="m", scout_contact="c")
        with self.captureOnCommitCallbacks(execute=True):
            self.book()
        self.client.force_login(self.scout)
        for url in [reverse("scouting:dashboard"), reverse("scouting:profile"), reverse("scouting:discover"),
                    reverse("scouting:player", args=["p1"]), reverse("scouting:lists"),
                    reverse("scouting:list", args=[self.watchlist.pk]), reverse("scouting:compare") + "?p=p1",
                    reverse("scouting:alerts"), reverse("scouting:notes"), reverse("scouting:note", args=[note.pk]),
                    reverse("scouting:requests"), reverse("scouting:contact", args=["p1"]),
                    reverse("scouting:contact", args=["p1"]) + "?kind=trial"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.force_login(self.player)
        for url in [reverse("scouts_me:inbox"), reverse("scouts_me:privacy"), reverse("player:notifications")]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
