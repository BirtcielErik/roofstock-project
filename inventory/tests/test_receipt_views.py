import re
from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.tests.factories import UserFactory
from inventory.models import SupplierReceipt
from inventory.services import create_receipt
from inventory.tests.factories import ProductVariantFactory

NEW = reverse("inventory:receipt_create")
LIST = reverse("inventory:receipt_list")
ADD_LINE = reverse("inventory:receipt_line")


def form_data(*lines, total_forms=None, **header):
    """POST data for the receipt form. ``lines`` are ``(variant_pk, qty)``; None skips a row."""
    data = {
        "date": "2026-06-01",
        "type": "delivery",
        "supplier": "ABC Supply",
        "reference": "INV-1042",
        "notes": "",
        "lines-TOTAL_FORMS": str(total_forms if total_forms is not None else len(lines)),
        "lines-INITIAL_FORMS": "0",
        "lines-MIN_NUM_FORMS": "0",
        "lines-MAX_NUM_FORMS": "100",
        **header,
    }
    for i, line in enumerate(lines):
        if line is None:
            continue  # a row removed in the browser
        variant_pk, quantity = line
        data[f"lines-{i}-variant"] = "" if variant_pk is None else str(variant_pk)
        data[f"lines-{i}-quantity"] = str(quantity)
    return data


@pytest.fixture
def receipt(manager):
    variant = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=10)
    return create_receipt(received_by=manager, supplier="ABC Supply", lines=[(variant, 5)]).receipt


# ----- Access -----


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_get_403_on_every_receipt_url(client, receipt, role):
    client.force_login(UserFactory(role=role))
    detail = reverse("inventory:receipt_detail", args=[receipt.pk])

    for url in (LIST, NEW, ADD_LINE, detail):
        assert client.get(url).status_code == 403, url
    variant = receipt.lines.get().variant
    assert client.post(NEW, form_data((variant.pk, 5))).status_code == 403
    assert SupplierReceipt.objects.count() == 1


def test_anonymous_users_are_sent_to_login(client, receipt):
    for url in (LIST, NEW, reverse("inventory:receipt_detail", args=[receipt.pk])):
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith(reverse("login"))


def test_manager_navbar_links_to_receipts(client, manager):
    client.force_login(manager)

    html = client.get(LIST).content.decode()

    assert f'href="{LIST}"' in html


# ----- Create -----


def test_form_page_shows_header_fields_one_line_and_sign_help(client, manager):
    client.force_login(manager)

    response = client.get(NEW)
    html = response.content.decode()

    assert response.status_code == 200
    for name in ("date", "type", "supplier", "reference", "notes"):
        assert f'name="{name}"' in html
    assert 'name="lines-0-variant"' in html
    assert 'name="lines-1-variant"' not in html
    assert "positive</strong> quantity <strong>adds</strong> stock" in html
    assert 'hx-get="' + ADD_LINE in html


def test_opening_balance_is_not_offered_on_the_form(client, manager):
    client.force_login(manager)
    variant = ProductVariantFactory()

    html = client.get(NEW).content.decode()
    response = client.post(NEW, form_data((variant.pk, 5), type="opening_balance"))

    assert 'value="delivery"' in html and 'value="stock_count"' in html
    assert 'value="opening_balance"' not in html
    assert response.status_code == 200
    assert not SupplierReceipt.objects.exists()


def test_saving_updates_stock_and_shows_before_and_after_once(client, manager):
    client.force_login(manager)
    charcoal = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=10)
    vent = ProductVariantFactory(product__name="Ridge Vent", color="", quantity=-2)

    response = client.post(
        NEW, form_data((charcoal.pk, 25), (vent.pk, 6), type="stock_count"), follow=True
    )

    receipt = SupplierReceipt.objects.get()
    assert response.redirect_chain[-1][0] == reverse("inventory:receipt_detail", args=[receipt.pk])
    assert (receipt.type, receipt.supplier, receipt.reference, receipt.date) == (
        "stock_count",
        "ABC Supply",
        "INV-1042",
        date(2026, 6, 1),
    )
    assert receipt.received_by == manager
    charcoal.refresh_from_db()
    vent.refresh_from_db()
    assert (charcoal.quantity, vent.quantity) == (35, 4)

    html = response.content.decode()
    assert f"Receipt #{receipt.pk} saved" in html
    changes = [c.split() for c in _cells(html, 'data-testid="stock-change"')]
    assert changes == [["10", "→", "35"], ["-2", "→", "4"]]

    # The confirmation is shown once; a reload is a plain detail page.
    again = client.get(reverse("inventory:receipt_detail", args=[receipt.pk])).content.decode()
    assert 'data-testid="stock-change"' not in again


