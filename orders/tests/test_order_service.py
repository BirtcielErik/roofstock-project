from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from inventory.models import ProductVariant
from inventory.services import create_receipt
from inventory.tests.factories import ProductVariantFactory
from orders.models import Job, MaterialOrder, MaterialOrderEdit, MaterialOrderLine
from orders.services import create_order, update_order
from orders.tests.factories import JobFactory


def test_sends_take_stock_out_returns_put_it_back_and_negative_stock_is_warned(warehouse_user):
    charcoal = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=10)
    vent = ProductVariantFactory(product__name="Ridge Vent", color="", quantity=2)
    drip = ProductVariantFactory(product__name="Drip Edge", color="", quantity=5)

    result = create_order(
        job=JobFactory(),
        created_by=warehouse_user,
        lines=[(charcoal, 4), (vent, 5), (drip, -3)],  # send, send past zero, return
    )

    for v in (charcoal, vent, drip):
        v.refresh_from_db()
    assert (charcoal.quantity, vent.quantity, drip.quantity) == (6, -3, 8)
    assert [(c.variant, c.before, c.after) for c in result.changes] == [
        (charcoal, 10, 6),
        (vent, 2, -3),
        (drip, 5, 8),
    ]
    assert result.warnings == ["Ridge Vent: this leaves stock at -3."]


def test_lines_keep_the_price_they_were_saved_with(warehouse_user):
    shingles = ProductVariantFactory(product__price=Decimal("30.00"), quantity=50)
    vent = ProductVariantFactory(product__price=Decimal("8.00"), quantity=50)
    order = create_order(job=JobFactory(), created_by=warehouse_user, lines=[(shingles, 4)]).order

    # The supplier raises both prices; then someone fixes the order.
    for variant, price in ((shingles, "34.50"), (vent, "9.25")):
        variant.product.price = Decimal(price)
        variant.product.save()
    update_order(order, edited_by=warehouse_user, lines=[(shingles, 6), (vent, 2)])

    assert sorted(order.lines.values_list("variant_id", "quantity", "unit_price")) == sorted(
        [
            (shingles.pk, 6, Decimal("30.00")),  # edited line keeps its saved price
            (vent.pk, 2, Decimal("9.25")),  # added line takes today's price
        ]
    )


def test_order_is_saved_with_its_job_lines_and_date(warehouse_user):
    job = JobFactory()
    variant = ProductVariantFactory(product__price=Decimal("12.50"))

    result = create_order(
        job=job, created_by=warehouse_user, date=date(2026, 6, 1), lines=[(variant, 2)]
    )

    order = MaterialOrder.objects.get()
    assert result.order == order
    assert (order.job, order.created_by, order.date) == (job, warehouse_user, date(2026, 6, 1))
    assert list(order.lines.values_list("variant_id", "quantity", "unit_price")) == [
        (variant.pk, 2, Decimal("12.50"))
    ]


def test_date_defaults_to_today(warehouse_user):
    result = create_order(
        job=JobFactory(), created_by=warehouse_user, lines=[(ProductVariantFactory(), 1)]
    )

    assert result.order.date == timezone.localdate()


def test_archived_colors_can_be_sent_and_returned(warehouse_user):
    archived = ProductVariantFactory(quantity=5, is_active=False)
    other = ProductVariantFactory(quantity=5, product__is_active=False)

    create_order(job=JobFactory(), created_by=warehouse_user, lines=[(archived, 2), (other, -1)])

    archived.refresh_from_db()
    other.refresh_from_db()
    assert (archived.quantity, other.quantity) == (3, 6)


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
def test_bad_input_is_rejected_and_nothing_is_saved(warehouse_user, make_lines, error, message):
    a = ProductVariantFactory(quantity=10)
    b = ProductVariantFactory(quantity=10)

    with pytest.raises(error, match=message):
        create_order(job=JobFactory(), created_by=warehouse_user, lines=make_lines(a, b))

    a.refresh_from_db()
    b.refresh_from_db()
    assert (a.quantity, b.quantity) == (10, 10)
    assert not MaterialOrder.objects.exists()
    assert not MaterialOrderLine.objects.exists()


# ----- Editing -----


@pytest.fixture
def shingles():
    return ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=20)


@pytest.fixture
def vent():
    return ProductVariantFactory(product__name="Ridge Vent", color="", quantity=20)


def test_edit_moves_stock_by_the_difference_only(warehouse_user, shingles, vent):
    drip = ProductVariantFactory(product__name="Drip Edge", color="", quantity=20)
    order = create_order(
        job=JobFactory(), created_by=warehouse_user, lines=[(shingles, 5), (vent, 4)]
    ).order
    # Now 15 / 16 / 20. Fix: shingles 5 → 8, vent removed, drip returned.

    result = update_order(order, edited_by=warehouse_user, lines=[(shingles, 8), (drip, -3)])

    for v in (shingles, vent, drip):
        v.refresh_from_db()
    assert (shingles.quantity, vent.quantity, drip.quantity) == (12, 20, 23)
    assert sorted(order.lines.values_list("variant_id", "quantity")) == sorted(
        [(shingles.pk, 8), (drip.pk, -3)]
    )
    assert [(c.variant, c.before, c.after) for c in result.changes] == [
        (shingles, 15, 12),
        (drip, 20, 23),
        (vent, 16, 20),
    ]


