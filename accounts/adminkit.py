from django.contrib import admin


class ViewOnlyAdmin(admin.ModelAdmin):
    """For records that are a user's own decision (consent, votes, ratings, blocks) or a system trail.
    Staff can look and, where allowed, remove abuse, but never write them: that would bypass the rules that made them."""
    can_delete = False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return self.can_delete and super().has_delete_permission(request, obj)


class PrivateFileWidget(admin.widgets.AdminFileWidget):
    """Upload field for files kept on private storage: shows the stored name, never a public link (there is none)."""
    def is_initial(self, value):
        return False

    def render(self, name, value, attrs=None, renderer=None):
        from django.utils.html import format_html

        html = super().render(name, value, attrs, renderer)
        if value and getattr(value, "name", ""):
            return format_html('<p class="help">الملف الحالي: <code>{}</code> (ملف خاص، يُفتح من داخل المنصة بعد التحقق من الصلاحية)</p>{}', value.name, html)
        return html


class PrivateFilesAdmin(admin.ModelAdmin):
    """Use for models with files on private storage, so their admin pages never try to build a public URL."""
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        from django.db.models import FileField

        if isinstance(db_field, FileField) and type(db_field.storage).__name__ == "PrivateStorage":
            kwargs["widget"] = PrivateFileWidget
        return super().formfield_for_dbfield(db_field, request, **kwargs)
