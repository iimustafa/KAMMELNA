from .models import Profile

THEMES = [value for value, _ in Profile.Theme.choices]


def appearance(request):
    """The saved site theme. Signed-in users carry it across devices; visitors keep theirs in the browser."""
    pref = Profile.Theme.DARK
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        profile = getattr(user, "profile", None)
        if profile is not None and profile.theme in THEMES:
            pref = profile.theme
    return {
        "theme_pref": pref,
        # Rendered on <html> so the page paints in the right colours before any script runs.
        "theme_initial": Profile.Theme.DARK if pref == Profile.Theme.SYSTEM else pref,
        "theme_choices": Profile.Theme.choices,
    }
