from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DetailView

from .forms import LoginForm, ProfileUpdateForm, SignUpForm, UserUpdateForm
from .models import User


class SignUpView(CreateView):
    form_class = SignUpForm
    template_name = "accounts/signup.html"
    success_url = reverse_lazy("accounts:profile_edit")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(request.user.home_url)
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        if self.object.is_scout:
            return reverse("scouting:profile")
        return self.object.home_url if self.object.is_stadium_owner else str(self.success_url)

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object, backend="accounts.backends.PhoneOrEmailBackend")
        if self.object.is_scout:
            from scouting.services import activate

            activate(self.object)
            messages.success(self.request, f"هلا {self.object.first_name}! كمّل ملفك ككشّاف واطلب التوثيق عشان يلقونك اللاعبين.")
        elif self.object.is_stadium_owner:
            messages.success(self.request, f"هلا {self.object.first_name}! أضف ملعبك الأول وخل اللاعبين يحجزون.")
        else:
            messages.success(self.request, f"هلا {self.object.first_name}! كمّل ملفك عشان تبدأ.")
        return response


class KammelnaLoginView(LoginView):
    form_class = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        # A ?next= link still wins; without one, each role goes to its own home.
        return self.request.user.home_url

    def form_valid(self, form):
        messages.success(self.request, "هلا والله، دخلت.")
        return super().form_valid(form)


class KammelnaLogoutView(LogoutView):
    def post(self, request, *args, **kwargs):
        messages.info(request, "طلعت من حسابك. نشوفك بالملعب!")
        return super().post(request, *args, **kwargs)


def profile_context(person):
    if person.is_stadium_owner:
        return {"owner_stadiums": person.stadiums.public().order_by("name")}
    if person.is_organizer:
        from tournaments.models import Tournament

        from django.db.models import Count, Q

        organized = list(Tournament.objects.filter(organizer=person).exclude(status=Tournament.Status.DRAFT)
                         .annotate(teams=Count("entries", filter=Q(entries__status="approved")))
                         .select_related("champion__team").order_by("-starts_on"))
        finished = [t for t in organized if t.status == Tournament.Status.FINISHED]
        return {"organized": organized, "organized_stats": {
            "total": len(organized), "finished": len(finished),
            "live": sum(1 for t in organized if t.status not in (Tournament.Status.FINISHED, Tournament.Status.CANCELLED)),
            "teams": sum(t.teams for t in organized if t.status != Tournament.Status.CANCELLED),
        }}
    if person.is_provider:
        from market import services as market_services
        from market.models import Service, ServiceReview

        avg, count = market_services.rating_for(provider=person)
        return {
            "listings": Service.objects.active().filter(provider=person).order_by("category", "-created_at"),
            "provider_stats": {"rating": avg, "reviews": count, "done": market_services.completed_count(person),
                               "listings": Service.objects.active().filter(provider=person).count()},
            "reviews": ServiceReview.objects.filter(provider=person, is_hidden=False).select_related("reviewer", "service")[:6],
            "crew": [p for p in person.pro_profiles.all() if p.is_published],
        }
    from matches.models import PlayerRating
    from player.stats import summary

    return {
        "stats": summary(person),
        "teams": person.team_memberships.select_related("team", "team__captain"),
        "ratings": PlayerRating.objects.filter(rated=person).exclude(comment="").select_related("rater", "match")[:6],
    }


def profile_template(person):
    if person.is_stadium_owner:
        return "accounts/profile.html"
    if person.is_provider:
        return "provider/profile.html"
    return "organizer/profile.html" if person.is_organizer else "player/profile.html"


@login_required
def my_profile(request):
    if request.user.is_scout:
        return redirect("scouting:profile")
    return render(request, profile_template(request.user), {
        "person": request.user, "is_owner": True, "section": "profile", **profile_context(request.user),
    })


class PublicProfileView(DetailView):
    model = User
    slug_field = "username"
    slug_url_kwarg = "username"
    context_object_name = "person"
    def get_template_names(self):
        return [profile_template(self.object)]

    def get_object(self, queryset=None):
        person = get_object_or_404(User.objects.select_related("profile"), username=self.kwargs["username"], is_active=True)
        if person.is_scout and person != self.request.user:
            raise Http404("صفحة الكشّاف مو عامة.")  # scouts reach players through requests, not public pages
        return person

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        person = self.object
        if request.user != person and not (person.is_stadium_owner or person.is_scout or person.has_own_desk):
            # A player's public page is the passport, which applies the player's privacy settings.
            return redirect("passport", username=person.username)
        return self.render_to_response(self.get_context_data(object=person))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_owner"] = self.request.user == self.object
        context["section"] = "profile" if context["is_owner"] else ""
        context.update(profile_context(self.object))
        return context


@login_required
def profile_edit(request):
    if request.user.is_stadium_owner:
        return redirect("owner:settings")  # owners edit their details with the rest of their settings
    profile = request.user.profile
    player = not request.user.is_scout and not request.user.has_own_desk  # no position, foot or level for these accounts
    if request.method == "POST":
        user_form = UserUpdateForm(request.POST, instance=request.user)
        profile_form = ProfileUpdateForm(request.POST, request.FILES, instance=profile, player=player, role=request.user.role)
        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user_form.save()
                profile_form.save()
            messages.success(request, "تمام، انحفظت تعديلاتك.")
            return redirect("scouting:profile" if request.user.is_scout else "accounts:profile")
    else:
        user_form = UserUpdateForm(instance=request.user)
        profile_form = ProfileUpdateForm(instance=profile, player=player, role=request.user.role)
    return render(request, "accounts/profile_edit.html", {"user_form": user_form, "profile_form": profile_form, "player": player, "section": "profile"})
