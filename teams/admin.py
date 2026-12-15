from django.contrib import admin

from .models import Invite, Membership, Team


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    raw_id_fields = ("player",)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "captain", "is_open")
    search_fields = ("name",)
    raw_id_fields = ("captain",)
    inlines = [MembershipInline]


admin.site.register(Invite)
