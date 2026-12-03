from django.urls import reverse

from accounts.tests.factories import UserFactory
from inventory.services import create_receipt
from inventory.tests.factories import ProductVariantFactory


def test_receipts_are_read_only_in_admin(client, db):
    admin = UserFactory(username="root", is_superuser=True, is_staff=True)
    receipt = create_receipt(
        received_by=admin, supplier="ABC Supply", lines=[(ProductVariantFactory(), 5)]
    ).receipt
    client.force_login(admin)

    add = client.get(reverse("admin:inventory_supplierreceipt_add"))
    change = client.get(reverse("admin:inventory_supplierreceipt_change", args=[receipt.pk]))

    assert add.status_code == 403
    assert change.status_code == 200
    html = change.content.decode()
    assert "ABC Supply" in html
    assert 'name="_save"' not in html  # view-only, no save button
