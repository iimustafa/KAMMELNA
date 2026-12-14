from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView

from .forms import LoginForm, ProfileUpdateForm, SignUpForm, UserUpdateForm
from .models import User


class SignUpView(CreateView):
    form_class = SignUpForm
    template_name = "accounts/signup.html"
    success_url = reverse_lazy("accounts:profile_edit")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("accounts:profile")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object, backend="accounts.backends.UsernameOrEmailBackend")
        messages.success(self.request, f"أهلًا {self.object.first_name}! كمّل ملفك الشخصي عشان تبدأ.")
        return response


class KammelnaLoginView(LoginView):
    form_class = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, "تم تسجيل الدخول بنجاح.")
        return super().form_valid(form)


class KammelnaLogoutView(LogoutView):
    def post(self, request, *args, **kwargs):
        messages.info(request, "تم تسجيل الخروج. نشوفك في الملعب!")
        return super().post(request, *args, **kwargs)


@login_required
def my_profile(request):
    return render(request, "accounts/profile.html", {"person": request.user, "is_owner": True})


class PublicProfileView(DetailView):
    model = User
    slug_field = "username"
    slug_url_kwarg = "username"
    context_object_name = "person"
    template_name = "accounts/profile.html"

    def get_object(self, queryset=None):
        return get_object_or_404(User.objects.select_related("profile"), username=self.kwargs["username"], is_active=True)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_owner"] = self.request.user == self.object
        return context


@login_required
def profile_edit(request):
    profile = request.user.profile
    if request.method == "POST":
        user_form = UserUpdateForm(request.POST, instance=request.user)
        profile_form = ProfileUpdateForm(request.POST, request.FILES, instance=profile)
        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user_form.save()
                profile_form.save()
            messages.success(request, "تم حفظ التعديلات.")
            return redirect("accounts:profile")
    else:
        user_form = UserUpdateForm(instance=request.user)
        profile_form = ProfileUpdateForm(instance=profile)
    return render(request, "accounts/profile_edit.html", {"user_form": user_form, "profile_form": profile_form})
