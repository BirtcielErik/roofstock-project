from django.contrib import admin

from .models import Product, ProductVariant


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
