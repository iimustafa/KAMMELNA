"""Called by Apple Wallet and Google Wallet, under /wallet/."""
from django.urls import path

from . import views

app_name = "wallet"

urlpatterns = [
    path("img/hero.png", views.hero, name="hero"),
    path("add/<str:token>/", views.add_by_link, name="add"),
    path("img/icon-<int:size>.png", views.icon, name="icon"),
    path("card/sw.js", views.card_worker, name="card_worker"),
    path("card/<str:serial>/<str:key>/", views.card_page, name="card"),
    path("card/<str:serial>/<str:key>/manifest.webmanifest", views.card_manifest, name="card_manifest"),
    path("img/<str:serial>.png", views.picture, name="picture"),
    path("apple/v1/devices/<str:device_id>/registrations/<str:pass_type>/<str:serial>", views.apple_registration, name="apple_registration"),
    path("apple/v1/devices/<str:device_id>/registrations/<str:pass_type>", views.apple_updatable, name="apple_updatable"),
    path("apple/v1/passes/<str:pass_type>/<str:serial>", views.apple_latest, name="apple_latest"),
    path("apple/v1/log", views.apple_log, name="apple_log"),
]
