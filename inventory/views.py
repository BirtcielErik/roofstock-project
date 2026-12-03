from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, F, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from accounts.permissions import manager_required

from .forms import MAX_LINES, LineForm, LineFormSet, ReceiptForm
from .models import ProductVariant, SupplierReceipt
from .services import create_receipt, update_receipt

MONEY = DecimalField(max_digits=14, decimal_places=2)
RECEIPTS_PER_PAGE = 25
SEARCH_LIMIT = 10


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
    total = variants.aggregate(
        total=Coalesce(Sum(F("quantity") * F("product__price"), output_field=MONEY), Decimal(0))
    )["total"]
    return Decimal(total).quantize(Decimal("0.01"))


@require_GET
def variant_search(request):
    """Type-ahead partial: colors matching every word of ``q``, archived ones included.

    Open to every employee (material orders use it too); prices are sent only to managers.
    """
    words = request.GET.get("q", "").split()
    variants = ProductVariant.objects.none()
    if words:
        query = Q()
        for word in words:
            query &= Q(product__name__icontains=word) | Q(color__icontains=word)
        variants = (
            ProductVariant.objects.filter(query)
            .select_related("product")
            # Active colors first; archived ones stay findable for repairs and corrections.
            .order_by(
                F("is_active").desc(), F("product__is_active").desc(), "product__name", "color"
            )[:SEARCH_LIMIT]
        )
    return render(
        request, "inventory/_variant_options.html", {"variants": variants, "query": words}
    )


# ----- Supplier receipts (managers) -----


def receipts_with_totals():
    """Receipts with their line count and cost at the current product price."""
    return (
        SupplierReceipt.objects.select_related("received_by")
        .annotate(
            line_count=Count("lines"),
            total_cost=Coalesce(
                Sum(F("lines__quantity") * F("lines__variant__product__price"), output_field=MONEY),
                Decimal(0),
            ),
        )
        .order_by("-date", "-pk")
    )


@manager_required
@require_GET
def receipt_list(request):
    page = Paginator(receipts_with_totals(), RECEIPTS_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "inventory/receipt_list.html", {"page": page})


@manager_required
@require_GET  # Edits post to receipt_edit; receipts are never deleted.
def receipt_detail(request, pk):
    receipt = get_object_or_404(receipts_with_totals(), pk=pk)
    lines = receipt.lines.select_related("variant__product")
    # Before → after stock is shown once, right after the receipt is saved.
    changes = request.session.pop(confirmation_key(pk), None)
    rows = [
        {
            "line": line,
            "line_total": line.quantity * line.variant.product.price,
            "change": changes.get(str(line.variant_id)) if changes else None,
        }
        for line in lines
    ]
    return render(
        request,
        "inventory/receipt_detail.html",
        {
            "receipt": receipt,
            "rows": rows,
            "just_saved": changes is not None,
            "edits": receipt.edits.select_related("edited_by"),
        },
    )


@manager_required
def receipt_create(request):
    return receipt_form_page(request)


@manager_required
def receipt_edit(request, pk):
    return receipt_form_page(request, get_object_or_404(SupplierReceipt, pk=pk))


def receipt_form_page(request, receipt=None):
    """New receipt (``receipt`` None) or edit of a saved one; both save through the services."""
    form = ReceiptForm(request.POST or None, instance=receipt)
    if request.method == "POST":
        formset = LineFormSet(request.POST, prefix="lines")
    elif receipt:
        saved = receipt.lines.select_related("variant__product")
        formset = LineFormSet(
            prefix="lines",
            initial=[{"variant": ln.variant, "quantity": ln.quantity} for ln in saved],
        )
        formset.extra = 0
    else:
        formset = LineFormSet(prefix="lines")

    service_errors = []
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        try:
            if receipt:
                result = update_receipt(
                    receipt, edited_by=request.user, lines=formset.lines(), **form.cleaned_data
                )
            else:
                result = create_receipt(
                    received_by=request.user, lines=formset.lines(), **form.cleaned_data
                )
        except ValidationError as error:
            service_errors = error.messages
        else:
            return saved_redirect(request, result, edited=receipt is not None)

    if request.method == "POST":
        # Re-show only rows the user filled in: rows removed in the browser leave blank slots
        # in the numbering, and drawing those would bring them back. Keep one row to type in.
        lines = [line for line in formset if line.has_changed()] or formset.forms[:1]
    else:
        lines = formset.forms
    return render(
        request,
        "inventory/receipt_form.html",
        {
            "form": form,
            "formset": formset,
            "lines": lines,
            "receipt": receipt,
            "service_errors": service_errors,
        },
    )


def saved_redirect(request, result, *, edited):
    """Back to the detail page, with before → after stock shown once and any warnings."""
    receipt = result.receipt
    if edited and result.edit is None:
        messages.info(request, "Nothing changed, so nothing was saved.")
        return redirect("inventory:receipt_detail", pk=receipt.pk)
    if result.changes:
        request.session[confirmation_key(receipt.pk)] = {
            str(c.variant.pk): [c.before, c.after] for c in result.changes
        }
    if not edited:
        messages.success(request, f"Receipt #{receipt.pk} saved. Stock is updated.")
    elif result.changes:
        messages.success(request, f"Receipt #{receipt.pk} updated. Stock moved by the difference.")
    else:
        messages.success(request, f"Receipt #{receipt.pk} updated. Stock didn't change.")
    for warning in result.warnings:
        messages.warning(request, warning)
    return redirect("inventory:receipt_detail", pk=receipt.pk)


@manager_required
@require_GET
def receipt_line(request):
    """HTMX "Add line": one blank row, plus the formset's bumped TOTAL_FORMS (out of band)."""
    try:
        index = int(request.GET.get("lines-TOTAL_FORMS", ""))
    except ValueError:
        index = 0
    # Past MAX_LINES the formset rejects the submission with a clear error.
    index = max(0, min(index, MAX_LINES))
    line = LineForm(prefix=f"lines-{index}", empty_permitted=True, use_required_attribute=False)
    return render(
        request,
        "inventory/_receipt_line_added.html",
        {"line": line, "total_forms": index + 1},
    )


def confirmation_key(receipt_pk):
    return f"receipt-{receipt_pk}-changes"
