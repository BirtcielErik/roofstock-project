from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse

from accounts.tests.factories import UserFactory
from core.templatetags.money import usd
from inventory.models import Product, ProductVariant
from inventory.tests.factories import ProductFactory, ProductVariantFactory


def get_list(client, user):
    client.force_login(user)
    response = client.get(reverse("inventory:list"))
    assert response.status_code == 200
    return response


def test_one_row_per_active_variant_sorted_by_product_then_color(client, warehouse_user):
    shingles = ProductFactory(name="Shingles")
    ProductVariantFactory(product=shingles, color="Pewter Gray")
    ProductVariantFactory(product=shingles, color="Charcoal")
    ProductVariantFactory(product__name="Drip Edge", color="White")
    ProductVariantFactory(product__name="Cobra Ridge Vent", color="")

    variants = list(get_list(client, warehouse_user).context["variants"])

    assert [str(v) for v in variants] == [
        "Cobra Ridge Vent",
        "Drip Edge — White",
        "Shingles — Charcoal",
        "Shingles — Pewter Gray",
    ]


def test_product_name_shown_once_per_group_with_swatches(client, warehouse_user):
    shingles = ProductFactory(name="Timberline HDZ")
    ProductVariantFactory(product=shingles, color="Charcoal", swatch="#3a3a3a")
    ProductVariantFactory(product=shingles, color="Barkwood", swatch="#5b4434")

    html = get_list(client, warehouse_user).content.decode()

    assert html.count("Timberline HDZ") == 1
    assert html.count('data-testid="product-group"') == 1
    assert html.count('data-testid="variant-row"') == 2
    assert "background: #3a3a3a" in html and "background: #5b4434" in html


def test_single_color_variant_is_labelled(client, warehouse_user):
    ProductVariantFactory(product__name="Cobra Ridge Vent", color="")

    html = get_list(client, warehouse_user).content.decode()

    assert "Single color" in html


def test_archived_products_and_variants_are_excluded(client, warehouse_user):
    shingles = ProductFactory(name="Timberline HDZ")
    ProductVariantFactory(product=shingles, color="Charcoal")
    ProductVariantFactory(product=shingles, color="Hickory", is_active=False)
    ProductVariantFactory(product__name="Discontinued Vent", product__is_active=False)

    html = get_list(client, warehouse_user).content.decode()

    assert "Charcoal" in html
    assert "Hickory" not in html
    assert "Discontinued Vent" not in html


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "sees_archived"),
    [("manager", True), ("warehouse", False), ("crew_leader", False)],
)
def test_show_archived_reveals_archived_items_to_managers_only(client, role, sees_archived):
    shingles = ProductFactory(name="Timberline HDZ")
    ProductVariantFactory(product=shingles, color="Charcoal")
    ProductVariantFactory(product=shingles, color="Hickory", is_active=False)
    ProductVariantFactory(product__name="Discontinued Vent", product__is_active=False, color="")

    client.force_login(UserFactory(role=role))
    response = client.get(reverse("inventory:list"), {"archived": "1"})
    html = response.content.decode()

    assert response.status_code == 200
    assert "Charcoal" in html
    assert ("Hickory" in html) is sees_archived
    assert ("Discontinued Vent" in html) is sees_archived


def test_shows_unit_on_hand_and_threshold(client, warehouse_user):
    ProductVariantFactory(
        product__name="Felt",
        product__unit="roll",
        product__low_stock_threshold=7,
        color="",
        quantity=-3,
    )

    html = get_list(client, warehouse_user).content.decode()

    assert "Roll" in html
    assert ">-3</td>" in html
    assert ">7</td>" in html


def test_manager_sees_extended_cost_per_row_and_total_value(client, manager):
    shingles = ProductFactory(name="Shingles", price=Decimal("42.50"))
    ProductVariantFactory(product=shingles, color="Barkwood", quantity=6)  # 255.00
    ProductVariantFactory(product=shingles, color="Charcoal", quantity=-3)  # -127.50
    ProductVariantFactory(product__price=Decimal("1000.00"), color="", quantity=2)  # 2,000.00
    # Archived stock is not on the list, so it's not in the total.
    ProductVariantFactory(product=shingles, color="Hickory", quantity=50, is_active=False)

    response = get_list(client, manager)
    html = response.content.decode()

    assert "Extended cost" in html
    assert ">$255.00</td>" in html
    assert ">-$127.50</td>" in html
    assert response.context["total_value"] == Decimal("2127.50")
    assert html.count("$2,127.50") == 2  # summary card and table footer


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_get_no_extended_cost_or_total(client, role):
    ProductVariantFactory(product__price=Decimal("42.50"), color="", quantity=6)

    response = get_list(client, UserFactory(role=role))
    html = response.content.decode()

    assert "Extended cost" not in html
    assert "Total inventory value" not in html
    assert "255.00" not in html
    assert "total_value" not in response.context


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["manager", "warehouse", "crew_leader"])
def test_seeded_inventory_page_renders_for_each_role(client, role):
    call_command("seed", stdout=StringIO())

    response = get_list(client, UserFactory(role=role))

    assert "GAF Timberline HDZ Shingles" in response.content.decode()
    assert len(response.context["variants"]) > 30


@pytest.mark.django_db
def test_seeded_archived_color_appears_only_under_show_archived(client):
    call_command("seed", stdout=StringIO())
    archived = ProductVariant.objects.get(is_active=False)
    client.force_login(UserFactory(role="manager"))

    default = client.get(reverse("inventory:list")).context["variants"]
    shown = client.get(reverse("inventory:list"), {"archived": "1"}).context["variants"]

    assert archived not in default
    assert archived in shown


@pytest.mark.django_db
def test_seeded_prices_never_reach_non_managers(client):
    """Every seeded price is absent from the page for a warehouse user."""
    call_command("seed", stdout=StringIO())

    html = get_list(client, UserFactory(role="warehouse")).content.decode()

    for price in Product.objects.values_list("price", flat=True):
        assert usd(price) not in html
