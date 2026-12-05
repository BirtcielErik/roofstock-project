from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


def normalize_name(name: str) -> str:
    """Trim the ends and collapse inner runs of whitespace: " Smith  Roof " -> "Smith Roof"."""
    return " ".join(name.split())


class Job(models.Model):
    """A customer job that material orders are charged to. Never deleted once it has orders."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    name = models.CharField(max_length=120)
    customer = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="jobs"
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            # Names are stored normalized (see save), so case is the only difference left to fold.
            models.UniqueConstraint(
                Lower("name"),
                name="unique_job_name_ci",
                violation_error_message="A job with this name already exists.",
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.name = normalize_name(self.name)
        super().save(*args, **kwargs)

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.ACTIVE


class MaterialOrder(models.Model):
    """Material sent to (or returned from) one job.

    Created and edited only through ``orders.services`` (``create_order`` and
    ``update_order``); every edit is logged as a ``MaterialOrderEdit``. Never deleted.
    """

    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="orders")
    date = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="material_orders"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"Order #{self.pk} ({self.job}, {self.date})"


class MaterialOrderLine(models.Model):
    """One color on an order: + sent to the job, − returned. The price is a snapshot."""

    order = models.ForeignKey(MaterialOrder, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(
        "inventory.ProductVariant", on_delete=models.PROTECT, related_name="order_lines"
    )
    quantity = models.IntegerField()
    # Supplier cost per unit when the line was added; editing the quantity keeps it.
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(fields=["order", "variant"], name="unique_order_variant"),
            models.CheckConstraint(
                condition=~models.Q(quantity=0), name="order_line_quantity_nonzero"
            ),
        ]

    def __str__(self):
        return f"{self.variant} × {self.quantity}"

    @property
    def is_return(self) -> bool:
        return self.quantity < 0

    @property
    def line_total(self):
        """Net cost of the line (negative for a return). Managers only."""
        return self.unit_price * self.quantity


class MaterialOrderEdit(models.Model):
    """One saved edit of an order: who, when, and what changed."""

    order = models.ForeignKey(MaterialOrder, on_delete=models.CASCADE, related_name="edits")
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="order_edits"
    )
    edited_at = models.DateTimeField(auto_now_add=True)
    # Human-readable lines, e.g. "Job: Smith Roof → Jones Roof", "Drip Edge: +5 → +3".
    changes = models.JSONField(default=list)

    class Meta:
        ordering = ["-edited_at", "-pk"]

    def __str__(self):
        return f"Edit of order #{self.order_id} by {self.edited_by} at {self.edited_at}"
