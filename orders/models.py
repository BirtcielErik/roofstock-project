from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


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
