from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.tests.factories import UserFactory
from orders.models import Job
from orders.tests.factories import JobFactory


def test_job_name_unique_ignoring_case_and_spaces(client, warehouse_user):
    JobFactory(name="smith roof")
    client.force_login(warehouse_user)

    response = client.post(reverse("orders:job_create"), {"name": " Smith  Roof ", "customer": ""})

    assert response.status_code == 200
    assert response.context["form"].errors["name"] == ["A job with this name already exists."]
    assert Job.objects.count() == 1
    # The database enforces it too, for anything that bypasses the form.
    with pytest.raises(IntegrityError), transaction.atomic():
        Job.objects.create(name=" SMITH ROOF ", created_by=warehouse_user)


def test_only_managers_close_and_reopen_jobs(client, manager, warehouse_user, crew_leader):
    job = JobFactory()
    close = reverse("orders:job_close", args=[job.pk])
    reopen = reverse("orders:job_reopen", args=[job.pk])

    for user in (warehouse_user, crew_leader):
        client.force_login(user)
        assert client.post(close).status_code == 403
        job.refresh_from_db()
        assert job.status == Job.Status.ACTIVE

    client.force_login(manager)
    client.post(close)
    job.refresh_from_db()
    assert job.status == Job.Status.CLOSED

    for user in (warehouse_user, crew_leader):
        client.force_login(user)
        assert client.post(reopen).status_code == 403
        job.refresh_from_db()
        assert job.status == Job.Status.CLOSED

    client.force_login(manager)
    client.post(reopen)
    job.refresh_from_db()
    assert job.status == Job.Status.ACTIVE


# ----- Normal tests (not TDD) -----


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url",
    [
        reverse("orders:job_list"),
        reverse("orders:job_create"),
        reverse("orders:job_search"),
        reverse("orders:job_edit", args=[1]),
        reverse("orders:job_close", args=[1]),
        reverse("orders:job_reopen", args=[1]),
    ],
)
def test_anonymous_users_are_sent_to_login(client, url):
    JobFactory(pk=1)

    response = client.post(url) if url.endswith(("close/", "reopen/")) else client.get(url)

    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


def test_close_and_reopen_reject_get(client, manager):
    job = JobFactory()
    client.force_login(manager)

    assert client.get(reverse("orders:job_close", args=[job.pk])).status_code == 405
    assert client.get(reverse("orders:job_reopen", args=[job.pk])).status_code == 405


def test_close_returns_to_the_filtered_list(client, manager):
    job = JobFactory()
    client.force_login(manager)
    back = reverse("orders:job_list") + "?status=active&q=job"

    response = client.post(reverse("orders:job_close", args=[job.pk]), {"next": back})

    assert response.url == back


def test_close_ignores_an_offsite_next(client, manager):
    job = JobFactory()
    client.force_login(manager)

    response = client.post(
        reverse("orders:job_close", args=[job.pk]), {"next": "https://evil.example/"}
    )

    assert response.url == reverse("orders:job_list")


@pytest.mark.parametrize("role", ["manager", "warehouse", "crew_leader"])
def test_job_list_renders_for_each_role(client, db, role):
    JobFactory(name="Henderson Tear-Off", customer="Lisa Henderson")
    client.force_login(UserFactory(role=role))

    response = client.get(reverse("orders:job_list"))

    assert response.status_code == 200
    html = response.content.decode()
    assert "Henderson Tear-Off" in html and "Lisa Henderson" in html


def test_close_and_reopen_buttons_shown_to_managers_only(client, manager, warehouse_user):
    JobFactory()
    JobFactory(closed=True)
    url = reverse("orders:job_list")

    client.force_login(warehouse_user)
    assert 'data-testid="job-status-button"' not in client.get(url).content.decode()

    client.force_login(manager)
    html = client.get(url).content.decode()
    assert html.count('data-testid="job-status-button"') == 2
    assert ">Close</button>" in html and ">Reopen</button>" in html


def test_job_list_filters_by_status_and_search(client, warehouse_user):
    JobFactory(name="Smith Roof", customer="Ann Smith")
    JobFactory(name="Patel Duplex", customer="Raj Patel", closed=True)
    JobFactory(name="Jones Porch", customer="Ann Jones", closed=True)
    client.force_login(warehouse_user)

    def names(**params):
        response = client.get(reverse("orders:job_list"), params)
        return [job.name for job in response.context["page"].object_list]

    assert names() == ["Smith Roof", "Jones Porch", "Patel Duplex"]  # active first
    assert names(status="active") == ["Smith Roof"]
    assert names(status="closed") == ["Jones Porch", "Patel Duplex"]
    assert names(q="ann") == ["Smith Roof", "Jones Porch"]
    assert names(q="ann", status="closed") == ["Jones Porch"]
    assert names(status="bogus") == names()


