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
    assert ">-3<" in html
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
    assert response.context["page"].paginator.count > 30


@pytest.mark.django_db
def test_seeded_archived_color_appears_only_under_show_archived(client):
    call_command("seed", stdout=StringIO())
    archived = ProductVariant.objects.get(is_active=False)
    client.force_login(UserFactory(role="manager"))

    def all_rows(params):
        return client.get(reverse("inventory:list"), params).context["page"].paginator.object_list

    default, shown = all_rows({}), all_rows({"archived": "1"})

    assert archived not in default
    assert archived in shown


def test_search_matches_product_name_or_color_and_combines_with_sort(client, warehouse_user):
    shingles = ProductFactory(name="Timberline HDZ")
    ProductVariantFactory(product=shingles, color="Charcoal", quantity=40)
    ProductVariantFactory(product=shingles, color="Barkwood", quantity=5)
    ProductVariantFactory(product__name="Charcoal Ridge Cap", color="", quantity=12)
    ProductVariantFactory(product__name="Drip Edge", color="White", quantity=8)
    client.force_login(warehouse_user)

    response = client.get(reverse("inventory:list"), {"q": "charcoal", "sort": "on_hand"})

    # Every word must match the product name or the color; results honour the sort.
    assert [str(v) for v in response.context["variants"]] == [
        "Charcoal Ridge Cap",
        "Timberline HDZ — Charcoal",
    ]
    narrowed = client.get(reverse("inventory:list"), {"q": "timberline charcoal"})
    assert [str(v) for v in narrowed.context["variants"]] == ["Timberline HDZ — Charcoal"]


def rows(html):
    """The HTML of each variant row, in order."""
    return [chunk.split("</tr>")[0] for chunk in html.split('data-testid="variant-row"')[1:]]


def row_badges(html):
    """Map each variant row's color to the stock badges shown on it."""
    badges = {}
    for row in rows(html):
        color = row.split('data-testid="variant-color">')[1].split("<")[0].strip()
        badges[color] = [b for b in ("low", "negative") if f'data-testid="badge-{b}"' in row]
    return badges


def test_low_stock_filter_and_badges_follow_threshold_and_sign(client, warehouse_user):
    shingles = ProductFactory(name="Timberline HDZ", low_stock_threshold=10)
    ProductVariantFactory(product=shingles, color="Plenty", quantity=11)
    ProductVariantFactory(product=shingles, color="AtThreshold", quantity=10)
    ProductVariantFactory(product=shingles, color="Empty", quantity=0)
    ProductVariantFactory(product=shingles, color="Owed", quantity=-2)
    client.force_login(warehouse_user)

    everything = client.get(reverse("inventory:list")).content.decode()
    low_only = client.get(reverse("inventory:list"), {"low": "1"}).content.decode()

    # At or below threshold is Low; below zero is Negative (instead of Low).
    assert row_badges(everything) == {
        "AtThreshold": ["low"],
        "Empty": ["low"],
        "Owed": ["negative"],
        "Plenty": [],
    }
    # "Low stock only" keeps every flagged row, negative ones included.
    assert row_badges(low_only) == {
        "AtThreshold": ["low"],
        "Empty": ["low"],
        "Owed": ["negative"],
    }


def test_non_default_sort_shows_full_name_and_colors_hint(client, warehouse_user):
    shingles = ProductFactory(name="Timberline HDZ", low_stock_threshold=10)
    ProductVariantFactory(product=shingles, color="Charcoal", quantity=2)
    ProductVariantFactory(product=shingles, color="Barkwood", quantity=5)
    ProductVariantFactory(product=shingles, color="Pewter", quantity=50)
    ProductVariantFactory(product=shingles, color="Hickory", quantity=1, is_active=False)
    ProductVariantFactory(
        product__name="Cobra Ridge Vent", product__low_stock_threshold=10, color="", quantity=1
    )
    client.force_login(warehouse_user)

    sorted_html = client.get(
        reverse("inventory:list"), {"low": "1", "sort": "on_hand"}
    ).content.decode()
    grouped_html = client.get(reverse("inventory:list"), {"low": "1"}).content.decode()

    # Flat list: every row names its product; multi-color products say how many of their
    # (visible) colors match the current filters. Archived Hickory doesn't count.
    assert 'data-testid="product-group"' not in sorted_html
    cobra, charcoal, barkwood = rows(sorted_html)
    assert "Cobra Ridge Vent" in cobra and "colors" not in cobra
    for row in (charcoal, barkwood):
        assert "Timberline HDZ" in row
        assert 'data-testid="colors-hint">2 of 3 colors<' in row
    # Default sort keeps the grouped layout without hints.
    assert grouped_html.count('data-testid="product-group"') == 2
    assert 'data-testid="colors-hint"' not in grouped_html


