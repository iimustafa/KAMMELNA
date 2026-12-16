from django.urls import path

from accounts.permissions import close_to_scouts

from . import views

app_name = "tournaments"

urlpatterns = close_to_scouts([
    path("", views.tournament_list, name="list"),
    path("new/", views.create, name="create"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/fixtures/<int:fixture_pk>/", views.result, name="result"),
    path("<int:pk>/fixtures/<int:fixture_pk>/details/", views.fixture_page, name="fixture"),
    path("<int:pk>/fixtures/<int:fixture_pk>/events/", views.add_event, name="add_event"),
    path("<int:pk>/fixtures/<int:fixture_pk>/events/<int:event_pk>/delete/", views.remove_event, name="remove_event"),
    path("<int:pk>/<str:what>/", views.action, name="action"),
])