def test_job_list_sorts(client, warehouse_user):
    now = timezone.now()
    for name, days_ago, closed in [("Bravo", 3, False), ("Alpha", 1, True), ("Charlie", 2, False)]:
        job = JobFactory(name=name, closed=closed)
        Job.objects.filter(pk=job.pk).update(created_at=now - timedelta(days=days_ago))
    client.force_login(warehouse_user)

    def names(**params):
        response = client.get(reverse("orders:job_list"), params)
        return [job.name for job in response.context["page"].object_list]

    assert names() == ["Bravo", "Charlie", "Alpha"]  # active first, then name
    assert names(sort="name") == ["Alpha", "Bravo", "Charlie"]
    assert names(sort="-created") == ["Alpha", "Charlie", "Bravo"]
    assert names(sort="created") == ["Bravo", "Charlie", "Alpha"]
    assert names(sort="bogus") == names()


def test_htmx_requests_get_only_the_results(client, warehouse_user):
    JobFactory(name="Smith Roof")
    client.force_login(warehouse_user)
    url = reverse("orders:job_list") + "?q=smith"

    partial = client.get(url, headers={"HX-Request": "true"})
    full = client.get(url)
    restore = client.get(url, headers={"HX-Request": "true", "HX-History-Restore-Request": "true"})

    assert "Smith Roof" in partial.content.decode()
    assert 'id="job-filters"' not in partial.content.decode()
    assert 'id="job-filters"' in full.content.decode()
    assert 'id="job-filters"' in restore.content.decode()
    assert "HX-Request" in partial["Vary"]


def test_job_list_paginates_25_per_page_keeping_filters(client, warehouse_user):
    for i in range(30):
        JobFactory(name=f"Job {i:02}", closed=True)
    client.force_login(warehouse_user)

    first = client.get(reverse("orders:job_list"), {"status": "closed"})
    second = client.get(reverse("orders:job_list"), {"status": "closed", "page": 2})

    assert len(first.context["page"].object_list) == 25
    assert len(second.context["page"].object_list) == 5
    assert "status=closed&amp;page=2" in first.content.decode()


def test_any_employee_can_create_a_job(client, crew_leader):
    client.force_login(crew_leader)

    response = client.post(
        reverse("orders:job_create"), {"name": "  Garcia   Skylight ", "customer": "Luis Garcia"}
    )

    assert response.url == reverse("orders:job_list")
    job = Job.objects.get()
    assert (job.name, job.customer, job.status, job.created_by) == (
        "Garcia Skylight",
        "Luis Garcia",
        Job.Status.ACTIVE,
        crew_leader,
    )


def test_job_name_is_required(client, warehouse_user):
    client.force_login(warehouse_user)

    response = client.post(reverse("orders:job_create"), {"name": "   ", "customer": "x"})

    assert response.status_code == 200
    assert "name" in response.context["form"].errors
    assert not Job.objects.exists()


def test_any_employee_can_edit_a_job_including_closed_ones(client, warehouse_user):
    job = JobFactory(name="Patel Duplex", closed=True)
    client.force_login(warehouse_user)

    assert client.get(reverse("orders:job_edit", args=[job.pk])).status_code == 200
    response = client.post(
        reverse("orders:job_edit", args=[job.pk]),
        {"name": "Patel Duplex Units A-B", "customer": "Raj Patel"},
    )

    assert response.url == reverse("orders:job_list")
    job.refresh_from_db()
    assert (job.name, job.customer, job.status) == (
        "Patel Duplex Units A-B",
        "Raj Patel",
        Job.Status.CLOSED,  # editing never changes status
    )


def test_editing_a_job_can_change_only_its_own_names_case(client, warehouse_user):
    job = JobFactory(name="smith roof")
    client.force_login(warehouse_user)

    client.post(reverse("orders:job_edit", args=[job.pk]), {"name": "Smith Roof", "customer": ""})

    job.refresh_from_db()
    assert job.name == "Smith Roof"


def test_editing_a_job_to_another_jobs_name_is_rejected(client, warehouse_user):
    JobFactory(name="Smith Roof")
    job = JobFactory(name="Jones Porch")
    client.force_login(warehouse_user)

    response = client.post(
        reverse("orders:job_edit", args=[job.pk]), {"name": "SMITH roof", "customer": ""}
    )

    assert response.context["form"].errors["name"] == ["A job with this name already exists."]
    job.refresh_from_db()
    assert job.name == "Jones Porch"


def test_job_search_returns_active_jobs_only(client, crew_leader):
    JobFactory(name="Smith Roof", customer="Ann Smith")
    JobFactory(name="Smith Garage", closed=True)
    JobFactory(name="Jones Porch", customer="Ann Jones")
    client.force_login(crew_leader)

    def found(q):
        return [j.name for j in client.get(reverse("orders:job_search"), {"q": q}).context["jobs"]]

    assert found("smith") == ["Smith Roof"]
    assert found("ann") == ["Jones Porch", "Smith Roof"]
    assert found("") == []
    html = client.get(reverse("orders:job_search"), {"q": "garage"}).content.decode()
    assert "No active jobs match" in html
