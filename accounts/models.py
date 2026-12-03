from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Company employee. Deactivate (``is_active=False``) instead of deleting."""

    class Role(models.TextChoices):
        MANAGER = "manager", "Manager"
        WAREHOUSE = "warehouse", "Warehouse"
        CREW_LEADER = "crew_leader", "Crew leader"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.WAREHOUSE)

    @property
    def is_manager(self) -> bool:
        return self.role == self.Role.MANAGER
