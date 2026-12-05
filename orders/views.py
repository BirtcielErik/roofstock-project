from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, DecimalField, F, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import manager_required
from inventory.forms import MAX_LINES, LineForm, LineFormSet

from .forms import JobForm, OrderForm
from .models import Job, MaterialOrder
from .services import create_order, update_order

MONEY = DecimalField(max_digits=14, decimal_places=2)
ORDERS_PER_PAGE = 25
JOBS_PER_PAGE = 25
SEARCH_LIMIT = 10
STATUS_FILTERS = {"": "All", Job.Status.ACTIVE: "Active", Job.Status.CLOSED: "Closed"}

# Job list sorts: URL value -> (label, ordering). "active" < "closed", so status sorts active first.
DEFAULT_JOB_SORT = "status"
JOB_SORTS = {
    "status": ("Active first, then name", ("status", "name")),
    "name": ("Name", ("name",)),
    "-created": ("Newest first", ("-created_at",)),
    "created": ("Oldest first", ("created_at",)),
}


def job_search_query(text):
    """Every word must appear in the job name or the customer."""
    query = Q()
    for word in text.split():
        query &= Q(name__icontains=word) | Q(customer__icontains=word)
    return query


@require_GET
def job_list(request):
    """All jobs, working like the inventory list: state lives in the query string.

    ``q`` (search name/customer), ``status``, ``sort`` and ``page``. HTMX requests get just the
    results partial; a full load of the same URL renders the same results.
    """
    params = request.GET
    query = params.get("q", "").strip()
    status = params.get("status") if params.get("status") in STATUS_FILTERS else ""
    sort = params.get("sort") if params.get("sort") in JOB_SORTS else DEFAULT_JOB_SORT

    jobs = Job.objects.filter(job_search_query(query)).select_related("created_by")
    if status:
        jobs = jobs.filter(status=status)
    jobs = jobs.order_by(*JOB_SORTS[sort][1], "pk")
    page = Paginator(jobs, JOBS_PER_PAGE).get_page(params.get("page"))

    context = {
        "page": page,
        "query": query,
        "status": status,
        "status_filters": STATUS_FILTERS,
        "sort": sort,
        "sorts": {value: label for value, (label, _) in JOB_SORTS.items()},
        "filtered": bool(query or status),
    }
    # A history restore (back button with an empty cache) needs the whole page.
    partial = request.headers.get("HX-Request") and not request.headers.get(
        "HX-History-Restore-Request"
    )
    template = "orders/_job_results.html" if partial else "orders/job_list.html"
    response = render(request, template, context)
    # The same URL serves the partial and the full page, so caches must keep them apart.
    patch_vary_headers(response, ["HX-Request"])
    return response


def job_create(request):
    return job_form_page(request)


def job_edit(request, pk):
    return job_form_page(request, get_object_or_404(Job, pk=pk))


def job_form_page(request, job=None):
    """New job (``job`` None) or edit of one. Any employee may do either; status is separate."""
    form = JobForm(request.POST or None, instance=job)
    if request.method == "POST" and form.is_valid():
        if job is None:
            form.instance.created_by = request.user
        saved = form.save()
        messages.success(request, f"Job {saved.name} {'updated' if job else 'created'}.")
        return redirect("orders:job_list")
    return render(request, "orders/job_form.html", {"form": form, "job": job})


@manager_required
@require_POST
def job_close(request, pk):
    return set_job_status(request, pk, Job.Status.CLOSED)


@manager_required
@require_POST
def job_reopen(request, pk):
    return set_job_status(request, pk, Job.Status.ACTIVE)


def set_job_status(request, pk, status):
    """Close or reopen a job, then go back to the page the button was on (the filtered list)."""
    job = get_object_or_404(Job, pk=pk)
    job.status = status
    job.save(update_fields=["status"])
    verb = "closed" if status == Job.Status.CLOSED else "reopened"
    messages.success(request, f"Job {job.name} {verb}.")
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect("orders:job_list")


def orders_with_totals():
    """Orders with their line count, units sent and returned, and cost at the saved prices."""
    return (
        MaterialOrder.objects.select_related("job", "created_by")
        .annotate(
            line_count=Count("lines"),
            sent=Coalesce(Sum("lines__quantity", filter=Q(lines__quantity__gt=0)), 0),
            returned=Coalesce(-Sum("lines__quantity", filter=Q(lines__quantity__lt=0)), 0),
            total_cost=Coalesce(
                Sum(F("lines__quantity") * F("lines__unit_price"), output_field=MONEY),
                Decimal(0),
            ),
        )
        .order_by("-date", "-pk")
    )


@require_GET
def order_list(request):
    page = Paginator(orders_with_totals(), ORDERS_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "orders/order_list.html", {"page": page})


