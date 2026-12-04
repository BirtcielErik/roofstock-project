from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from accounts.tests.factories import UserFactory
from inventory.models import Product, ProductVariant, SupplierReceipt
from inventory.swatches import SWATCHES
from inventory.tests.factories import ProductFactory, ProductVariantFactory


def management(prefix, total, initial):
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "100",
    }


def product_data(name="Timberline HDZ", **overrides):
    return {
        "name": name,
        "unit": "bundle",
        "price": "42.50",
        "low_stock_threshold": "10",
        **overrides,
    }


def new_rows(*rows, start=0):
    """POST data for new-color rows given as (color, swatch, quantity) tuples."""
    data = {}
    for i, (color, swatch, quantity) in enumerate(rows, start=start):
        data |= {
            f"variants-{i}-color": color,
            f"variants-{i}-swatch": swatch,
            f"variants-{i}-quantity": quantity,
        }
    return data


def saved_rows(*variants, inactive=()):
    """POST data re-submitting existing colors unchanged (except those listed as inactive)."""
    data = {}
    for i, v in enumerate(variants):
        data |= {
            f"variants-{i}-id": str(v.pk),
            f"variants-{i}-product": str(v.product_id),
            f"variants-{i}-color": v.color,
            f"variants-{i}-swatch": v.swatch,
        }
        if v not in inactive:
            data[f"variants-{i}-is_active"] = "on"
    return data


def edit_post(client, product, variants, *, extra=(), inactive=(), **fields):
    data = {
        **product_data(product.name, is_active="on"),
        **fields,
        **management("variants", total=len(variants) + len(extra), initial=len(variants)),
        **saved_rows(*variants, inactive=inactive),
        **new_rows(*extra, start=len(variants)),
    }
    if fields.get("is_active") is False:
        del data["is_active"]
    return client.post(reverse("inventory:product_edit", args=[product.pk]), data)


def messages_of(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


def listed(client, **params):
    """Variants on the inventory list, as text."""
    response = client.get(reverse("inventory:list"), params)
    return [str(v) for v in response.context["variants"]]


# ----- Creating -----


def test_create_product_with_colors_and_starting_quantities(client, manager):
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_create"),
        {
            **product_data(),
            **management("variants", total=3, initial=0),
            **new_rows(("Charcoal", "#3a3a3a", "40"), ("Barkwood", "#5b4434", ""), start=0),
            # Row 2 left blank: skipped.
            **new_rows(("", "", ""), start=2),
        },
    )

    product = Product.objects.get()
    assert response.status_code == 302
    assert response.url == reverse("inventory:product_edit", args=[product.pk])
    assert (product.unit, product.price, product.low_stock_threshold) == (
        "bundle",
        Decimal("42.50"),
        10,
    )
    assert dict(product.variants.values_list("color", "quantity")) == {
        "Charcoal": 40,
        "Barkwood": 0,
    }
    receipt = SupplierReceipt.objects.get()
    assert receipt.type == SupplierReceipt.Type.OPENING_BALANCE
    assert list(receipt.lines.values_list("variant__color", "quantity")) == [("Charcoal", 40)]
    assert any(f"receipt #{receipt.pk}" in m for m in messages_of(response))


def test_create_with_no_colors_entered_makes_a_single_color_product(client, manager):
    client.force_login(manager)

    client.post(
        reverse("inventory:product_create"),
        {**product_data("Cobra Ridge Vent"), **management("variants", total=1, initial=0)},
    )

    variant = ProductVariant.objects.get()
    assert (variant.product.name, variant.color, variant.quantity) == ("Cobra Ridge Vent", "", 0)
    assert not SupplierReceipt.objects.exists()


def test_single_color_product_can_start_with_stock(client, manager):
    client.force_login(manager)

    client.post(
        reverse("inventory:product_create"),
        {
            **product_data("Cobra Ridge Vent"),
            **management("variants", total=1, initial=0),
            **new_rows(("", "", "8")),
        },
    )

    assert list(ProductVariant.objects.values_list("color", "quantity")) == [("", 8)]
    assert SupplierReceipt.objects.get().type == SupplierReceipt.Type.OPENING_BALANCE


