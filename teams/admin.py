from django.contrib import admin

from .models import Invite, Membership, Team


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    fields = ("player", "role", "joined_at")
    readonly_fields = ("joined_at",)
    raw_id_fields = ("player",)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "sport", "captain", "is_open", "is_public", "is_active")
    list_filter = ("sport", "is_active", "is_public", "city")
    search_fields = ("name",)
    raw_id_fields = ("captain", "created_by")
    inlines = [MembershipInline]


@admin.register(Invite)
class InviteAdmin(admin.ModelAdmin):
    search_fields = ("team__name", "invited__username", "invited_by__username")
    list_display = ("team", "invited", "invited_by", "status", "created_at")
    list_filter = ("status",)
    raw_id_fields = ("team", "invited", "invited_by")
