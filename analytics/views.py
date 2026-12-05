from django.shortcuts import render
from django.views.decorators.http import require_GET

from accounts.permissions import manager_required
from inventory.models import Product

from . import queries

TOP_N = 10  # bars charted in the usage and job panels; the tables list everything


@manager_required
@require_GET
def dashboard(request):
    """Manager-only Analytics: one filter row, summary tiles, and four panels.

    URL params: ``range`` (a key of ``queries.RANGES``) and ``product`` (a product pk).
    Unknown values fall back to the defaults: last 90 days, all products.
    """
    range_key = request.GET.get("range", "")
    if range_key not in queries.RANGES:
        range_key = queries.DEFAULT_RANGE
    products = Product.objects.order_by("name")
    product_id = request.GET.get("product", "")
    product = products.filter(pk=product_id).first() if product_id.isdigit() else None

    s = queries.slice_for(range_key, product)
    totals = queries.summary(s)
    usage_rows = queries.usage(s)
    weeks = queries.weekly(s)
    jobs = queries.job_costs(s)
    reorder = queries.reorder_list(product=product)

    # Dollars by default (units can't be summed across products); units for one product.
    in_units = product is not None
    unit_label = f"{product.unit}s" if in_units else ""
    charts = {
        "usage": {
            "type": "bar",
            "format": "units" if in_units else "usd",
            "unit": unit_label,
            "labels": [r.label for r in usage_rows[:TOP_N]],
            "values": [r.net if in_units else float(r.cost) for r in usage_rows[:TOP_N]],
        },
        "trend": {
            "type": "line",
            "format": "units" if in_units else "usd",
            "unit": unit_label,
            "labels": [f"{w.start:%b} {w.start.day}" for w in weeks],  # "Mar 8"
            "values": [w.units if in_units else float(w.cost) for w in weeks],
        },
        "jobs": {
            "type": "bar",
            "format": "units" if in_units else "usd",
            "unit": unit_label,
            "labels": [j.name for j in jobs[:TOP_N]],
            "values": [j.net if in_units else float(j.cost) for j in jobs[:TOP_N]],
        },
    }

    return render(
        request,
        "analytics/dashboard.html",
        {
            "ranges": queries.RANGES,
            "range_key": range_key,
            "range_label": queries.RANGES[range_key],
            "products": products,
            "product": product,
            "slice": s,
            "totals": totals,
            "return_rate": (
                "—" if totals.return_rate is None else f"{totals.return_rate * 100:.1f}%"
            ),
            "usage_rows": usage_rows,
            "weeks": weeks,
            "jobs": jobs,
            "reorder": reorder,
            "reorder_negative": sum(r.status == "negative" for r in reorder),
            "reorder_low": sum(r.status == "low" for r in reorder),
            "in_units": in_units,
            "unit_label": unit_label,
            "charts": charts,
            "top_n": TOP_N,
        },
    )