def test_duplicate_new_colors_are_rejected_and_nothing_is_saved(client, manager):
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_create"),
        {
            **product_data(),
            **management("variants", total=2, initial=0),
            **new_rows(("Charcoal", "", "5"), ("Charcoal", "", "3")),
        },
    )

    assert response.status_code == 200
    assert "Please correct the duplicate data for color" in response.content.decode()
    assert not Product.objects.exists()
    assert not SupplierReceipt.objects.exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [("variants-0-quantity", "-4"), ("variants-0-quantity", "2.5"), ("variants-0-swatch", "red")],
)
def test_bad_new_color_input_is_shown_inline_and_nothing_is_saved(client, manager, field, value):
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_create"),
        {
            **product_data(),
            **management("variants", total=1, initial=0),
            **new_rows(("Charcoal", "#3a3a3a", "5")),
            field: value,
        },
    )

    assert response.status_code == 200
    assert 'class="text-sm text-error"' in response.content.decode()
    assert not Product.objects.exists()


def test_duplicate_product_name_is_rejected(client, manager):
    ProductFactory(name="Timberline HDZ")
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_create"),
        {**product_data("Timberline HDZ"), **management("variants", total=1, initial=0)},
    )

    assert response.status_code == 200
    assert "already exists" in response.content.decode()
    assert Product.objects.count() == 1


def test_new_product_form_has_no_active_box(client, manager):
    client.force_login(manager)

    html = client.get(reverse("inventory:product_create")).content.decode()

    assert 'name="is_active"' not in html
    assert 'name="variants-0-quantity"' in html


# ----- Editing -----


def test_editing_a_product_never_changes_an_existing_colors_stock(client, manager):
    product = ProductFactory(name="Timberline HDZ", price=Decimal("42.50"))
    charcoal = ProductVariantFactory(product=product, color="Charcoal", quantity=30)
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_edit", args=[product.pk]),
        {
            "name": "Timberline HDZ Shingles",
            "unit": "bundle",
            "price": "42.50",
            "low_stock_threshold": "10",
            "is_active": "on",
            **management("variants", total=1, initial=1),
            "variants-0-id": str(charcoal.pk),
            "variants-0-product": str(product.pk),
            "variants-0-color": "Charcoal Black",
            "variants-0-swatch": "#3a3a3a",
            "variants-0-is_active": "on",
            "variants-0-quantity": "999",  # forged: the edit form has no such field
        },
    )

    assert response.status_code == 302
    product.refresh_from_db()
    charcoal.refresh_from_db()
    assert product.name == "Timberline HDZ Shingles"
    assert charcoal.color == "Charcoal Black"
    assert charcoal.quantity == 30
    assert not SupplierReceipt.objects.exists()


def test_edit_page_has_quantity_only_on_new_rows(client, manager):
    product = ProductFactory()
    ProductVariantFactory(product=product, color="Charcoal", quantity=30)
    client.force_login(manager)

    html = client.get(reverse("inventory:product_edit", args=[product.pk])).content.decode()

    assert 'name="variants-0-quantity"' not in html  # existing color
    assert 'name="variants-1-quantity"' in html  # blank new row
    assert 'name="variants-0-is_active"' in html


def test_swatch_is_picked_by_name_from_the_preset_palette(client, manager):
    product = ProductFactory()
    ProductVariantFactory(product=product, color="Charcoal", swatch="#3A3A3A")  # preset, any case
    ProductVariantFactory(product=product, color="Sunset", swatch="#123456")  # outside palette
    client.force_login(manager)

    response = client.get(reverse("inventory:product_edit", args=[product.pk]))
    html = response.content.decode()

    assert '<option value="#7d6e5d">Weathered Wood</option>' in html
    assert '<option value="#3a3a3a" selected>Charcoal</option>' in html
    assert '<option value="#123456" selected>Custom (#123456)</option>' in html
    assert html.count("Custom (") == 1  # only on the row that has one


