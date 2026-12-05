"""Stock services for material orders. ``create_order`` and ``update_order`` are the only ways
the orders app changes stock. On an order, + sends material out and − returns it."""

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from inventory.services import StockChange, apply_stock_change, validate_lines

from .models import MaterialOrder, MaterialOrderEdit, MaterialOrderLine


@dataclass
class OrderResult:
    order: MaterialOrder
    warnings: list[str] = field(default_factory=list)
    changes: list[StockChange] = field(default_factory=list)
    edit: MaterialOrderEdit | None = None  # set by update_order when something changed


@transaction.atomic
def create_order(*, job, created_by, lines, date=None):
    """Save an order for an active job with its lines, and apply each line to stock.

    ``lines`` is a sequence of ``(variant, quantity)`` pairs: + sends material to the job (stock
    goes down), − returns it to the shop (stock goes up). Each line copies the product's current
    price. Raises ``ValidationError`` (before anything is written) for a closed job, no lines,
    zero or non-whole quantities, or a color listed twice. A line that leaves stock below zero
    is saved but produces a warning.
    """
    lines = list(lines)
    validate_lines(lines)
    _require_active(job)
    order = MaterialOrder.objects.create(
        job=job, created_by=created_by, date=date or timezone.localdate()
    )
    result = OrderResult(order=order)
    for variant, quantity in lines:
        MaterialOrderLine.objects.create(
            order=order, variant=variant, quantity=quantity, unit_price=variant.product.price
        )
        _move(result, variant, -quantity)
    return result


@transaction.atomic
def update_order(order, *, edited_by, lines, job=None):
    """Replace an order's lines (and optionally its job), moving stock by the difference.

    ``lines`` is the full new set of ``(variant, quantity)`` pairs, validated like
    ``create_order``; the order's job (or the new one) must be active. A changed line moves
    stock by the difference and keeps its saved price; an added line copies today's price; a
    removed line is reversed. What changed is logged as a ``MaterialOrderEdit``; saving with no
    changes writes nothing.
    """
    lines = list(lines)
    validate_lines(lines)
    order = MaterialOrder.objects.select_for_update().select_related("job").get(pk=order.pk)
    _require_active(job or order.job)
    result = OrderResult(order=order)
    log = []

    if job is not None and job.pk != order.job_id:
        log.append(f"Job: {order.job} → {job}")
        order.job = job

    old_lines = {line.variant_id: line for line in order.lines.select_related("variant__product")}
    for variant, quantity in lines:
        old = old_lines.pop(variant.pk, None)
        if old is None:  # a new line copies today's price
            MaterialOrderLine.objects.create(
                order=order, variant=variant, quantity=quantity, unit_price=variant.product.price
            )
            log.append(f"Added {variant}: {quantity:+d}")
            _move(result, variant, -quantity)
        elif old.quantity != quantity:  # an edited line keeps its saved price
            log.append(f"{variant}: {old.quantity:+d} → {quantity:+d}")
            _move(result, variant, -(quantity - old.quantity))
            old.quantity = quantity
            old.save(update_fields=["quantity"])
    for old in old_lines.values():  # lines left out of the new set
        log.append(f"Removed {old.variant} (was {old.quantity:+d})")
        old.delete()
        _move(result, old.variant, old.quantity)

    if log:
        order.save()
        result.edit = MaterialOrderEdit.objects.create(
            order=order, edited_by=edited_by, changes=log
        )
    return result


def _require_active(job):
    """Orders are saved only against active jobs; a manager reopens a closed job first."""
    if not job.is_active:
        raise ValidationError(f"{job} is closed. A manager must reopen it before orders change.")


def _move(result, variant, delta):
    """Apply ``delta`` to stock (sends are negative deltas) and warn if it ends below zero."""
    after = apply_stock_change(variant, delta)
    result.changes.append(StockChange(variant, before=after - delta, after=after))
    if after < 0:
        result.warnings.append(f"{variant}: this leaves stock at {after}.")
