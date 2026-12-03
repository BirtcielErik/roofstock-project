from decimal import Decimal

import pytest
from django.urls import reverse

from accounts.tests.factories import UserFactory
from inventory.tests.factories import ProductVariantFactory

# A distinctive price that can't appear in the page by accident.
PRICE = Decimal("137.89")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "sees_price"),
    [("manager", True), ("warehouse", False), ("crew_leader", False)],
)
def test_inventory_price_shown_only_to_managers(client, role, sees_price):
    ProductVariantFactory(product__price=PRICE)
    client.force_login(UserFactory(role=role))

    html = client.get(reverse("inventory:list")).content.decode()

    assert ("137.89" in html) is sees_price