def test_typing_a_preset_name_picks_its_swatch(client, manager):
    """The same name gets the same swatch on every product."""
    client.force_login(manager)

    for name in ["Timberline HDZ", "Royal Sovereign"]:
        client.post(
            reverse("inventory:product_create"),
            {
                **product_data(name),
                **management("variants", total=2, initial=0),
                **new_rows((" weathered wood ", "", "5"), ("Sunset", "", "")),
            },
        )

    swatches = {(v.product.name, v.color): v.swatch for v in ProductVariant.objects.all()}
    assert swatches[("Timberline HDZ", "weathered wood")] == SWATCHES["Weathered Wood"]
    assert swatches[("Royal Sovereign", "weathered wood")] == SWATCHES["Weathered Wood"]
    assert swatches[("Timberline HDZ", "Sunset")] == ""  # no preset by that name


def test_a_picked_swatch_wins_over_the_name(client, manager):
    client.force_login(manager)

    client.post(
        reverse("inventory:product_create"),
        {
            **product_data(),
            **management("variants", total=1, initial=0),
            **new_rows(("Weathered Wood", SWATCHES["Driftwood"], "")),
        },
    )

    assert ProductVariant.objects.get().swatch == SWATCHES["Driftwood"]


def test_untouched_swatches_dont_count_as_edits(client, manager):
    """Saved swatches in uppercase, outside the palette, or blank all survive an unchanged save."""
    product = ProductFactory()
    plain = ProductVariantFactory(product=product, color="", swatch="")
    upper = ProductVariantFactory(product=product, color="Charcoal", swatch="#3A3A3A")
    custom = ProductVariantFactory(product=product, color="Sunset", swatch="#123456")
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_edit", args=[product.pk]),
        {
            **product_data(product.name, is_active="on"),
            **management("variants", total=4, initial=3),
            **saved_rows(plain, upper, custom),
            "variants-1-swatch": "#3a3a3a",  # browsers send the option's value
            **new_rows(("", "", ""), start=3),
        },
    )

    assert response.status_code == 302
    assert sorted(product.variants.values_list("color", "swatch")) == [
        ("", ""),
        ("Charcoal", "#3A3A3A"),
        ("Sunset", "#123456"),
    ]


def test_picked_swatch_is_saved(client, manager):
    product = ProductFactory()
    charcoal = ProductVariantFactory(product=product, color="Charcoal", swatch="#3a3a3a")
    client.force_login(manager)

    client.post(
        reverse("inventory:product_edit", args=[product.pk]),
        {
            **product_data(product.name, is_active="on"),
            **management("variants", total=1, initial=1),
            **saved_rows(charcoal),
            "variants-0-swatch": SWATCHES["Onyx Black"],
        },
    )

    charcoal.refresh_from_db()
    assert charcoal.swatch == SWATCHES["Onyx Black"]


def test_a_swatch_outside_the_palette_is_rejected(client, manager):
    client.force_login(manager)

    response = client.post(
        reverse("inventory:product_create"),
        {
            **product_data(),
            **management("variants", total=1, initial=0),
            **new_rows(("Sunset", "#123456", "")),
        },
    )

    assert response.status_code == 200
    assert "Select a valid choice" in response.content.decode()
    assert not Product.objects.exists()


def test_edit_can_add_a_color_with_starting_stock(client, manager):
    product = ProductFactory()
    charcoal = ProductVariantFactory(product=product, color="Charcoal", quantity=30)
    client.force_login(manager)

    edit_post(client, product, [charcoal], extra=[("Hickory", SWATCHES["Hickory"], "12")])

    assert dict(product.variants.values_list("color", "quantity")) == {
        "Charcoal": 30,
        "Hickory": 12,
    }
    receipt = SupplierReceipt.objects.get()
    assert receipt.type == SupplierReceipt.Type.OPENING_BALANCE
    assert list(receipt.lines.values_list("variant__color", "quantity")) == [("Hickory", 12)]


def test_edit_rejects_a_new_color_that_already_exists(client, manager):
    product = ProductFactory()
    charcoal = ProductVariantFactory(product=product, color="Charcoal", quantity=30)
    client.force_login(manager)

    response = edit_post(client, product, [charcoal], extra=[("Charcoal", "", "5")])

    assert response.status_code == 200
    assert "This product already has a color by that name." in response.content.decode()
    assert product.variants.count() == 1
    assert not SupplierReceipt.objects.exists()


# ----- Archiving -----


