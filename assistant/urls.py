from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("", views.chat, name="chat"),
    path("new/", views.reset, name="reset"),
    path("panel/", views.panel, name="panel"),
]
