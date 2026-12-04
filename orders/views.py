from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import manager_required

from .forms import JobForm
from .models import Job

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
