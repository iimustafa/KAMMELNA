from django.urls import path

from . import views

app_name = "scouting"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("join/", views.join, name="join"),
    path("profile/", views.profile, name="profile"),
    path("discover/", views.discover, name="discover"),
    path("players/<str:username>/", views.player_page, name="player"),
    path("players/<str:username>/watch/", views.watch, name="watch"),
    path("players/<str:username>/notes/", views.add_note, name="add_note"),
    path("players/<str:username>/contact/", views.contact, name="contact"),
    path("notes/", views.notes, name="notes"),
    path("notes/<int:pk>/", views.edit_note, name="note"),
    path("lists/", views.lists, name="lists"),
    path("lists/<int:pk>/", views.watchlist, name="list"),
    path("entries/<int:pk>/", views.entry_action, name="entry"),
    path("compare/", views.compare, name="compare"),
    path("alerts/", views.alerts_page, name="alerts"),
    path("requests/", views.sent_requests, name="requests"),
]
