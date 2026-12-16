from django.urls import path

from . import views

app_name = "teams"

urlpatterns = [
    path("", views.my_teams, name="mine"),
    path("discover/", views.discover, name="discover"),
    path("new/", views.create, name="create"),
    path("invites/", views.invitations, name="invites"),
    path("invites/<int:invite_pk>/answer/", views.answer, name="answer"),
    path("invites/<int:invite_pk>/cancel/", views.cancel_invite, name="cancel_invite"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/dashboard/", views.dashboard, name="dashboard"),
    path("<int:pk>/members/", views.members_view, name="members"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/status/", views.set_status, name="status"),
    path("<int:pk>/invite/", views.invite, name="invite"),
    path("<int:pk>/join/", views.join, name="join"),
    path("<int:pk>/leave/", views.leave, name="leave"),
    path("<int:pk>/members/<int:user_pk>/", views.member_action, name="member"),
    path("<int:pk>/balance/", views.balance_view, name="balance"),
]
