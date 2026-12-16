from django.urls import path

from . import views

app_name = "market"

urlpatterns = [
    path("", views.service_list, name="list"),
    path("compare/", views.compare, name="compare"),
    path("requests/", views.my_requests, name="requests"),
    path("requests/<int:pk>/", views.request_detail, name="request"),
    path("requests/<int:pk>/act/", views.request_action, name="act"),
    path("requests/<int:pk>/move/", views.request_move, name="move"),
    path("requests/<int:pk>/review/", views.review, name="review"),
    path("reviews/<int:pk>/", views.review_reply, name="review_reply"),
    path("mine/", views.my_services, name="mine"),
    path("mine/incoming/", views.incoming, name="incoming"),
    path("mine/availability/", views.availability, name="availability"),
    path("mine/new/", views.service_form, name="create"),
    path("mine/<int:pk>/", views.manage, name="manage"),
    path("mine/<int:pk>/edit/", views.service_form, name="edit"),
    path("mine/<int:pk>/<str:what>/", views.listing_action, name="listing_action"),
    path("p/<str:username>/", views.provider_page, name="provider"),
    path("<int:pk>/", views.service_detail, name="detail"),
]
