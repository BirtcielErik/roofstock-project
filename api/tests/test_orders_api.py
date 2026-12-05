from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from inventory.tests.factories import ProductVariantFactory
from orders.models import Job, MaterialOrder
from orders.services import create_order
from orders.tests.factories import JobFactory

ORDERS = reverse("api:order-list")


@pytest.fixture
def api(warehouse_user):
    client = APIClient()
    client.force_authenticate(warehouse_user)
    return client


@pytest.mark.django_db
def test_creating_an_order_moves_stock_like_the_web_and_returns_warnings(api):
    job = JobFactory(name="Smith Roof")
    shingles = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=20)
    drip_edge = ProductVariantFactory(product__name="Drip Edge", color="White", quantity=3)
    vents = ProductVariantFactory(product__name="Ridge Vent", color="Black", quantity=4)

    response = api.post(
        ORDERS,
        {
            "job": job.pk,
            "lines": [
                {"variant": shingles.pk, "quantity": 5},  # send
                {"variant": drip_edge.pk, "quantity": 8},  # send more than on hand
                {"variant": vents.pk, "quantity": -2},  # return
            ],
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    for variant in (shingles, drip_edge, vents):
        variant.refresh_from_db()
    assert (shingles.quantity, drip_edge.quantity, vents.quantity) == (15, -5, 6)
    assert response.data["warnings"] == ["Drip Edge — White: this leaves stock at -5."]
    order = MaterialOrder.objects.get(pk=response.data["id"])
    assert order.job == job
    assert sorted(order.lines.values_list("quantity", flat=True)) == [-2, 5, 8]


@pytest.fixture
def shingles(db):
    return ProductVariantFactory(
        product__name="Shingles", product__price=Decimal("40.00"), color="Charcoal", quantity=20
    )


@pytest.fixture
def order(shingles, warehouse_user):
    job = JobFactory(name="Smith Roof")
    return create_order(job=job, created_by=warehouse_user, lines=[(shingles, 5)]).order


def detail_url(order):
    return reverse("api:order-detail", args=[order.pk])


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("lines", "message"),
    [
        ([], "Add at least one line."),
        ([(0, 0)], "quantity can't be zero."),
        ([(0, 2), (0, 3)], "is listed more than once"),
    ],
)
def test_order_create_enforces_the_web_rules_and_saves_nothing(api, shingles, lines, message):
    job = JobFactory()
    body = {"job": job.pk, "lines": [{"variant": shingles.pk, "quantity": q} for _, q in lines]}

    response = api.post(ORDERS, body, format="json")

    assert response.status_code == 400
    assert message in " ".join(response.data["non_field_errors"])
    assert not MaterialOrder.objects.exists()
    shingles.refresh_from_db()
    assert shingles.quantity == 20


@pytest.mark.django_db
def test_orders_for_closed_jobs_are_rejected(api, shingles):
    job = JobFactory(name="Old Job", closed=True)

    response = api.post(
        ORDERS, {"job": job.pk, "lines": [{"variant": shingles.pk, "quantity": 1}]}, format="json"
    )

    assert response.status_code == 400
    assert "Old Job is closed" in response.data["job"][0]
    assert not MaterialOrder.objects.exists()


@pytest.mark.django_db
def test_archived_colors_can_be_sent_and_returned(api):
    archived = ProductVariantFactory(is_active=False, quantity=4)
    job = JobFactory()

    response = api.post(
        ORDERS, {"job": job.pk, "lines": [{"variant": archived.pk, "quantity": -3}]}, format="json"
    )

    assert response.status_code == 201
    archived.refresh_from_db()
    assert archived.quantity == 7


@pytest.mark.django_db
def test_any_employee_can_edit_an_order_keeping_saved_prices(api, order, shingles, warehouse_user):
    shingles.product.price = Decimal("99.00")  # price rises after the order was saved
    shingles.product.save()
    vents = ProductVariantFactory(product__name="Ridge Vent", color="Black", quantity=10)
    new_job = JobFactory(name="Jones Roof")

    response = api.put(
        detail_url(order),
        {
            "job": new_job.pk,
            "lines": [
                {"variant": shingles.pk, "quantity": 8},  # 5 → 8
                {"variant": vents.pk, "quantity": 2},  # added
            ],
        },
        format="json",
    )

    assert response.status_code == 200, response.data
    shingles.refresh_from_db()
    vents.refresh_from_db()
    assert (shingles.quantity, vents.quantity) == (12, 8)
    order.refresh_from_db()
    assert order.job == new_job
    prices = dict(order.lines.values_list("variant__color", "unit_price"))
    assert prices == {"Charcoal": Decimal("40.00"), "Black": vents.product.price}
    assert response.data["edits"][0]["changes"] == [
        "Job: Smith Roof → Jones Roof",
        "Shingles — Charcoal: +5 → +8",
        "Added Ridge Vent — Black: +2",
    ]
    assert response.data["edits"][0]["edited_by"] == str(warehouse_user)
    assert response.data["warnings"] == []


@pytest.mark.django_db
def test_patching_only_the_job_keeps_the_lines(api, order, shingles):
    new_job = JobFactory(name="Jones Roof")

    response = api.patch(detail_url(order), {"job": new_job.pk}, format="json")

    assert response.status_code == 200
    shingles.refresh_from_db()
    assert shingles.quantity == 15
    assert order.lines.get().quantity == 5
    assert order.edits.get().changes == ["Job: Smith Roof → Jones Roof"]


@pytest.mark.django_db
def test_saving_an_order_unchanged_logs_nothing(api, order, shingles):
    body = {"job": order.job_id, "lines": [{"variant": shingles.pk, "quantity": 5}]}

    assert api.put(detail_url(order), body, format="json").status_code == 200

    assert not order.edits.exists()


@pytest.mark.django_db
def test_orders_on_closed_jobs_cannot_be_edited(api, order, shingles):
    order.job.status = Job.Status.CLOSED
    order.job.save()
    body = {"job": order.job_id, "lines": [{"variant": shingles.pk, "quantity": 1}]}

    response = api.put(detail_url(order), body, format="json")

    assert response.status_code == 400
    shingles.refresh_from_db()
    assert shingles.quantity == 15


@pytest.mark.django_db
def test_orders_filter_by_job(api, order, shingles, warehouse_user):
    other = create_order(job=JobFactory(), created_by=warehouse_user, lines=[(shingles, 1)]).order

    response = api.get(ORDERS, {"job": other.job_id})

    assert [row["id"] for row in response.data["results"]] == [other.pk]
