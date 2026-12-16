def provider(request):
    """Whether to show «خدماتي» in the side navigation: providers, and crew members with a published profile."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    from .services import can_provide

    return {"can_provide_services": can_provide(user)}
