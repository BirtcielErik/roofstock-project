from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.tests.factories import UserFactory
from inventory.models import ProductVariant, SupplierReceipt, SupplierReceiptLine
from inventory.services import create_receipt, update_receipt
from inventory.tests.factories import ProductVariantFactory


def test_lines_move_stock_and_receipt_is_saved_with_its_lines(manager):
    charcoal = ProductVariantFactory(quantity=10)
    pewter = ProductVariantFactory(quantity=10)

    result = create_receipt(
        received_by=manager,
        type=SupplierReceipt.Type.STOCK_COUNT,
        supplier="ABC Supply",
        reference="INV-1042",
        notes="Recount after storm",
        date=date(2026, 6, 1),
        lines=[(charcoal, 25), (pewter, -4)],
    )

    charcoal.refresh_from_db()
    pewter.refresh_from_db()
    assert (charcoal.quantity, pewter.quantity) == (35, 6)

    receipt = SupplierReceipt.objects.get()
    assert result.receipt == receipt
    assert receipt.date == date(2026, 6, 1)
    assert (receipt.type, receipt.supplier, receipt.reference, receipt.notes) == (
        "stock_count",
        "ABC Supply",
        "INV-1042",
        "Recount after storm",
    )
    assert receipt.received_by == manager
    assert sorted(receipt.lines.values_list("variant_id", "quantity")) == sorted(
        [(charcoal.pk, 25), (pewter.pk, -4)]
    )


def test_negative_lines_are_saved_with_one_warning_each(manager):
    charcoal = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=10)
    pewter = ProductVariantFactory(quantity=10)
    vent = ProductVariantFactory(product__name="Ridge Vent", color="", quantity=1)

    result = create_receipt(received_by=manager, lines=[(charcoal, -4), (pewter, 6), (vent, -3)])

    assert result.warnings == [
        "Shingles — Charcoal: this line removes 4 from stock.",
        "Ridge Vent: this line removes 3 from stock.",
    ]
    vent.refresh_from_db()
    assert vent.quantity == -2  # negative stock is allowed
    assert result.receipt.lines.count() == 3


def test_positive_only_receipt_has_no_warnings(manager):
    result = create_receipt(received_by=manager, lines=[(ProductVariantFactory(), 5)])

    assert result.warnings == []


def test_reports_stock_before_and_after_for_each_line(manager):
    charcoal = ProductVariantFactory(quantity=10)
    pewter = ProductVariantFactory(quantity=-2)

    result = create_receipt(received_by=manager, lines=[(charcoal, 25), (pewter, 5)])

    assert [(c.variant, c.before, c.after) for c in result.changes] == [
        (charcoal, 10, 35),
        (pewter, -2, 3),
    ]


def test_increments_from_the_database_not_a_stale_copy(manager):
    variant = ProductVariantFactory(quantity=10)
    stale = ProductVariant.objects.get(pk=variant.pk)
    ProductVariant.objects.filter(pk=variant.pk).update(quantity=50)  # someone else's save

    create_receipt(received_by=manager, lines=[(stale, 5)])

    variant.refresh_from_db()
    assert variant.quantity == 55


def test_date_defaults_to_today_and_type_to_delivery(manager):
    result = create_receipt(received_by=manager, lines=[(ProductVariantFactory(), 5)])

    assert result.receipt.date == timezone.localdate()
    assert result.receipt.type == SupplierReceipt.Type.DELIVERY


def test_archived_colors_can_be_received(manager):
    archived = ProductVariantFactory(quantity=0, is_active=False)

    create_receipt(received_by=manager, lines=[(archived, 4)])

    archived.refresh_from_db()
    assert archived.quantity == 4


# ----- Editing -----


@pytest.fixture
def shingles():
    return ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=10)


@pytest.fixture
def vent():
    return ProductVariantFactory(product__name="Ridge Vent", color="", quantity=10)


def test_edit_moves_stock_by_the_difference_only(manager, shingles, vent):
    drip = ProductVariantFactory(product__name="Drip Edge", color="", quantity=10)
    receipt = create_receipt(received_by=manager, lines=[(shingles, 5), (vent, 4)]).receipt
    # Now 15 / 14 / 10. Fix: shingles 5 → 3, vent removed, drip added.

    update_receipt(receipt, edited_by=manager, lines=[(shingles, 3), (drip, 6)])

    for v in (shingles, vent, drip):
        v.refresh_from_db()
    assert (shingles.quantity, vent.quantity, drip.quantity) == (13, 10, 16)
    assert sorted(receipt.lines.values_list("variant_id", "quantity")) == sorted(
        [(shingles.pk, 3), (drip.pk, 6)]
    )


