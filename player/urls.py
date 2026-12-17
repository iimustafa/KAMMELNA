from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "player"

urlpatterns = [
    path("", views.home, name="home"),
    path("notifications/", RedirectView.as_view(pattern_name="notifications:center"), name="notifications"),
    path("settings/", views.settings_view, name="settings"),
    path("passport/", views.my_passport, name="passport"),
    path("matches/", views.my_matches, name="matches"),
]
