from functools import wraps

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(LoginRequiredMixin):
    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.has_role(*self.allowed_roles):
            raise PermissionDenied("ليس لديك صلاحية لهذه الصفحة.")
        return super().dispatch(request, *args, **kwargs)


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not request.user.has_role(*roles):
                raise PermissionDenied("ليس لديك صلاحية لهذه الصفحة.")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def not_for_scouts(view_func):
    """Matches and tournaments are for playing: a scout's account goes back to its own dashboard."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_scout:
            from django.contrib import messages
            from django.shortcuts import redirect

            messages.info(request, "حساب الكشّاف لاكتشاف المواهب، والمباريات والبطولات للاعبين.")
            return redirect("scouting:dashboard")
        return view_func(request, *args, **kwargs)

    return wrapper


DESK_NOTES = {
    "organizer": "هالصفحة للاعبين. حساب المنظم يدير البطولات وطاقمها من لوحته.",
    "provider": "هالصفحة للاعبين. حساب مقدم الخدمة يدير خدماته وطلباته من لوحته.",
}


def desk_note(user):
    """Why a player-only page is closed to this account, or "" when it isn't."""
    return DESK_NOTES.get(user.role, "") if user.is_authenticated and user.has_own_desk else ""


def not_for_organizers(view_func):
    """Pages that only make sense for a player (passport, my teams, scouts and privacy): organizers and service providers
    go back to their own dashboard."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        note = desk_note(request.user)
        if note:
            from django.contrib import messages
            from django.shortcuts import redirect

            messages.info(request, note)
            return redirect("player:home")
        return view_func(request, *args, **kwargs)

    return wrapper


player_only = not_for_organizers


def close_to_organizers(urlpatterns):
    for pattern in urlpatterns:
        pattern.callback = not_for_organizers(pattern.callback)
    return urlpatterns


def close_to_scouts(urlpatterns):
    for pattern in urlpatterns:
        pattern.callback = not_for_scouts(pattern.callback)
    return urlpatterns


def not_for_owners_or_scouts(view_func):
    """Playing actions (founding or joining a team): a stadium owner or a scout goes back to their own dashboard.
    The services check the same rule, so a direct POST is refused too."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if user.is_authenticated and (user.is_stadium_owner or user.is_scout):
            from django.contrib import messages
            from django.shortcuts import redirect

            messages.info(request, "الفرق للاعبين. حسابك له لوحته الخاصة." if user.is_stadium_owner
                          else "حساب الكشّاف لاكتشاف المواهب، ما ينضم للفرق.")
            return redirect(user.home_url)
        return view_func(request, *args, **kwargs)

    return wrapper
