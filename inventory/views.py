from decimal import Decimal

from django.db.models import DecimalField, F, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import render

from .models import ProductVariant


def inventory_list(request):
    """One row per active color of an active product, grouped by product then color."""
    variants = (
        ProductVariant.objects.filter(is_active=True, product__is_active=True)
        .select_related("product")
        .order_by("product__name", "color")
    )
    context = {"variants": variants}
    # Cost figures reveal the supplier price, so only managers get them.
    if request.user.is_manager:
        context["total_value"] = total_value(variants)
    return render(request, "inventory/list.html", context)


def total_value(variants):
    """Supplier cost of all stock on hand across the given variants, summed in the database."""
    money = DecimalField(max_digits=14, decimal_places=2)
    total = variants.aggregate(
        total=Coalesce(Sum(F("quantity") * F("product__price"), output_field=money), Decimal(0))
    )["total"]
    return Decimal(total).quantize(Decimal("0.01"))
