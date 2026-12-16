from django.urls import path

from accounts.permissions import close_to_scouts

from . import views

app_name = "tournaments"

urlpatterns = close_to_scouts([
    path("", views.tournament_list, name="list"),
    path("new/", views.create, name="create"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/register/", views.register_page, name="register"),
    path("<int:pk>/manage/", views.manage, name="manage"),
    path("<int:pk>/bracket/", views.bracket_page, name="bracket"),
    path("<int:pk>/bracket/draw/", views.draw, name="draw"),
    path("<int:pk>/bracket/reset/", views.reset, name="reset"),
    path("<int:pk>/seeds/", views.save_seeds, name="seeds"),
    path("<int:pk>/entries/<int:entry_pk>/<str:decision>/", views.decide_entry, name="decide"),
    path("<int:pk>/fixtures/", views.fixtures_page, name="fixtures"),
    path("<int:pk>/fixtures/<int:fixture_pk>/", views.fixture_page, name="fixture"),
    path("<int:pk>/fixtures/<int:fixture_pk>/quick/", views.result, name="result"),
    path("<int:pk>/fixtures/<int:fixture_pk>/<str:what>/", views.fixture_action, name="fixture_action"),
    path("<int:pk>/results/", views.results_page, name="results"),
    path("<int:pk>/stats/", views.stats_page, name="stats"),
    path("<int:pk>/crew/", views.crew_page, name="crew"),
    path("<int:pk>/<str:what>/", views.action, name="action"),
])
