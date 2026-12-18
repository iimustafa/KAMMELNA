from django.contrib import admin

from .models import BlockedDay, RequestEvent, Service, ServiceImage, ServiceOption, ServiceQuote, ServiceRequest, ServiceReview


class ImageInline(admin.TabularInline):
    model = ServiceImage
    extra = 0


class OptionInline(admin.TabularInline):
    model = ServiceOption
    extra = 0


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("title", "provider", "category", "city", "pricing", "price", "status")
    list_filter = ("category", "status", "pricing")
    search_fields = ("title", "provider__username")
    raw_id_fields = ("provider", "pro_profile")
    inlines = [ImageInline, OptionInline]


class QuoteInline(admin.TabularInline):
    model = ServiceQuote
    extra = 0
    readonly_fields = ("price", "proposed_day", "proposed_time", "note", "status", "created_at", "answered_at")


class EventInline(admin.TabularInline):
    model = RequestEvent
    extra = 0
    readonly_fields = ("by", "action", "from_status", "to_status", "note", "at")
    can_delete = False


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    search_fields = ("service__title", "requester__username", "details")
    list_display = ("service", "requester", "needed_on", "status", "agreed_price")
    list_filter = ("status",)
    raw_id_fields = ("service", "requester", "match", "tournament", "design", "cancelled_by")
    readonly_fields = ("estimated_price", "agreed_price", "design_snapshot")
    inlines = [QuoteInline, EventInline]


@admin.register(ServiceReview)
class ServiceReviewAdmin(admin.ModelAdmin):
    search_fields = ("service__title", "reviewer__username", "comment")
    list_display = ("service", "reviewer", "rating", "is_hidden", "reported_at")
    list_filter = ("is_hidden", "rating")
    raw_id_fields = ("request", "service", "provider", "reviewer")


@admin.register(BlockedDay)
class BlockedDayAdmin(admin.ModelAdmin):
    list_display = ("provider", "day", "note")
    raw_id_fields = ("provider",)
