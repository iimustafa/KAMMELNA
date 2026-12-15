"""The player's own wallet endpoints, under /me/wallet/."""
from django.urls import path

from . import views

app_name = "wallet_me"

urlpatterns = [
    path("apple/", views.apple_download, name="apple"),
    path("google/", views.google_save, name="google"),
    path("add/", views.add_here, name="add"),
    path("card/reset/", views.card_reset, name="card_reset"),
]