@require_GET  # Edits post to order_edit; orders are never deleted.
def order_detail(request, pk):
    order = get_object_or_404(orders_with_totals(), pk=pk)
    # Before → after stock is shown once, right after the order is saved.
    changes = request.session.pop(confirmation_key(pk), None)
    rows = [
        {"line": line, "change": changes.get(str(line.variant_id)) if changes else None}
        for line in order.lines.select_related("variant__product")
    ]
    return render(
        request,
        "orders/order_detail.html",
        {
            "order": order,
            "rows": rows,
            "just_saved": changes is not None,
            "edits": order.edits.select_related("edited_by"),
        },
    )


def order_create(request):
    return order_form_page(request)


def order_edit(request, pk):
    return order_form_page(request, get_object_or_404(MaterialOrder, pk=pk))


def order_form_page(request, order=None):
    """New order (``order`` None) or edit of a saved one; both save through the services.

    Any employee may do either. Prices are shown to managers only (the template checks).
    """
    saved_lines = order.lines.select_related("variant__product") if order else []
    if request.method == "POST":
        form = OrderForm(request.POST)
        formset = LineFormSet(request.POST, prefix="lines")
    elif order:
        form = OrderForm(initial={"job": order.job})
        formset = LineFormSet(
            prefix="lines",
            initial=[{"variant": ln.variant, "quantity": ln.quantity} for ln in saved_lines],
        )
        formset.extra = 0
    else:
        form = OrderForm()
        formset = LineFormSet(prefix="lines")

    service_errors = []
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        job = form.cleaned_data["job"]
        try:
            if order:
                result = update_order(order, edited_by=request.user, job=job, lines=formset.lines())
            else:
                result = create_order(job=job, created_by=request.user, lines=formset.lines())
        except ValidationError as error:
            service_errors = error.messages
        else:
            return saved_redirect(request, result, edited=order is not None)

    if request.method == "POST":
        # As on receipts: re-show only rows the user filled in, keeping one row to type in.
        lines = [line for line in formset if line.has_changed()] or formset.forms[:1]
    else:
        lines = formset.forms
    # A saved line keeps the price it was saved with; anything new shows today's price.
    saved = {ln.variant_id: ln for ln in saved_lines}
    for line in lines:
        variant = line.selected_variant
        old = saved.get(variant.pk) if variant else None
        line.unit_price = old.unit_price if old else (variant.product.price if variant else None)
    # For line-entry.js: a color already on the saved order keeps its price, and its on-hand
    # count already includes the saved quantity (used for the "leaves stock at" hint).
    saved_lines_js = {
        str(pk): {
            "qty": ln.quantity,
            **({"price": str(ln.unit_price)} if request.user.is_manager else {}),
        }
        for pk, ln in saved.items()
    }
    return render(
        request,
        "orders/order_form.html",
        {
            "form": form,
            "formset": formset,
            "lines": lines,
            "order": order,
            "saved_lines": saved_lines_js,
            "service_errors": service_errors,
        },
    )


def saved_redirect(request, result, *, edited):
    """Back to the detail page, with before → after stock shown once and any warnings."""
    order = result.order
    if edited and result.edit is None:
        messages.info(request, "Nothing changed, so nothing was saved.")
        return redirect("orders:order_detail", pk=order.pk)
    if result.changes:
        request.session[confirmation_key(order.pk)] = {
            str(c.variant.pk): [c.before, c.after] for c in result.changes
        }
    if not edited:
        messages.success(request, f"Order #{order.pk} saved for {order.job}. Stock is updated.")
    elif result.changes:
        messages.success(request, f"Order #{order.pk} updated. Stock moved by the difference.")
    else:
        messages.success(request, f"Order #{order.pk} updated. Stock didn't change.")
    for warning in result.warnings:
        messages.warning(request, warning)
    return redirect("orders:order_detail", pk=order.pk)


@require_GET
def order_line(request):
    """HTMX "Add line": one blank row, plus the formset's bumped TOTAL_FORMS (out of band).

    ``editing`` is set on an order's edit page, where the on-hand column is hidden.
    """
    try:
        index = int(request.GET.get("lines-TOTAL_FORMS", ""))
    except ValueError:
        index = 0
    # Past MAX_LINES the formset rejects the submission with a clear error.
    index = max(0, min(index, MAX_LINES))
    line = LineForm(prefix=f"lines-{index}", empty_permitted=True, use_required_attribute=False)
    context = {"line": line, "total_forms": index + 1, "editing": "editing" in request.GET}
    return render(request, "orders/_order_line_added.html", context)


def confirmation_key(order_pk):
    return f"order-{order_pk}-changes"


@require_GET
def job_search(request):
    """Type-ahead partial for the order form: active jobs matching every word of ``q``."""
    query = request.GET.get("q", "")
    jobs = Job.objects.none()
    if query.split():
        jobs = Job.objects.filter(job_search_query(query), status=Job.Status.ACTIVE).order_by(
            "name"
        )[:SEARCH_LIMIT]
    return render(request, "orders/_job_options.html", {"jobs": jobs, "query": query.strip()})
