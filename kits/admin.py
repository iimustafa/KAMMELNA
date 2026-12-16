from django.contrib import admin

from .models import JerseyDesign


@admin.register(JerseyDesign)
class JerseyDesignAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "team", "kit_type", "template", "visibility", "updated_at")
    list_filter = ("kit_type", "template", "visibility")
    search_fields = ("name", "owner__username", "team__name")
    raw_id_fields = ("owner", "team")
    readonly_fields = ("config", "created_at", "updated_at")
