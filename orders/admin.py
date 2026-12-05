from django.contrib import admin

from .models import Job, MaterialOrder, MaterialOrderEdit, MaterialOrderLine


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("name", "customer", "status", "created_at", "created_by")
    list_filter = ("status",)
    search_fields = ("name", "customer")
    readonly_fields = ("created_at", "created_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


class MaterialOrderLineInline(admin.TabularInline):
    model = MaterialOrderLine
    extra = 0
    fields = ("variant", "quantity", "unit_price")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class MaterialOrderEditInline(admin.TabularInline):
    model = MaterialOrderEdit
    extra = 0
    fields = ("edited_at", "edited_by", "changes")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(MaterialOrder)
class MaterialOrderAdmin(admin.ModelAdmin):
    """Read-only: orders are created and edited in the app, through the order services, so
    stock and the edit history stay in step.

    Superusers may delete one as a development escape hatch. Deleting does NOT reverse the
    stock change.
    """

    list_display = ("pk", "date", "job", "created_by", "created_at")
    list_filter = ("job__status",)
    search_fields = ("job__name", "job__customer")
    date_hierarchy = "date"
    fields = ("job", "date", "created_by", "created_at")
    readonly_fields = fields
    inlines = [MaterialOrderLineInline, MaterialOrderEditInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