def test_archiving_a_product_with_stock_warns_and_hides_it(client, manager):
    product = ProductFactory(name="Timberline HDZ")
    charcoal = ProductVariantFactory(product=product, color="Charcoal", quantity=30)
    client.force_login(manager)

    response = edit_post(client, product, [charcoal], is_active=False)

    product.refresh_from_db()
    charcoal.refresh_from_db()
    assert not product.is_active
    assert charcoal.quantity == 30  # archiving doesn't touch stock
    assert any("archived with 30 still on hand" in m for m in messages_of(response))
    assert listed(client) == []
    assert listed(client, archived="1") == ["Timberline HDZ — Charcoal"]
    html = client.get(reverse("inventory:list"), {"archived": "1"}).content.decode()
    assert 'data-testid="archived-badge"' in html


def test_archiving_a_color_with_stock_warns_and_hides_it(client, manager):
    product = ProductFactory()
    charcoal = ProductVariantFactory(product=product, color="Charcoal", quantity=30)
    hickory = ProductVariantFactory(product=product, color="Hickory", quantity=4)
    client.force_login(manager)

    response = edit_post(client, product, [charcoal, hickory], inactive=[hickory])

    hickory.refresh_from_db()
    assert not hickory.is_active
    assert hickory.quantity == 4
    assert any("Hickory was archived with 4 still on hand" in m for m in messages_of(response))
    assert listed(client) == [str(charcoal)]
    assert listed(client, archived="1") == [str(charcoal), str(hickory)]


def test_archiving_with_no_stock_gives_no_warning(client, manager):
    product = ProductFactory()
    empty = ProductVariantFactory(product=product, color="Charcoal", quantity=0)
    client.force_login(manager)

    response = edit_post(client, product, [empty], inactive=[empty])

    assert not [m for m in messages_of(response) if "archived" in m]


def test_unarchiving_restores_product_and_color_to_the_list(client, manager):
    product = ProductFactory(name="Timberline HDZ", is_active=False)
    hickory = ProductVariantFactory(product=product, color="Hickory", is_active=False)
    client.force_login(manager)

    edit_post(client, product, [hickory])  # Active ticked on both

    product.refresh_from_db()
    hickory.refresh_from_db()
    assert product.is_active and hickory.is_active
    assert listed(client) == ["Timberline HDZ — Hickory"]


# ----- Add color (HTMX) -----


def test_add_color_returns_a_new_row_and_bumps_total_forms(client, manager):
    client.force_login(manager)

    response = client.get(reverse("inventory:product_color_row"), {"variants-TOTAL_FORMS": "3"})
    html = response.content.decode()

    assert response.status_code == 200
    assert 'name="variants-3-color"' in html
    assert 'name="variants-3-quantity"' in html
    assert 'name="variants-3-is_active"' not in html
    assert 'name="variants-TOTAL_FORMS" value="4"' in html and 'hx-swap-oob="true"' in html


# ----- Permissions -----


def product_urls():
    return [
        reverse("inventory:product_create"),
        reverse("inventory:product_color_row"),
        reverse("inventory:product_edit", args=[ProductVariantFactory().product_id]),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_get_403_on_product_urls(client, role):
    client.force_login(UserFactory(role=role))

    for url in product_urls():
        assert client.get(url).status_code == 403
        assert client.post(url, product_data()).status_code == 403
    assert Product.objects.count() == 1  # only the fixture's


@pytest.mark.django_db
def test_anonymous_users_are_sent_to_login_from_product_urls(client):
    for url in product_urls():
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith(reverse("login"))


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_see_no_product_controls_on_the_list(client, role):
    ProductVariantFactory()
    client.force_login(UserFactory(role=role))

    html = client.get(reverse("inventory:list"), {"archived": "1"}).content.decode()

    assert "New product" not in html
    assert 'data-testid="archived-toggle"' not in html
    assert "/edit/" not in html


def test_manager_sees_product_controls_on_the_list(client, manager):
    variant = ProductVariantFactory()
    client.force_login(manager)

    html = client.get(reverse("inventory:list")).content.decode()

    assert reverse("inventory:product_create") in html
    assert 'data-testid="archived-toggle"' in html
    assert reverse("inventory:product_edit", args=[variant.product_id]) in html
