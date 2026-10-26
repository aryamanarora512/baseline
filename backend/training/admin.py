from django.contrib import admin

from .models import Activity, ImportedFile, StrengthSet


class StrengthSetInline(admin.TabularInline):
    model = StrengthSet
    extra = 0


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    inlines = [StrengthSetInline]
    list_display = ["name", "owner", "sport", "started_at", "source"]
    list_filter = ["sport", "source"]
    search_fields = ["owner__email", "name"]


@admin.register(ImportedFile)
class ImportedFileAdmin(admin.ModelAdmin):
    list_display = ["file_name", "owner", "device", "imported_at"]
    search_fields = ["owner__email", "file_name"]
