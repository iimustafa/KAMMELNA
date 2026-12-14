from django.contrib import admin, messages

from .models import Closure, Stadium, StadiumPhoto, WorkingHours


class WorkingHoursInline(admin.TabularInline):
    model = WorkingHours
    extra = 0
    max_num = 7


class ClosureInline(admin.TabularInline):
    model = Closure
    extra = 0


class PhotoInline(admin.TabularInline):
    model = StadiumPhoto
    extra = 0


@admin.register(Stadium)
class StadiumAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "city", "size", "price_per_hour", "status", "is_active", "created_at")
    list_filter = ("status", "is_active", "requires_approval", "size", "city", "surface")
    search_fields = ("name", "district", "owner__phone", "owner__email", "owner__first_name")
    list_select_related = ("owner",)
    autocomplete_fields = ("owner",)
    inlines = [WorkingHoursInline, ClosureInline, PhotoInline]
    actions = ["approve", "reject"]

    @admin.action(description="اعتماد الملاعب المحددة")
    def approve(self, request, queryset):
        count = queryset.update(status=Stadium.Status.APPROVED, review_note="")
        self.message_user(request, f"اعتمدنا {count} ملعب.", messages.SUCCESS)

    @admin.action(description="رفض الملاعب المحددة")
    def reject(self, request, queryset):
        count = queryset.update(status=Stadium.Status.REJECTED)
        self.message_user(request, f"رفضنا {count} ملعب. اكتب سبب الرفض في ملاحظة المراجعة.", messages.WARNING)