def test_edit_updates_header_and_logs_what_changed(manager, shingles, vent):
    other = UserFactory(role="manager")
    receipt = create_receipt(
        received_by=manager, supplier="ABC Supply", lines=[(shingles, 5), (vent, 4)]
    ).receipt

    update_receipt(
        receipt,
        edited_by=other,
        lines=[(shingles, 3)],
        supplier="Beacon Roofing Supply",
        type=SupplierReceipt.Type.STOCK_COUNT,
        reference="",
        notes="",
        date=receipt.date,
    )

    receipt.refresh_from_db()
    assert (receipt.supplier, receipt.type) == ("Beacon Roofing Supply", "stock_count")
    assert receipt.received_by == manager  # the original receiver is kept
    edit = receipt.edits.get()
    assert edit.edited_by == other
    assert edit.changes == [
        "Type: Delivery → Stock count adjustment",
        "Supplier: ABC Supply → Beacon Roofing Supply",
        "Shingles — Charcoal: +5 → +3",
        "Removed Ridge Vent (was +4)",
    ]


def test_edit_reports_stock_changes_and_warns_when_stock_is_removed(manager, shingles, vent):
    receipt = create_receipt(received_by=manager, lines=[(shingles, 5), (vent, 4)]).receipt

    result = update_receipt(receipt, edited_by=manager, lines=[(shingles, 8)])

    assert [(c.variant, c.before, c.after) for c in result.changes] == [
        (shingles, 15, 18),
        (vent, 14, 10),
    ]
    assert result.warnings == ["Ridge Vent: this edit removes 4 from stock."]


def test_saving_an_unchanged_receipt_changes_and_logs_nothing(manager, shingles):
    receipt = create_receipt(received_by=manager, supplier="ABC", lines=[(shingles, 5)]).receipt

    result = update_receipt(receipt, edited_by=manager, lines=[(shingles, 5)], supplier="ABC")

    assert result.changes == [] and result.warnings == []
    assert not receipt.edits.exists()
    shingles.refresh_from_db()
    assert shingles.quantity == 15


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(lambda v: [], id="no lines"),
        pytest.param(lambda v: [(v, 0)], id="zero qty"),
        pytest.param(lambda v: [(v, 2), (v, 3)], id="duplicate"),
    ],
)
def test_bad_edit_is_rejected_and_nothing_changes(manager, shingles, lines):
    receipt = create_receipt(received_by=manager, supplier="ABC", lines=[(shingles, 5)]).receipt

    with pytest.raises(ValidationError):
        update_receipt(receipt, edited_by=manager, lines=lines(shingles), supplier="New")

    receipt.refresh_from_db()
    shingles.refresh_from_db()
    assert (receipt.supplier, shingles.quantity) == ("ABC", 15)
    assert list(receipt.lines.values_list("quantity", flat=True)) == [5]
    assert not receipt.edits.exists()


def test_stock_still_equals_the_sum_of_lines_after_edits(manager, shingles, vent):
    receipt = create_receipt(received_by=manager, lines=[(shingles, 5), (vent, 4)]).receipt
    update_receipt(receipt, edited_by=manager, lines=[(vent, -2)])
    update_receipt(receipt, edited_by=manager, lines=[(vent, 7), (shingles, 1)])

    for v in (shingles, vent):
        v.refresh_from_db()
    # Started at 10 each with no receipts behind them.
    assert shingles.quantity == 10 + 1
    assert vent.quantity == 10 + 7


def unsaved_color(a, b):
    """A good first line, then a variant that can't be saved: fails after stock has moved."""
    return [(a, 5), (ProductVariant(product=b.product, color="Never saved"), 3)]


@pytest.mark.parametrize(
    ("make_lines", "error", "message"),
    [
        pytest.param(lambda a, b: [], ValidationError, "at least one line", id="no lines"),
        pytest.param(lambda a, b: [(a, 5), (b, 0)], ValidationError, "zero", id="zero qty"),
        pytest.param(
            lambda a, b: [(a, 5), (b, 2.5)], ValidationError, "whole number", id="fractional qty"
        ),
        pytest.param(
            lambda a, b: [(a, 5), (b, 3), (a, 2)], ValidationError, "more than once", id="duplicate"
        ),
        pytest.param(unsaved_color, ValueError, "unsaved", id="failure mid-save"),
    ],
)
def test_bad_input_is_rejected_and_nothing_is_saved(manager, make_lines, error, message):
    charcoal = ProductVariantFactory(quantity=10)
    pewter = ProductVariantFactory(quantity=10)

    with pytest.raises(error, match=message):
        create_receipt(received_by=manager, lines=make_lines(charcoal, pewter))

    charcoal.refresh_from_db()
    pewter.refresh_from_db()
    assert (charcoal.quantity, pewter.quantity) == (10, 10)
    assert not SupplierReceipt.objects.exists()
    assert not SupplierReceiptLine.objects.exists()
