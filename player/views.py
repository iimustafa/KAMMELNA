from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import User
from notifications.services import mark_read
from teams.models import Invite
from wallet.services import panel as wallet_panel

from . import stats
from .forms import NotificationPrefsForm


def _not_owner(view, scouts=False):
    """The player area is for every account except stadium owners and scouts, who have their own dashboards.
    ``scouts=True`` opens a page to scouts too (notifications and account settings are shared)."""
    def wrapper(request, *args, **kwargs):
        if request.user.is_stadium_owner:
            return redirect("owner:overview")
        if request.user.is_scout and not scouts:
            return redirect("scouting:dashboard")
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    wrapper.__doc__ = view.__doc__
    return login_required(wrapper)


def _shared(view):
    return _not_owner(view, scouts=True)


@_not_owner
def home(request):
    user = request.user
    numbers = stats.summary(user)
    coming = stats.upcoming(user, limit=6)
    next_up = next((row for row in coming if row["kind"] == "booking" or row["entry"].is_joined), None)
    return render(request, "player/home.html", {
        "section": "home",
        "stats": numbers,
        "next_up": next_up,
        "coming": [row for row in coming if row is not next_up],
        "invites": Invite.objects.filter(invited=user, status=Invite.Status.PENDING).select_related("team", "invited_by"),
        "suggested": stats.suggested_matches(user),
    })


@_shared
def notifications(request):
    items = request.user.notifications.all()
    page = Paginator(items, 20).get_page(request.GET.get("page"))
    unread_ids = {n.pk for n in page.object_list if not n.is_read}
    response = render(request, "player/notifications.html", {"section": "notifications", "page": page, "unread_ids": unread_ids})
    mark_read(request.user)  # seen now; this page still shows which ones were new
    return response


@login_required
@require_POST
def notification_open(request, pk):
    note = get_object_or_404(request.user.notifications, pk=pk)
    mark_read(request.user, pk)
    return redirect(note.url or "player:notifications")


@_shared
def settings_view(request):
    profile = request.user.profile
    prefs = NotificationPrefsForm(instance=profile)
    password = PasswordChangeForm(request.user)
    if request.method == "POST":
        if "save_prefs" in request.POST:
            prefs = NotificationPrefsForm(request.POST, instance=profile)
            if prefs.is_valid():
                prefs.save()
                messages.success(request, "تمام، انحفظت إعدادات الإشعارات.")
                return redirect("player:settings")
        elif "change_password" in request.POST:
            password = PasswordChangeForm(request.user, request.POST)
            if password.is_valid():
                password.save()
                update_session_auth_hash(request, password.user)
                messages.success(request, "تغيّرت كلمة السر.")
                return redirect("player:settings")
    for name, label in (("old_password", "كلمة السر الحالية"), ("new_password1", "كلمة السر الجديدة"), ("new_password2", "أكّد كلمة السر الجديدة")):
        password.fields[name].label = label
        password.fields[name].help_text = ""
    password.error_messages["password_incorrect"] = "كلمة السر الحالية غلط."
    password.error_messages["password_mismatch"] = "كلمتين السر الجديدة مو نفس بعض."
    return render(request, "player/settings.html", {
        "section": "settings", "prefs": prefs, "password": password,
        "outside_channels": settings.NOTIFY_BY_EMAIL or settings.NOTIFY_BY_SMS,
    })


@_not_owner
def my_passport(request):
    return redirect("passport", username=request.user.username)


def passport(request, username):
    person = get_object_or_404(User.objects.select_related("profile"), username=username, is_active=True)
    if person.is_scout:
        raise Http404("الكشافين ما عندهم جواز لاعب.")
    if person.is_stadium_owner:
        return redirect("accounts:public_profile", username=username)
    numbers = stats.summary(person)
    return render(request, "player/passport.html", {
        "section": "passport" if request.user == person else "",
        "person": person,
        "stats": numbers,
        "badges": stats.badges(numbers),
        "history": stats.history(person),
        "mvp_matches": stats.mvp_awards(person)[:5],
        "teams": person.team_memberships.select_related("team"),
        "is_me": request.user == person,
        "share_url": request.build_absolute_uri(),
        "wallet": wallet_panel(person) if request.user == person else None,
    })