def test_negative_lines_save_with_a_warning(client, manager):
    client.force_login(manager)
    variant = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=3)

    response = client.post(NEW, form_data((variant.pk, -5)), follow=True)

    variant.refresh_from_db()
    assert variant.quantity == -2
    assert "alert-warning" in response.content.decode()
    assert "Shingles — Charcoal: this line removes 5 from stock." in response.content.decode()


def test_rows_removed_in_the_browser_leave_gaps_that_are_ignored(client, manager):
    client.force_login(manager)
    a, b = ProductVariantFactory(quantity=0), ProductVariantFactory(quantity=0)

    client.post(NEW, form_data((a.pk, 1), None, (b.pk, 2)))

    receipt = SupplierReceipt.objects.get()
    assert sorted(receipt.lines.values_list("variant_id", "quantity")) == [(a.pk, 1), (b.pk, 2)]


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        pytest.param(lambda v: [(v.pk, 0)], "Quantity can&#x27;t be zero.", id="zero"),
        pytest.param(lambda v: [(v.pk, "2.5")], "Enter a whole number.", id="fractional"),
        pytest.param(lambda v: [(v.pk, "")], "Enter a quantity.", id="missing qty"),
        pytest.param(lambda v: [(None, 5)], "Choose a product.", id="missing product"),
        pytest.param(lambda v: [(999999, 5)], "Choose a product from the list.", id="bad product"),
        pytest.param(
            lambda v: [(v.pk, 5), (v.pk, 2)],
            "This color is already on another line.",
            id="duplicate",
        ),
        pytest.param(lambda v: [("", "")], "Add at least one line.", id="no lines"),
    ],
)
def test_bad_lines_show_inline_errors_and_save_nothing(client, manager, lines, message):
    client.force_login(manager)
    variant = ProductVariantFactory(quantity=10)

    response = client.post(NEW, form_data(*lines(variant)))

    assert response.status_code == 200
    assert message in response.content.decode()
    assert not SupplierReceipt.objects.exists()
    variant.refresh_from_db()
    assert variant.quantity == 10


def test_rerendered_form_keeps_picked_color_and_entered_values(client, manager):
    client.force_login(manager)
    variant = ProductVariantFactory(product__name="Timberline HDZ", color="Barkwood", quantity=7)
    other = ProductVariantFactory()

    html = client.post(
        NEW, form_data((variant.pk, 12), (other.pk, 0), supplier="Beacon")
    ).content.decode()

    assert "Timberline HDZ" in html and "Barkwood" in html
    assert f'value="{variant.pk}"' in html
    assert 'value="12"' in html
    assert 'value="Beacon"' in html


def test_rerendered_form_does_not_bring_back_removed_rows(client, manager):
    client.force_login(manager)
    a, b = ProductVariantFactory(), ProductVariantFactory()

    html = client.post(NEW, form_data((a.pk, 5), None, (b.pk, 0))).content.decode()

    assert html.count("data-line-row") == 2
    assert 'name="lines-0-variant"' in html and 'name="lines-2-variant"' in html
    assert 'name="lines-1-variant"' not in html


def test_rerendered_form_keeps_one_blank_row_when_no_lines_were_filled(client, manager):
    client.force_login(manager)

    html = client.post(NEW, form_data(("", ""), ("", ""))).content.decode()

    assert html.count("data-line-row") == 1


# ----- Add line -----


def test_add_line_returns_the_next_row_and_bumps_the_form_count(client, manager):
    client.force_login(manager)

    html = client.get(ADD_LINE, {"lines-TOTAL_FORMS": "3"}).content.decode()

    assert "data-line-row" in html
    assert 'name="lines-3-variant"' in html and 'name="lines-3-quantity"' in html
    assert 'id="id_lines-TOTAL_FORMS"' in html and 'value="4"' in html
    assert 'hx-swap-oob="true"' in html


