from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, F, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_GET

from accounts.permissions import manager_required

from .forms import (
    MAX_COLORS,
    MAX_LINES,
    LineForm,
    LineFormSet,
    ProductForm,
    ReceiptForm,
    VariantFormSet,
)
from .models import Product, ProductVariant, SupplierReceipt
from .services import NewColor, add_colors, create_receipt, update_receipt

MONEY = DecimalField(max_digits=14, decimal_places=2)
RECEIPTS_PER_PAGE = 25
INVENTORY_PER_PAGE = 25
SEARCH_LIMIT = 10

# Inventory list sorts: URL value -> (label, ordering). The default keeps the grouped layout.
DEFAULT_SORT = "product"
SORTS = {
    "product": ("Product / color", ("product__name", "color")),
    "on_hand": ("On hand, low → high", ("quantity", "product__name", "color")),
    "-on_hand": ("On hand, high → low", ("-quantity", "product__name", "color")),
    "color": ("Color name", ("color", "product__name")),
}


def search_query(text):
    """Every word must appear in the product name or the color."""
    query = Q()
    for word in text.split():
        query &= Q(product__name__icontains=word) | Q(color__icontains=word)
    return query


@require_GET
def inventory_list(request):
    """One row per active color of an active product, grouped by product then color.

    All state lives in the query string so views can be bookmarked and shared: ``q`` (search),
    ``sort``, ``low=1`` (low stock only) and ``page``. Managers can add ``archived=1`` to include
    archived products and colors; for everyone else the parameter is ignored. HTMX requests get
    just the results partial; a full load of the same URL renders the same results.
    """
    params = request.GET
    active = ProductVariant.objects.filter(is_active=True, product__is_active=True)
    show_archived = request.user.is_manager and params.get("archived") == "1"
    sort = params.get("sort") if params.get("sort") in SORTS else DEFAULT_SORT
    query = params.get("q", "").strip()
    low_only = params.get("low") == "1"

    visible = ProductVariant.objects.all() if show_archived else active
    variants = visible.filter(search_query(query))
    if low_only:
        # At or below threshold; negative stock is always below it.
        variants = variants.filter(quantity__lte=F("product__low_stock_threshold"))
    variants = variants.select_related("product").order_by(*SORTS[sort][1], "pk")
    page = Paginator(variants, INVENTORY_PER_PAGE).get_page(params.get("page"))
    grouped = sort == DEFAULT_SORT
    if not grouped:
        add_colors_hint(page.object_list, matching=variants, visible=visible)

    context = {
        "page": page,
        "variants": page.object_list,
        "grouped": grouped,
        "show_archived": show_archived,
        "query": query,
        "sort": sort,
        "sorts": {value: label for value, (label, _) in SORTS.items()},
        "low_only": low_only,
        "filtered": bool(query) or low_only,
    }
    # Cost figures reveal the supplier price, so only managers get them. The total always
    # covers active items only, whatever the filters.
    if request.user.is_manager:
        context["total_value"] = total_value(active)
    # A history restore (back button with an empty cache) needs the whole page.
    partial = request.headers.get("HX-Request") and not request.headers.get(
        "HX-History-Restore-Request"
    )
    template = "inventory/_inventory_results.html" if partial else "inventory/list.html"
    response = render(request, template, context)
    # The same URL serves the partial and the full page, so caches must keep them apart.
    patch_vary_headers(response, ["HX-Request"])
    return response


def add_colors_hint(rows, *, matching, visible):
    """Set ``colors_matching`` / ``colors_total`` on each row for the "N of M colors" hint.

    N counts the product's colors in the whole filtered result (every page); M counts all of
    its colors the user can see. Two grouped queries, limited to the products on ``rows``.
    """
    rows = list(rows)
    product_ids = {v.product_id for v in rows}

    def per_product(queryset):
        counts = (
            queryset.filter(product_id__in=product_ids)
            .order_by()
            .values("product_id")
            .annotate(n=Count("pk"))
        )
        return {c["product_id"]: c["n"] for c in counts}

    matching_counts, total_counts = per_product(matching), per_product(visible)
    for v in rows:
        v.colors_matching = matching_counts[v.product_id]
        v.colors_total = total_counts[v.product_id]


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
        variants = (
            ProductVariant.objects.filter(search_query(request.GET.get("q", "")))
            .select_related("product")
            # Active colors first; archived ones stay findable for repairs and corrections.
            .order_by(
                F("is_active").desc(), F("product__is_active").desc(), "product__name", "color"
            )[:SEARCH_LIMIT]
        )
    return render(
        request, "inventory/_variant_options.html", {"variants": variants, "query": words}
    )


