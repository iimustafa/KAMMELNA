from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.center, name="center"),
    path("<int:pk>/open/", views.open_note, name="open"),
    path("<int:pk>/read/", views.read_note, name="read"),
    path("<int:pk>/dismiss/", views.dismiss, name="dismiss"),
    path("read-all/", views.read_all, name="read_all"),
    path("settings/", views.preferences_view, name="preferences"),
    path("push/subscribe/", views.push_subscribe, name="push_subscribe"),
    path("push/unsubscribe/", views.push_unsubscribe, name="push_unsubscribe"),
    path("push/test/", views.push_test, name="push_test"),
]
