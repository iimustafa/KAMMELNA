from django.apps import AppConfig


class ScoutingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "scouting"
    verbose_name = "الكشافين واكتشاف المواهب"

    def ready(self):
        from . import signals  # noqa: F401 — connects activity alerts to matches and bookings
