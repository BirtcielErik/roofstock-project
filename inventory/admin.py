from django.contrib import admin

from .models import (
    Product,
    ProductVariant,
    SupplierReceipt,
    SupplierReceiptEdit,
    SupplierReceiptLine,
)


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0
    fields = ("color", "swatch", "quantity", "is_active")
    # Stock changes only through receipts and orders.
    readonly_fields = ("quantity",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "unit", "price", "low_stock_threshold", "is_active")
    list_filter = ("unit", "is_active")
    search_fields = ("name",)
    inlines = [ProductVariantInline]


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ("product", "color", "quantity", "is_active")
    list_filter = ("is_active", "product__unit")
    search_fields = ("product__name", "color")
    readonly_fields = ("quantity",)


class SupplierReceiptLineInline(admin.TabularInline):
    model = SupplierReceiptLine
    extra = 0
    fields = ("variant", "quantity")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class SupplierReceiptEditInline(admin.TabularInline):
    model = SupplierReceiptEdit
    extra = 0
    fields = ("edited_at", "edited_by", "changes")
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SupplierReceipt)
class SupplierReceiptAdmin(admin.ModelAdmin):
    """Read-only: receipts are created and edited in the app, through the receipt services,
    so stock and the edit history stay in step.

    Superusers may delete one as a development escape hatch. Deleting does NOT reverse the
    stock change.
    """

    list_display = ("pk", "date", "type", "supplier", "reference", "received_by")
    list_filter = ("type",)
    search_fields = ("supplier", "reference", "notes")
    date_hierarchy = "date"
    fields = ("date", "type", "supplier", "reference", "notes", "received_by", "created_at")
    readonly_fields = fields
    inlines = [SupplierReceiptLineInline, SupplierReceiptEditInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
