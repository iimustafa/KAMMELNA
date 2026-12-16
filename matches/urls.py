from django.urls import path

from accounts.permissions import close_to_scouts

from . import views

app_name = "matches"

urlpatterns = close_to_scouts([
    path("", views.match_list, name="list"),
    path("new/", views.choose_booking, name="choose"),
    path("new/<str:reference>/", views.open_match, name="open"),
    path("<int:pk>/", views.match_detail, name="detail"),
    path("<int:pk>/edit/", views.edit_match, name="edit"),
    path("<int:pk>/cancel/", views.cancel, name="cancel"),
    path("<int:pk>/players/<int:entry_pk>/remove/", views.remove, name="remove"),
    path("<int:pk>/join/", views.join, name="join"),
    path("<int:pk>/leave/", views.leave, name="leave"),
    path("<int:pk>/qr.svg", views.match_qr, name="qr"),
    path("<int:pk>/checkin/<str:code>/", views.checkin, name="checkin"),
    path("<int:pk>/balance/", views.balance_view, name="balance"),
    path("<int:pk>/rate/", views.rate, name="rate"),
    path("<int:pk>/vote/", views.vote, name="vote"),
    path("<int:pk>/players/<int:entry_pk>/no-show/", views.no_show, name="no_show"),
])
