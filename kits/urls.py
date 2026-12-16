from django.urls import path

from . import views

app_name = "kits"

urlpatterns = [
    path("", views.design_list, name="list"),
    path("new/", views.create, name="create"),
    path("new/save/", views.save, name="create_save"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.edit, name="edit"),
    path("<int:pk>/save/", views.save, name="save"),
    path("<int:pk>/duplicate/", views.duplicate, name="duplicate"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/spec/", views.spec, name="spec"),
    path("<int:pk>/files/<str:which>/", views.file, name="file"),
]
