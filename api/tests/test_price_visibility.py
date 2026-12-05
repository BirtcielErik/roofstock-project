from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.tests.factories import UserFactory
from inventory.tests.factories import ProductVariantFactory
from orders.services import create_order
from orders.tests.factories import JobFactory

PRICE = Decimal("42.37")  # distinctive, so a leak is easy to spot in the raw JSON
PRICE_KEYS = {"price", "unit_price", "line_total"}


def keys_in(data):
    """Every dict key anywhere in a decoded JSON response."""
    if isinstance(data, dict):
        return set(data) | {k for value in data.values() for k in keys_in(value)}
    if isinstance(data, list):
        return {k for item in data for k in keys_in(item)}
    return set()


@pytest.fixture
def world(db, manager):
    job = JobFactory()
    shingles = ProductVariantFactory(product__price=PRICE, quantity=20)
    order = create_order(job=job, created_by=manager, lines=[(shingles, 3)]).order
    return job, shingles, order


def price_responses(client, world):
    """Every API response that would carry a price, reads and a write alike."""
    job, shingles, order = world
    return [
        client.get(reverse("api:variant-list")),
        client.get(reverse("api:variant-detail", args=[shingles.pk])),
        client.get(reverse("api:order-list")),
        client.get(reverse("api:order-detail", args=[order.pk])),
        client.post(
            reverse("api:order-list"),
            {"job": job.pk, "lines": [{"variant": shingles.pk, "quantity": 2}]},
            format="json",
        ),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_never_receive_a_price_from_the_api(world, role):
    client = APIClient()
    client.force_authenticate(UserFactory(role=role))

    for response in price_responses(client, world):
        assert response.status_code in (200, 201), response.data
        assert not keys_in(response.json()) & PRICE_KEYS, response.request["PATH_INFO"]
        assert str(PRICE) not in response.content.decode()


@pytest.mark.django_db
def test_managers_receive_prices_from_the_api(world, manager):
    client = APIClient()
    client.force_authenticate(manager)

    for response in price_responses(client, world):
        assert response.status_code in (200, 201), response.data
        assert str(PRICE) in response.content.decode(), response.request["PATH_INFO"]
    order = price_responses(client, world)[3].json()
    assert {"unit_price", "line_total"} <= set(order["lines"][0])
