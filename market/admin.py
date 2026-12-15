from django.contrib import admin

from .models import Service, ServiceRequest


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("title", "provider", "category", "city", "price", "is_active")
    list_filter = ("category", "is_active")
    raw_id_fields = ("provider",)


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ("service", "requester", "needed_on", "status")
    list_filter = ("status",)
    raw_id_fields = ("service", "requester")