def test_add_line_tolerates_a_missing_count(client, manager):
    client.force_login(manager)

    html = client.get(ADD_LINE, {"lines-TOTAL_FORMS": "nope"}).content.decode()

    assert 'name="lines-0-variant"' in html


# ----- List and detail -----


def test_list_shows_receipts_newest_first_with_totals(client, manager):
    client.force_login(manager)
    shingles = ProductVariantFactory(product__price=Decimal("42.50"))
    vent = ProductVariantFactory(product__price=Decimal("16.50"))
    old = create_receipt(
        received_by=manager, date=date(2026, 1, 5), supplier="Beacon", lines=[(vent, 4)]
    )
    new = create_receipt(
        received_by=manager,
        date=date(2026, 3, 9),
        supplier="ABC Supply",
        reference="INV-77",
        lines=[(shingles, 10), (vent, -1)],
    )

    response = client.get(LIST)
    html = response.content.decode()

    assert [r.pk for r in response.context["page"]] == [new.receipt.pk, old.receipt.pk]
    assert "ABC Supply" in html and "INV-77" in html and "Beacon" in html
    assert "$408.50" in html  # 10 × 42.50 − 1 × 16.50
    assert "$66.00" in html


def test_list_is_paginated_25_per_page(client, manager):
    client.force_login(manager)
    variant = ProductVariantFactory()
    for _ in range(27):
        create_receipt(received_by=manager, lines=[(variant, 1)])

    first = client.get(LIST)
    second = client.get(LIST, {"page": 2})

    assert len(first.context["page"].object_list) == 25
    assert len(second.context["page"].object_list) == 2


def test_detail_shows_header_lines_and_prices(client, manager):
    client.force_login(manager)
    shingles = ProductVariantFactory(
        product__name="Timberline HDZ", product__price=Decimal("42.50"), color="Hickory"
    )
    shingles.is_active = False
    shingles.save()
    result = create_receipt(
        received_by=manager,
        supplier="ABC Supply",
        reference="INV-9",
        notes="Short one bundle",
        lines=[(shingles, -2)],
    )

    html = client.get(
        reverse("inventory:receipt_detail", args=[result.receipt.pk])
    ).content.decode()

    assert "ABC Supply" in html and "INV-9" in html and "Short one bundle" in html
    assert "Timberline HDZ" in html and "Hickory" in html
    assert 'data-testid="archived-badge"' in html
    assert "$42.50" in html and "-$85.00" in html


def test_receipts_cannot_be_deleted(client, manager, receipt):
    client.force_login(manager)
    url = reverse("inventory:receipt_detail", args=[receipt.pk])

    html = client.get(url).content.decode()

    assert ">Delete<" not in html
    for method in (client.post, client.put, client.patch, client.delete):
        assert method(url).status_code == 405
    assert SupplierReceipt.objects.filter(pk=receipt.pk).exists()


# ----- Edit -----


def edit_url(receipt):
    return reverse("inventory:receipt_edit", args=[receipt.pk])


def test_detail_links_to_edit_and_shows_no_history_yet(client, manager, receipt):
    client.force_login(manager)

    html = client.get(reverse("inventory:receipt_detail", args=[receipt.pk])).content.decode()

    assert f'href="{edit_url(receipt)}"' in html
    assert "Not edited since it was entered." in html


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_cannot_edit(client, receipt, role):
    client.force_login(UserFactory(role=role))
    variant = receipt.lines.get().variant

    assert client.get(edit_url(receipt)).status_code == 403
    assert client.post(edit_url(receipt), form_data((variant.pk, 99))).status_code == 403
    assert receipt.lines.get().quantity == 5


def test_edit_page_starts_filled_in_from_the_receipt(client, manager, receipt):
    client.force_login(manager)
    variant = receipt.lines.get().variant

    html = client.get(edit_url(receipt)).content.decode()

    assert html.count("data-line-row") == 1  # the saved line, no extra blank row
    assert f'name="lines-0-variant" value="{variant.pk}"' in html
    assert 'name="lines-0-quantity" value="5"' in html
    assert "Shingles" in html and "Charcoal" in html
    assert 'value="ABC Supply"' in html
    assert 'data-testid="edit-help"' in html


