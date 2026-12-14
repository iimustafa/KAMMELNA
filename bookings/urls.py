from django.urls import path

from . import views

app_name = "bookings"

urlpatterns = [
    path("", views.my_bookings, name="mine"),
    path("new/<int:stadium_pk>/", views.booking_new, name="new"),
    path("<str:reference>/", views.booking_detail, name="detail"),
    path("<str:reference>/cancel/", views.booking_cancel, name="cancel"),
    path("<str:reference>/review/", views.booking_review, name="review"),
]
