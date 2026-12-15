from django.urls import path

from . import views

app_name = "market"

urlpatterns = [
    path("", views.service_list, name="list"),
    path("requests/", views.my_requests, name="requests"),
    path("requests/<int:pk>/", views.request_detail, name="request"),
    path("requests/<int:pk>/move/", views.request_move, name="move"),
    path("mine/", views.my_services, name="mine"),
    path("mine/new/", views.service_form, name="create"),
    path("mine/<int:pk>/edit/", views.service_form, name="edit"),
    path("<int:pk>/", views.service_detail, name="detail"),
]
