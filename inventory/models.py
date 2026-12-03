from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


class Product(models.Model):
    """A stocked item. Price (supplier cost) and threshold apply to every color."""

    class Unit(models.TextChoices):
        BUNDLE = "bundle", "Bundle"
        ROLL = "roll", "Roll"
        BOX = "box", "Box"
        PIECE = "piece", "Piece"
        EACH = "each", "Each"

    name = models.CharField(max_length=120, unique=True)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    price = models.DecimalField(
        max_digits=10, decimal_places=2, help_text="Supplier cost per unit. Managers only."
    )
    low_stock_threshold = models.PositiveIntegerField(default=10)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ProductVariant(models.Model):
    """One color of a product, with its own stock count. A blank color means single-color."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="variants")
    color = models.CharField(max_length=60, blank=True)
    swatch = models.CharField(
        max_length=7,
        blank=True,
        validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Use a hex color like #3a3a3a.")],
        help_text="Hex color shown as the swatch, e.g. #3a3a3a.",
    )
    # Changed only by the stock services; may go negative.
    quantity = models.IntegerField(default=0, editable=False)
    is_active = models.BooleanField("active", default=True)

    class Meta:
        ordering = ["product__name", "color"]
        constraints = [
            models.UniqueConstraint(fields=["product", "color"], name="unique_product_color"),
        ]

    def __str__(self):
        return f"{self.product.name} — {self.color}" if self.color else self.product.name

    @property
    def extended_cost(self):
        """Supplier cost of the stock on hand (negative when stock is). Managers only."""
        return self.product.price * self.quantity

    @property
    def is_low(self) -> bool:
        return self.quantity <= self.product.low_stock_threshold

    @property
    def is_archived(self) -> bool:
        """Archived itself or through its product. Still usable on receipts and orders."""
        return not (self.is_active and self.product.is_active)


class SupplierReceipt(models.Model):
    """Incoming stock, recorded apart from job usage.

    Created and edited only through ``inventory.services`` (``create_receipt`` and
    ``update_receipt``); every edit is logged as a ``SupplierReceiptEdit``. Never deleted.
    """

    class Type(models.TextChoices):
        DELIVERY = "delivery", "Delivery"
        OPENING_BALANCE = "opening_balance", "Opening balance"
        STOCK_COUNT = "stock_count", "Stock count adjustment"

    date = models.DateField(default=timezone.localdate)
    supplier = models.CharField(max_length=120, blank=True)
    reference = models.CharField("reference #", max_length=60, blank=True)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.DELIVERY)
    notes = models.TextField(blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="receipts"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"Receipt #{self.pk} ({self.get_type_display()}, {self.date})"


class SupplierReceiptLine(models.Model):
    """One color on a receipt: + adds stock, − removes it."""

    receipt = models.ForeignKey(SupplierReceipt, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(
        ProductVariant, on_delete=models.PROTECT, related_name="receipt_lines"
    )
    quantity = models.IntegerField()

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["receipt", "variant"], name="unique_receipt_variant"),
            models.CheckConstraint(
                condition=~models.Q(quantity=0), name="receipt_line_quantity_nonzero"
            ),
        ]

    def __str__(self):
        return f"{self.variant} × {self.quantity}"


class SupplierReceiptEdit(models.Model):
    """One saved edit of a receipt: who, when, and what changed, so the history stays honest."""

    receipt = models.ForeignKey(SupplierReceipt, on_delete=models.CASCADE, related_name="edits")
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="receipt_edits"
    )
    edited_at = models.DateTimeField(auto_now_add=True)
    # Human-readable lines, e.g. "Supplier: ABC Supply → Beacon", "Drip Edge: +5 → +3".
    changes = models.JSONField(default=list)

    class Meta:
        ordering = ["-edited_at", "-pk"]

    def __str__(self):
        return f"Edit of receipt #{self.receipt_id} by {self.edited_by} at {self.edited_at}"
