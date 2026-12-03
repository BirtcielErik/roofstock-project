from django.core.validators import RegexValidator
from django.db import models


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
