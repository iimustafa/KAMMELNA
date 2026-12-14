from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("signup/", views.SignUpView.as_view(), name="signup"),
    path("login/", views.KammelnaLoginView.as_view(), name="login"),
    path("logout/", views.KammelnaLogoutView.as_view(), name="logout"),
    path("profile/", views.my_profile, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),
    path("u/<str:username>/", views.PublicProfileView.as_view(), name="public_profile"),
]
