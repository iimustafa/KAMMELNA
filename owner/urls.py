from django.urls import path

from . import views

app_name = "owner"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("bookings/", views.bookings, name="bookings"),
    path("bookings/<str:reference>/<slug:action>/", views.booking_action, name="booking_action"),
    path("calendar/", views.calendar, name="calendar"),
    path("customers/", views.customers, name="customers"),
    path("customers/<int:pk>/", views.customer_detail, name="customer"),
    path("reports/", views.reports, name="reports"),
    path("reviews/", views.reviews, name="reviews"),
    path("reviews/<int:pk>/reply/", views.review_reply, name="review_reply"),
    path("settings/", views.settings_view, name="settings"),
]
