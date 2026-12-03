from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.tests.factories import UserFactory
from inventory.tests.factories import ProductFactory, ProductVariantFactory

SEARCH = reverse("inventory:variant_search")


def search(client, user, q):
    client.force_login(user)
    response = client.get(SEARCH, {"q": q})
    assert response.status_code == 200
    return response


@pytest.fixture
def catalog(db):
    shingles = ProductFactory(name="Timberline HDZ", price=Decimal("137.89"))
    ProductVariantFactory(product=shingles, color="Charcoal", swatch="#3a3a3a", quantity=42)
    ProductVariantFactory(product=shingles, color="Hickory", quantity=8, is_active=False)
    ProductVariantFactory(product__name="Drip Edge", color="Charcoal", quantity=5)
    ProductVariantFactory(product__name="Old Vent", product__is_active=False, color="")


def test_every_word_must_match_product_or_color(client, catalog, manager):
    variants = list(search(client, manager, "timb char").context["variants"])

    assert [str(v) for v in variants] == ["Timberline HDZ — Charcoal"]


def test_results_show_swatch_on_hand_and_archived_badge(client, catalog, manager):
    html = search(client, manager, "timberline").content.decode()

    assert "background: #3a3a3a" in html
    assert "42 on hand" in html and "8 on hand" in html
    assert html.count('data-testid="archived-badge"') == 1  # Hickory


def test_archived_colors_and_products_are_found_after_active_ones(client, catalog, manager):
    timberline = [str(v) for v in search(client, manager, "timberline").context["variants"]]
    old_vent = search(client, manager, "old vent").content.decode()

    assert timberline == ["Timberline HDZ — Charcoal", "Timberline HDZ — Hickory"]
    assert "Old Vent" in old_vent and 'data-testid="archived-badge"' in old_vent


def test_blank_query_returns_nothing(client, catalog, manager):
    html = search(client, manager, "  ").content.decode()

    assert "data-variant-option" not in html
    assert "No matches" not in html


def test_no_matches_says_so(client, catalog, manager):
    assert "No matches" in search(client, manager, "zzz").content.decode()


def test_results_are_capped(client, manager):
    for i in range(15):
        ProductVariantFactory(product__name=f"Nail box {i}")

    assert len(search(client, manager, "nail").context["variants"]) == 10


@pytest.mark.django_db
@pytest.mark.parametrize(("role", "sees_price"), [("manager", True), ("warehouse", False),
                                                  ("crew_leader", False)])  # fmt: skip
def test_open_to_every_employee_but_price_only_for_managers(client, catalog, role, sees_price):
    html = search(client, UserFactory(role=role), "timberline").content.decode()

    assert "data-variant-option" in html
    assert ("137.89" in html) is sees_price
    assert ("data-price" in html) is sees_price


def test_anonymous_users_are_sent_to_login(client, catalog):
    response = client.get(SEARCH, {"q": "timberline"})

    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))
