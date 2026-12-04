"""Stock services. ``create_receipt`` and ``update_receipt`` are the only ways the inventory
app changes stock."""

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import ProductVariant, SupplierReceipt, SupplierReceiptEdit, SupplierReceiptLine


@dataclass(frozen=True)
class StockChange:
    """One color's stock just before and just after a save."""

    variant: ProductVariant
    before: int
    after: int


@dataclass
class ReceiptResult:
    receipt: SupplierReceipt
    warnings: list[str] = field(default_factory=list)
    changes: list[StockChange] = field(default_factory=list)
    edit: SupplierReceiptEdit | None = None  # set by update_receipt when something changed


@transaction.atomic
def create_receipt(*, received_by, lines, type=SupplierReceipt.Type.DELIVERY, supplier="",
                   reference="", notes="", date=None):  # fmt: skip
    """Save a receipt and its lines, and apply each line's quantity to stock.

    ``lines`` is a sequence of ``(variant, quantity)`` pairs. Raises ``ValidationError``
    (before anything is written) for no lines, zero or non-whole quantities, or a color
    listed twice. Negative lines are allowed but each one produces a warning.
    """
    lines = list(lines)
    validate_lines(lines)
    receipt = SupplierReceipt.objects.create(
        date=date or timezone.localdate(),
        supplier=supplier,
        reference=reference,
        type=type,
        notes=notes,
        received_by=received_by,
    )
    result = ReceiptResult(receipt=receipt)
    for variant, quantity in lines:
        SupplierReceiptLine.objects.create(receipt=receipt, variant=variant, quantity=quantity)
        after = apply_stock_change(variant, quantity)
        result.changes.append(StockChange(variant, before=after - quantity, after=after))
        if quantity < 0:
            result.warnings.append(f"{variant}: this line removes {-quantity} from stock.")
    return result


@dataclass(frozen=True)
class NewColor:
    """A color to add to a product; ``quantity`` is its starting stock (0 for none)."""

    color: str = ""
    swatch: str = ""
    quantity: int = 0


@transaction.atomic
def add_colors(product, *, colors, added_by, date=None):
    """Create new colors of ``product``, recording any starting stock as one "Opening balance"
    receipt. Returns that receipt's ``ReceiptResult``, or ``None`` when no color starts with
    stock."""
    lines = []
    for new in colors:
        variant = ProductVariant.objects.create(product=product, color=new.color, swatch=new.swatch)
        if new.quantity:
            lines.append((variant, new.quantity))
    if not lines:
        return None
    return create_receipt(
        received_by=added_by,
        type=SupplierReceipt.Type.OPENING_BALANCE,
        notes=f"Starting stock for new colors of {product}.",
        date=date,
        lines=lines,
    )


HEADER_FIELDS = ("date", "type", "supplier", "reference", "notes")


@transaction.atomic
def update_receipt(receipt, *, edited_by, lines, **header):
    """Replace a receipt's lines (and any given header fields), moving stock by the difference.

    ``lines`` is the full new set of ``(variant, quantity)`` pairs, validated like
    ``create_receipt``. A changed line moves stock by new − old, an added line by its quantity,
    and a removed line takes its old quantity back out, so each color's stock still equals the
    sum of its receipt lines. What changed is logged as a ``SupplierReceiptEdit``; saving with
    no changes writes nothing. Every change that lowers stock produces a warning.
    """
    lines = list(lines)
    validate_lines(lines)
    if unknown := set(header) - set(HEADER_FIELDS):
        raise TypeError(f"Not receipt header fields: {', '.join(sorted(unknown))}")
    # Lock the receipt so two people saving the same edit can't double-apply the difference.
    receipt = SupplierReceipt.objects.select_for_update().get(pk=receipt.pk)
    result = ReceiptResult(receipt=receipt)
    log = []

    for name in HEADER_FIELDS:
        if name in header and header[name] != getattr(receipt, name):
            old, new = _shown(name, getattr(receipt, name)), _shown(name, header[name])
            log.append(f"{_label(name)}: {old} → {new}")
            setattr(receipt, name, header[name])

    old_lines = {line.variant_id: line for line in receipt.lines.select_related("variant__product")}
    for variant, quantity in lines:
        old = old_lines.pop(variant.pk, None)
        if old is None:
            SupplierReceiptLine.objects.create(receipt=receipt, variant=variant, quantity=quantity)
            log.append(f"Added {variant}: {quantity:+d}")
            _move(result, variant, quantity)
        elif old.quantity != quantity:
            log.append(f"{variant}: {old.quantity:+d} → {quantity:+d}")
            _move(result, variant, quantity - old.quantity)
            old.quantity = quantity
            old.save(update_fields=["quantity"])
    for old in old_lines.values():  # lines left out of the new set
        log.append(f"Removed {old.variant} (was {old.quantity:+d})")
        _move(result, old.variant, -old.quantity)
        old.delete()

    if log:
        receipt.save()
        result.edit = SupplierReceiptEdit.objects.create(
            receipt=receipt, edited_by=edited_by, changes=log
        )
    return result


def _move(result, variant, delta):
    after = apply_stock_change(variant, delta)
    result.changes.append(StockChange(variant, before=after - delta, after=after))
    if delta < 0:
        result.warnings.append(f"{variant}: this edit removes {-delta} from stock.")


def _label(name):
    label = SupplierReceipt._meta.get_field(name).verbose_name
    return label[:1].upper() + label[1:]


def _shown(name, value):
    """A header value as people read it: choice labels, readable dates, — for blank."""
    if value in ("", None):
        return "—"
    if name == "type":
        return SupplierReceipt.Type(value).label
    if name == "date":
        return f"{value:%b} {value.day}, {value.year}"
    return str(value)


def apply_stock_change(variant, quantity) -> int:
    """Add ``quantity`` to the variant's stock in the database; return the new count.

    The increment happens in SQL, so concurrent saves can't overwrite each other. Call it
    only from a stock service, inside its transaction.
    """
    rows = ProductVariant.objects.filter(pk=variant.pk)
    rows.update(quantity=F("quantity") + quantity)
    after = rows.values_list("quantity", flat=True).get()
    variant.quantity = after
    return after


def validate_lines(lines):
    """Raise ``ValidationError`` listing every problem with a set of ``(variant, qty)`` lines."""
    if not lines:
        raise ValidationError("Add at least one line.")
    errors = []
    seen = set()
    for variant, quantity in lines:
        if isinstance(quantity, bool) or not isinstance(quantity, int):
            errors.append(f"{variant}: quantity must be a whole number.")
        elif quantity == 0:
            errors.append(f"{variant}: quantity can't be zero.")
        if variant.pk is not None:
            if variant.pk in seen:
                errors.append(f"{variant} is listed more than once; combine it into one line.")
            seen.add(variant.pk)
    if errors:
        raise ValidationError(errors)
