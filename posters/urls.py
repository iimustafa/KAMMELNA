from django.urls import path

from . import views

app_name = "posters"

urlpatterns = [
    path("<str:kind>/<int:pk>/", views.studio, name="studio"),
    path("<str:kind>/<int:pk>/preview.png", views.preview, name="preview"),
    path("<str:kind>/<int:pk>/save/", views.save, name="save"),
    path("saved/<int:poster_pk>/download/", views.download, name="download"),
    path("saved/<int:poster_pk>/delete/", views.delete, name="delete"),
]