def test_edit_logs_who_and_what_changed(warehouse_user, manager, shingles, vent):
    first, second = JobFactory(name="Smith Roof"), JobFactory(name="Jones Roof")
    drip = ProductVariantFactory(product__name="Drip Edge", color="", quantity=20)
    order = create_order(
        job=first, created_by=warehouse_user, lines=[(shingles, 5), (vent, 4)]
    ).order

    result = update_order(order, edited_by=manager, job=second, lines=[(shingles, -2), (drip, 6)])

    order.refresh_from_db()
    assert order.job == second
    assert order.created_by == warehouse_user  # the original author is kept
    edit = order.edits.get()
    assert result.edit == edit
    assert edit.edited_by == manager
    assert edit.changes == [
        "Job: Smith Roof → Jones Roof",
        "Shingles — Charcoal: +5 → -2",
        "Added Drip Edge: +6",
        "Removed Ridge Vent (was +4)",
    ]


def test_edit_warns_when_it_leaves_stock_negative(warehouse_user, vent):
    order = create_order(job=JobFactory(), created_by=warehouse_user, lines=[(vent, 4)]).order

    result = update_order(order, edited_by=warehouse_user, lines=[(vent, 30)])

    assert result.warnings == ["Ridge Vent: this leaves stock at -10."]


def test_saving_an_unchanged_order_changes_and_logs_nothing(warehouse_user, shingles):
    job = JobFactory()
    order = create_order(job=job, created_by=warehouse_user, lines=[(shingles, 5)]).order

    result = update_order(order, edited_by=warehouse_user, job=job, lines=[(shingles, 5)])

    assert result.changes == [] and result.warnings == [] and result.edit is None
    assert not order.edits.exists()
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
def test_bad_edit_is_rejected_and_nothing_changes(warehouse_user, shingles, lines):
    job = JobFactory()
    order = create_order(job=job, created_by=warehouse_user, lines=[(shingles, 5)]).order

    with pytest.raises(ValidationError):
        update_order(order, edited_by=warehouse_user, job=JobFactory(), lines=lines(shingles))

    order.refresh_from_db()
    shingles.refresh_from_db()
    assert (order.job, shingles.quantity) == (job, 15)
    assert list(order.lines.values_list("quantity", flat=True)) == [5]
    assert not order.edits.exists()


def test_stock_equals_receipts_minus_orders_after_edits(warehouse_user, manager):
    variant = ProductVariantFactory(quantity=0)
    create_receipt(received_by=manager, lines=[(variant, 40)])
    order = create_order(job=JobFactory(), created_by=warehouse_user, lines=[(variant, 12)]).order
    create_order(job=JobFactory(), created_by=warehouse_user, lines=[(variant, -3)])
    update_order(order, edited_by=warehouse_user, lines=[(variant, 7)])

    variant.refresh_from_db()
    assert variant.quantity == 40 - 7 - (-3)


def _create_on_closed_job(user, variant):
    create_order(job=JobFactory(closed=True), created_by=user, lines=[(variant, 3)])


def _edit_order_whose_job_was_closed(user, variant):
    order = MaterialOrder.objects.get()
    Job.objects.filter(pk=order.job_id).update(status=Job.Status.CLOSED)
    update_order(order, edited_by=user, lines=[(variant, 3)])


def _move_order_to_a_closed_job(user, variant):
    update_order(
        MaterialOrder.objects.get(),
        edited_by=user,
        lines=[(variant, 3)],
        job=JobFactory(closed=True),
    )


@pytest.mark.parametrize(
    "attempt",
    [
        pytest.param(_create_on_closed_job, id="create"),
        pytest.param(_edit_order_whose_job_was_closed, id="edit, job since closed"),
        pytest.param(_move_order_to_a_closed_job, id="edit, move to closed job"),
    ],
)
def test_closed_jobs_are_refused_and_nothing_is_saved(warehouse_user, attempt):
    variant = ProductVariantFactory(quantity=20)
    job = JobFactory(name="Smith Roof")
    order = create_order(job=job, created_by=warehouse_user, lines=[(variant, 5)]).order

    with pytest.raises(ValidationError, match="closed"):
        attempt(warehouse_user, variant)

    variant.refresh_from_db()
    assert variant.quantity == 15
    assert list(MaterialOrder.objects.all()) == [order]
    assert list(order.lines.values_list("quantity", flat=True)) == [5]
    assert MaterialOrder.objects.get().job == job
    assert not MaterialOrderEdit.objects.exists()
