from datetime import date

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from inventory.models import SupplierReceipt
from inventory.services import create_receipt
from inventory.tests.factories import ProductVariantFactory


@pytest.fixture
def api(manager):
    client = APIClient()
    client.force_authenticate(manager)
    return client


def detail_url(receipt):
    return reverse("api:receipt-detail", args=[receipt.pk])


@pytest.mark.django_db
def test_creating_a_receipt_adds_stock_and_warns_on_negative_lines(api, manager):
    shingles = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=20)
    vents = ProductVariantFactory(product__name="Ridge Vent", color="Black", quantity=4)

    response = api.post(
        reverse("api:receipt-list"),
        {
            "date": "2026-11-20",
            "type": SupplierReceipt.Type.STOCK_COUNT,
            "supplier": "ABC Supply",
            "reference": "INV-77",
            "lines": [
                {"variant": shingles.pk, "quantity": 12},
                {"variant": vents.pk, "quantity": -1},
            ],
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    shingles.refresh_from_db()
    vents.refresh_from_db()
    assert (shingles.quantity, vents.quantity) == (32, 3)
    assert response.data["warnings"] == ["Ridge Vent — Black: this line removes 1 from stock."]
    receipt = SupplierReceipt.objects.get(pk=response.data["id"])
    assert (receipt.date, receipt.received_by, receipt.reference) == (
        date(2026, 11, 20),
        manager,
        "INV-77",
    )


@pytest.mark.django_db
def test_receipt_create_rejects_duplicates_and_saves_nothing(api):
    shingles = ProductVariantFactory(quantity=20)
    line = {"variant": shingles.pk, "quantity": 3}

    response = api.post(
        reverse("api:receipt-list"), {"type": "delivery", "lines": [line, line]}, format="json"
    )

    assert response.status_code == 400
    assert "listed more than once" in response.data["non_field_errors"][0]
    assert not SupplierReceipt.objects.exists()
    shingles.refresh_from_db()
    assert shingles.quantity == 20


@pytest.mark.django_db
def test_opening_balances_only_come_from_product_setup_and_keep_their_type(api, manager):
    variant = ProductVariantFactory()
    line = {"variant": variant.pk, "quantity": 3}
    opening = SupplierReceipt.Type.OPENING_BALANCE

    created = api.post(
        reverse("api:receipt-list"), {"type": opening, "lines": [line]}, format="json"
    )
    assert created.status_code == 400
    assert "type" in created.data

    receipt = create_receipt(received_by=manager, type=opening, lines=[(variant, 3)]).receipt
    changed = api.patch(detail_url(receipt), {"type": "delivery"}, format="json")
    assert changed.status_code == 400
    kept = api.patch(detail_url(receipt), {"type": opening, "notes": "Counted"}, format="json")
    assert kept.status_code == 200
    receipt.refresh_from_db()
    assert (receipt.type, receipt.notes) == (opening, "Counted")


@pytest.mark.django_db
def test_updating_a_receipt_moves_stock_by_the_difference_and_logs_the_edit(api, manager):
    shingles = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=20)
    vents = ProductVariantFactory(product__name="Ridge Vent", color="Black", quantity=4)
    drip_edge = ProductVariantFactory(product__name="Drip Edge", color="White", quantity=3)
    receipt = create_receipt(
        received_by=manager,
        supplier="ABC Supply",
        date=date(2026, 11, 2),
        lines=[(shingles, 10), (vents, 4)],
    ).receipt  # stock now: shingles 30, vents 8, drip edge 3

    response = api.put(
        detail_url(receipt),
        {
            "date": "2026-11-02",
            "type": SupplierReceipt.Type.DELIVERY,
            "supplier": "Beacon",
            "reference": "",
            "notes": "",
            "lines": [
                {"variant": shingles.pk, "quantity": 7},  # changed: 10 → 7
                {"variant": drip_edge.pk, "quantity": 6},  # added
            ],  # vents removed
        },
        format="json",
    )

    assert response.status_code == 200, response.data
    for variant in (shingles, vents, drip_edge):
        variant.refresh_from_db()
    assert (shingles.quantity, vents.quantity, drip_edge.quantity) == (27, 4, 9)
    assert response.data["warnings"] == [
        "Shingles — Charcoal: this edit removes 3 from stock.",
        "Ridge Vent — Black: this edit removes 4 from stock.",
    ]
    assert response.data["edits"][0]["changes"][0] == "Supplier: ABC Supply → Beacon"
    edit = receipt.edits.get()
    assert edit.edited_by == manager
    assert edit.changes == [
        "Supplier: ABC Supply → Beacon",
        "Shingles — Charcoal: +10 → +7",
        "Added Drip Edge — White: +6",
        "Removed Ridge Vent — Black (was +4)",
    ]