# ----- Products (managers) -----


@manager_required
def product_create(request):
    return product_form_page(request)


@manager_required
def product_edit(request, pk):
    return product_form_page(request, get_object_or_404(Product, pk=pk))


def product_form_page(request, product=None):
    """New product (``product`` None) or edit of one, with its colors in one inline table.

    Existing colors can be renamed, recolored, archived and restored, but their stock is never
    touched here. New colors may carry a starting quantity, recorded by ``add_colors`` as an
    "Opening balance" receipt.
    """
    editing = product is not None
    product = product or Product()
    form = ProductForm(request.POST or None, instance=product)
    formset = VariantFormSet(
        request.POST or None,
        instance=product,
        prefix="variants",
        queryset=ProductVariant.objects.order_by("color"),
    )
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        result, archived = save_product(request.user, form, formset)
        return product_saved_redirect(request, form.instance, result, archived, editing)

    if request.method == "POST":
        # As on receipts: re-show saved colors and the new rows the user filled in, skipping
        # blank rows and gaps left by rows removed in the browser. Keep one new row to type in.
        new_rows = [f for f in formset.extra_forms if f.has_changed()] or formset.extra_forms[:1]
        rows = formset.initial_forms + new_rows
    else:
        rows = formset.forms
    return render(
        request,
        "inventory/product_form.html",
        {"form": form, "formset": formset, "rows": rows, "product": product if editing else None},
    )


@transaction.atomic
def save_product(user, form, formset):
    """Save the product, its edited colors and its new ones. Returns the opening-balance
    ``ReceiptResult`` (or None) and the archived items that still hold stock."""
    product = form.save()
    archived_with_stock = []
    if "is_active" in form.changed_data and not product.is_active:
        on_hand = sum(v.quantity for v in product.variants.all())
        if on_hand:
            archived_with_stock.append((product.name, on_hand))

    for variant_form in formset.initial_forms:
        if not variant_form.has_changed():
            continue
        variant = variant_form.save(commit=False)
        # Only the edited fields: writing the whole row would put back a stale stock count.
        variant.save(update_fields=["color", "swatch", "is_active"])
        if "is_active" in variant_form.changed_data and not variant.is_active and variant.quantity:
            archived_with_stock.append((str(variant), variant.quantity))

    new_colors = [
        NewColor(f.cleaned_data["color"], f.cleaned_data["swatch"], f.cleaned_data["quantity"] or 0)
        for f in formset.extra_forms
        if f.has_changed()
    ]
    if not new_colors and not product.variants.exists():
        new_colors = [NewColor()]  # nothing entered: a single-color product
    result = add_colors(product, colors=new_colors, added_by=user)
    return result, archived_with_stock


def product_saved_redirect(request, product, result, archived_with_stock, editing):
    verb = "updated" if editing else "created"
    messages.success(request, f"{product.name} {verb}.")
    if result:
        messages.info(
            request,
            f"Starting stock was recorded on Opening balance receipt #{result.receipt.pk}.",
        )
    for name, on_hand in archived_with_stock:
        messages.warning(
            request,
            f"{name} was archived with {on_hand} still on hand. It stays in stock counts and can "
            "still be used on receipts and orders.",
        )
    return redirect("inventory:product_edit", pk=product.pk)


@manager_required
@require_GET
def product_color_row(request):
    """HTMX "Add color": one blank new-color row, plus the bumped TOTAL_FORMS (out of band)."""
    try:
        index = int(request.GET.get("variants-TOTAL_FORMS", ""))
    except ValueError:
        index = 0
    index = max(0, min(index, MAX_COLORS))
    row = VariantFormSet(instance=Product(), prefix="variants").empty_form
    row.prefix = f"variants-{index}"
    row.use_required_attribute = False
    return render(
        request,
        "inventory/_product_color_added.html",
        {"row": row, "total_forms": index + 1},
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