def test_saving_an_edit_moves_stock_by_the_difference_and_logs_it(client, manager, receipt):
    client.force_login(manager)
    shingles = receipt.lines.get().variant  # 10 + 5 = 15 on hand
    drip = ProductVariantFactory(product__name="Drip Edge", color="", quantity=0)

    response = client.post(
        edit_url(receipt),
        # The saved line is row 0; it's changed to 2, and a new row adds drip edge.
        form_data((shingles.pk, 2), (drip.pk, 4), supplier="Beacon"),
        follow=True,
    )

    shingles.refresh_from_db()
    drip.refresh_from_db()
    assert (shingles.quantity, drip.quantity) == (12, 4)
    assert SupplierReceipt.objects.count() == 1
    html = response.content.decode()
    assert f"Receipt #{receipt.pk} updated" in html
    assert "Shingles — Charcoal: this edit removes 3 from stock." in html
    changes = [c.split() for c in _cells(html, 'data-testid="stock-change"')]
    assert changes == [["15", "→", "12"], ["0", "→", "4"]]
    assert 'data-testid="edit-history"' in html
    assert "Supplier: ABC Supply → Beacon" in html
    assert "Added Drip Edge: +4" in html


def test_removing_a_saved_line_takes_its_stock_back_out(client, manager):
    client.force_login(manager)
    a = ProductVariantFactory(quantity=0)
    b = ProductVariantFactory(quantity=0)
    receipt = create_receipt(received_by=manager, lines=[(a, 3), (b, 7)]).receipt

    # Row 1 (b) was removed in the browser.
    client.post(edit_url(receipt), form_data((a.pk, 3), None, total_forms=2, supplier=""))

    b.refresh_from_db()
    assert b.quantity == 0
    assert list(receipt.lines.values_list("variant_id", flat=True)) == [a.pk]


def test_saving_an_edit_with_no_changes_says_so(client, manager):
    client.force_login(manager)
    variant = ProductVariantFactory(quantity=0)
    receipt = create_receipt(
        received_by=manager,
        date=date(2026, 6, 1),
        supplier="ABC Supply",
        reference="INV-1042",
        lines=[(variant, 3)],
    ).receipt

    html = client.post(edit_url(receipt), form_data((variant.pk, 3)), follow=True).content.decode()

    assert "Nothing changed" in html
    assert not receipt.edits.exists()


def test_bad_edit_shows_errors_and_changes_nothing(client, manager, receipt):
    client.force_login(manager)
    variant = receipt.lines.get().variant

    response = client.post(edit_url(receipt), form_data((variant.pk, 0)))

    assert response.status_code == 200
    assert "Quantity can&#x27;t be zero." in response.content.decode()
    assert receipt.lines.get().quantity == 5
    variant.refresh_from_db()
    assert variant.quantity == 15
    assert not receipt.edits.exists()


def test_opening_balance_keeps_its_type_when_edited(client, manager):
    client.force_login(manager)
    variant = ProductVariantFactory(quantity=0)
    receipt = create_receipt(
        received_by=manager, type=SupplierReceipt.Type.OPENING_BALANCE, lines=[(variant, 3)]
    ).receipt

    html = client.get(edit_url(receipt)).content.decode()
    client.post(edit_url(receipt), form_data((variant.pk, 4), type="opening_balance"))

    assert 'value="opening_balance"' in html and 'value="delivery"' not in html
    receipt.refresh_from_db()
    assert receipt.type == "opening_balance"
    assert receipt.lines.get().quantity == 4


def test_missing_receipt_edit_is_404(client, manager):
    client.force_login(manager)

    assert client.get(reverse("inventory:receipt_edit", args=[999])).status_code == 404


def test_missing_receipt_is_404(client, manager):
    client.force_login(manager)

    assert client.get(reverse("inventory:receipt_detail", args=[999])).status_code == 404


def _cells(html, marker):
    """Text of each element carrying ``marker``, with tags stripped."""
    cells = []
    for match in re.finditer(rf"<td[^>]*{re.escape(marker)}[^>]*>(.*?)</td>", html, re.S):
        cells.append(re.sub(r"<[^>]+>", " ", match.group(1)).strip())
    return cells
