from django.urls import path

from . import views

app_name = "stadiums"

urlpatterns = [
    path("", views.stadium_list, name="list"),
    path("<int:pk>/", views.stadium_detail, name="detail"),
    path("mine/", views.my_stadiums, name="mine"),
    path("new/", views.stadium_create, name="create"),
    path("<int:pk>/edit/", views.stadium_edit, name="edit"),
    path("<int:pk>/hours/", views.stadium_hours, name="hours"),
    path("<int:pk>/photos/", views.stadium_photos, name="photos"),
    path("<int:pk>/photos/<int:photo_pk>/delete/", views.photo_delete, name="photo_delete"),
    path("<int:pk>/toggle/", views.stadium_toggle, name="toggle"),
    path("<int:pk>/bookings/", views.stadium_bookings, name="bookings"),
    path("<int:pk>/closures/new/", views.closure_add, name="closure_add"),
    path("<int:pk>/closures/<int:closure_pk>/delete/", views.closure_delete, name="closure_delete"),
]
