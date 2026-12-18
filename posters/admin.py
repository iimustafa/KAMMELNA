from django.contrib import admin

from .models import GeneratedPoster


@admin.register(GeneratedPoster)
class GeneratedPosterAdmin(admin.ModelAdmin):
    search_fields = ("created_by__username", "tournament__name")
    list_display = ("__str__", "created_by", "layout", "size", "background", "created_at")
    list_filter = ("kind", "layout", "size", "background")
    raw_id_fields = ("created_by", "match", "tournament")