def make_colors(count, **product_kwargs):
    product = ProductFactory(name="Shingles", low_stock_threshold=10, **product_kwargs)
    return [
        ProductVariantFactory(product=product, color=f"Color {i:02}", quantity=i)
        for i in range(count)
    ]


def test_pages_hold_25_rows_and_pager_links_keep_other_parameters(client, warehouse_user):
    make_colors(30)
    client.force_login(warehouse_user)
    params = {"q": "color", "sort": "-on_hand"}

    first = client.get(reverse("inventory:list"), params)
    second = client.get(reverse("inventory:list"), {**params, "page": "2"})

    assert len(first.context["variants"]) == 25
    assert [v.quantity for v in second.context["variants"]] == [4, 3, 2, 1, 0]
    html = first.content.decode()
    assert "Page 1 of 2 · 30 colors" in html
    next_link = html.split('data-testid="page-next"')[0].rsplit("href=", 1)[1]
    assert "q=color" in next_link and "sort=-on_hand" in next_link and "page=2" in next_link


def test_out_of_range_page_and_unknown_sort_fall_back(client, warehouse_user):
    make_colors(3)
    client.force_login(warehouse_user)

    response = client.get(reverse("inventory:list"), {"page": "99", "sort": "bogus"})

    assert response.status_code == 200
    assert response.context["sort"] == "product"
    assert len(response.context["variants"]) == 3


def test_htmx_request_gets_results_partial_with_same_rows(client, warehouse_user):
    make_colors(4)
    client.force_login(warehouse_user)
    params = {"low": "1", "sort": "on_hand"}

    full = client.get(reverse("inventory:list"), params)
    partial = client.get(reverse("inventory:list"), params, headers={"HX-Request": "true"})

    partial_html = partial.content.decode()
    assert "<html" not in partial_html and 'id="inventory-filters"' not in partial_html
    assert rows(partial_html) == rows(full.content.decode())
    assert "HX-Request" in partial["Vary"]


def test_htmx_history_restore_gets_the_full_page(client, warehouse_user):
    make_colors(2)
    client.force_login(warehouse_user)

    response = client.get(
        reverse("inventory:list"),
        {"q": "color"},
        headers={"HX-Request": "true", "HX-History-Restore-Request": "true"},
    )

    html = response.content.decode()
    assert "<html" in html
    # No client-side snapshot, so Back always comes here and the controls match the URL.
    assert 'hx-history="false"' in html
    assert 'name="q" value="color"' in html
    # And whatever HTMX restores, url-state.js resets the controls from the URL.
    assert "js/url-state.js" in html and "data-url-state" in html


def test_full_load_shows_url_state_in_the_controls(client, warehouse_user):
    make_colors(2)
    client.force_login(warehouse_user)

    html = client.get(
        reverse("inventory:list"), {"q": "color 01", "sort": "color", "low": "1"}
    ).content.decode()

    assert 'name="q" value="color 01"' in html
    assert '<option value="color" selected>' in html
    assert 'name="low" value="1" class="checkbox checkbox-sm filter-toggle" checked' in html


def test_filters_with_no_matches_say_so(client, warehouse_user):
    make_colors(2)
    client.force_login(warehouse_user)

    html = client.get(reverse("inventory:list"), {"q": "zzz"}).content.decode()

    assert "No colors match these filters." in html


@pytest.mark.django_db
def test_seeded_prices_never_reach_non_managers(client):
    """Every seeded price is absent from the page for a warehouse user."""
    call_command("seed", stdout=StringIO())

    html = get_list(client, UserFactory(role="warehouse")).content.decode()

    for price in Product.objects.values_list("price", flat=True):
        assert usd(price) not in html
