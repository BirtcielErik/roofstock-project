import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from inventory.tests.factories import ProductVariantFactory
from orders.models import Job
from orders.tests.factories import JobFactory

JOBS = reverse("api:job-list")
VARIANTS = reverse("api:variant-list")


def authed(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def names(response, key="name"):
    return [row[key] for row in response.data["results"]]


# ----- Jobs -----


@pytest.mark.django_db
def test_any_employee_can_create_and_rename_a_job(crew_leader):
    client = authed(crew_leader)

    created = client.post(JOBS, {"name": "  Smith   Roof ", "customer": "Pat"}, format="json")
    assert created.status_code == 201, created.data
    job = Job.objects.get(pk=created.data["id"])
    assert (job.name, job.created_by, job.status) == ("Smith Roof", crew_leader, "active")

    url = reverse("api:job-detail", args=[job.pk])
    renamed = client.patch(url, {"name": "Smith Re-roof"}, format="json")
    assert renamed.status_code == 200
    job.refresh_from_db()
    assert job.name == "Smith Re-roof"


@pytest.mark.django_db
def test_job_names_are_unique_ignoring_case_and_spaces(warehouse_user):
    JobFactory(name="smith roof")
    other = JobFactory(name="Jones Roof")
    client = authed(warehouse_user)

    created = client.post(JOBS, {"name": " Smith  Roof "}, format="json")
    assert created.status_code == 400
    assert created.data["name"] == ["A job with this name already exists."]

    url = reverse("api:job-detail", args=[other.pk])
    renamed = client.patch(url, {"name": "SMITH ROOF"}, format="json")
    assert renamed.status_code == 400
    # Saving a job under its own name is fine.
    assert client.patch(url, {"name": "jones roof"}, format="json").status_code == 200


@pytest.mark.django_db
def test_status_cannot_be_changed_by_editing_a_job(warehouse_user):
    job = JobFactory()

    url = reverse("api:job-detail", args=[job.pk])
    authed(warehouse_user).patch(url, {"status": "closed"}, format="json")

    job.refresh_from_db()
    assert job.is_active


@pytest.mark.django_db
def test_managers_close_and_reopen_jobs(manager):
    job = JobFactory()
    client = authed(manager)

    closed = client.post(reverse("api:job-close", args=[job.pk]))
    assert (closed.status_code, closed.data["status"]) == (200, "closed")
    job.refresh_from_db()
    assert not job.is_active

    reopened = client.post(reverse("api:job-reopen", args=[job.pk]))
    assert reopened.data["status"] == "active"
    job.refresh_from_db()
    assert job.is_active


@pytest.mark.django_db
def test_jobs_filter_by_status_and_search(warehouse_user):
    JobFactory(name="Smith Roof", customer="Pat Smith")
    JobFactory(name="Jones Roof", customer="Lee Jones", closed=True)
    JobFactory(name="Garcia Repair", customer="Ana Garcia")
    client = authed(warehouse_user)

    assert names(client.get(JOBS, {"status": "active"})) == ["Garcia Repair", "Smith Roof"]
    assert names(client.get(JOBS, {"status": "closed"})) == ["Jones Roof"]
    assert names(client.get(JOBS, {"search": "lee"})) == ["Jones Roof"]


# ----- Variants -----


@pytest.mark.django_db
def test_variants_search_filter_order_and_paginate(warehouse_user):
    charcoal = ProductVariantFactory(
        product__name="Shingles", color="Charcoal", quantity=40, product__low_stock_threshold=10
    )
    ProductVariantFactory(product=charcoal.product, color="Weathered Wood", quantity=-2)
    ProductVariantFactory(product=charcoal.product, color="Slate", quantity=5, is_active=False)
    ProductVariantFactory(product__name="Drip Edge", color="White", quantity=10)
    client = authed(warehouse_user)

    default = client.get(VARIANTS)
    assert names(default) == [
        "Drip Edge — White",
        "Shingles — Charcoal",
        "Shingles — Weathered Wood",
    ]
    assert default.data["count"] == 3

    assert names(client.get(VARIANTS, {"search": "weathered"})) == ["Shingles — Weathered Wood"]
    assert names(client.get(VARIANTS, {"low": "true"})) == [
        "Drip Edge — White",
        "Shingles — Weathered Wood",
    ]
    assert names(client.get(VARIANTS, {"ordering": "-quantity"}))[0] == "Shingles — Charcoal"
    archived = client.get(VARIANTS, {"include_archived": "true", "search": "slate"})
    assert [(row["name"], row["is_archived"]) for row in archived.data["results"]] == [
        ("Shingles — Slate", True)
    ]


@pytest.mark.django_db
def test_variant_list_pages_25_at_a_time(warehouse_user):
    ProductVariantFactory.create_batch(30)

    response = authed(warehouse_user).get(VARIANTS)

    assert response.data["count"] == 30
    assert len(response.data["results"]) == 25
    assert response.data["next"]
