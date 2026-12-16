"""The player's side of scouting: who may see them, and requests from scouts. Served under /me/scouts/."""
from django.urls import path

from accounts.permissions import close_to_organizers

from . import views

app_name = "scouts_me"

urlpatterns = close_to_organizers([
    path("", views.inbox, name="inbox"),
    path("privacy/", views.privacy, name="privacy"),
    path("requests/<int:pk>/", views.answer, name="answer"),
    path("blocked/<int:pk>/unblock/", views.unblock, name="unblock"),
])
