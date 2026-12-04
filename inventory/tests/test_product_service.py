import pytest
from django.core.exceptions import ValidationError

from inventory.models import ProductVariant, SupplierReceipt
from inventory.services import NewColor, add_colors
from inventory.tests.factories import ProductFactory


def test_new_colors_with_starting_stock_get_one_opening_balance_receipt(manager):
    product = ProductFactory(name="Timberline HDZ")

    result = add_colors(
        product,
        added_by=manager,
        colors=[
            NewColor("Charcoal", "#3a3a3a", 40),
            NewColor("Barkwood", "#5b4434", 0),
            NewColor("Pewter Gray", "#8a8d8f", 12),
        ],
    )

    stock = dict(product.variants.values_list("color", "quantity"))
    assert stock == {"Charcoal": 40, "Barkwood": 0, "Pewter Gray": 12}

    receipt = SupplierReceipt.objects.get()
    assert result.receipt == receipt
    assert receipt.type == SupplierReceipt.Type.OPENING_BALANCE
    assert receipt.received_by == manager
    assert sorted(receipt.lines.values_list("variant__color", "quantity")) == [
        ("Charcoal", 40),
        ("Pewter Gray", 12),
    ]


def test_colors_without_starting_stock_create_no_receipt(manager):
    product = ProductFactory()

    result = add_colors(product, added_by=manager, colors=[NewColor("Charcoal"), NewColor("Tan")])

    assert result is None
    assert sorted(product.variants.values_list("color", "quantity")) == [
        ("Charcoal", 0),
        ("Tan", 0),
    ]
    assert not SupplierReceipt.objects.exists()


def test_a_bad_starting_quantity_rolls_back_the_new_colors(manager):
    product = ProductFactory()

    with pytest.raises(ValidationError):
        add_colors(product, added_by=manager, colors=[NewColor("Charcoal", quantity=2.5)])

    assert not ProductVariant.objects.exists()
    assert not SupplierReceipt.objects.exists()
