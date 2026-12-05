import pytest
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.tests.factories import TEST_PASSWORD, UserFactory
from inventory.models import SupplierReceipt
from inventory.services import create_receipt
from inventory.tests.factories import ProductVariantFactory
from orders.models import Job, MaterialOrder
from orders.services import create_order
from orders.tests.factories import JobFactory

TOKEN = reverse("api:token")
ME = reverse("api:me")


@pytest.fixture
def records(db, manager):
    variant = ProductVariantFactory()
    job = JobFactory()
    order = create_order(job=job, created_by=manager, lines=[(variant, 1)]).order
    receipt = create_receipt(received_by=manager, lines=[(variant, 1)]).receipt
    return job, order, receipt


def authed(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


# ----- Token login and the current user -----


@pytest.mark.django_db
def test_token_login_returns_a_token_that_authenticates_requests(warehouse_user):
    response = APIClient().post(
        TOKEN, {"username": warehouse_user.username, "password": TEST_PASSWORD}
    )

    assert response.status_code == 200
    assert response.data["token"] == Token.objects.get(user=warehouse_user).key
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
    assert client.get(ME).data["username"] == warehouse_user.username


@pytest.mark.django_db
def test_token_login_rejects_a_wrong_password(warehouse_user):
    response = APIClient().post(TOKEN, {"username": warehouse_user.username, "password": "no"})

    assert response.status_code == 400
    assert "token" not in response.data


@pytest.mark.django_db
def test_deactivated_users_cannot_get_a_token():
    user = UserFactory(is_active=False)

    response = APIClient().post(TOKEN, {"username": user.username, "password": TEST_PASSWORD})

    assert response.status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("role", "is_manager"), [("manager", True), ("warehouse", False), ("crew_leader", False)]
)
def test_me_returns_username_and_role(role, is_manager):
    user = UserFactory(role=role)

    data = authed(user).get(ME).data

    assert data["username"] == user.username
    assert data["role"] == role
    assert data["is_manager"] is is_manager


@pytest.mark.django_db
def test_session_login_also_works_for_the_api(client, warehouse_user):
    client.force_login(warehouse_user)

    assert client.get(ME).status_code == 200


# ----- Access -----


def test_requests_without_credentials_get_401_not_a_login_redirect(records):
    job, order, receipt = records
    urls = [
        ME,
        reverse("api:variant-list"),
        reverse("api:job-list"),
        reverse("api:order-list"),
        reverse("api:order-detail", args=[order.pk]),
        reverse("api:receipt-list"),
        reverse("api:receipt-detail", args=[receipt.pk]),
    ]
    for url in urls:
        response = APIClient().get(url)
        assert response.status_code == 401, url
        assert response["WWW-Authenticate"] == "Token"


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_get_403_on_receipts_and_job_close_reopen(records, role):
    job, order, receipt = records
    client = authed(UserFactory(role=role))
    variant = receipt.lines.get().variant

    assert client.get(reverse("api:receipt-list")).status_code == 403
    assert client.get(reverse("api:receipt-detail", args=[receipt.pk])).status_code == 403
    new = {"type": "delivery", "lines": [{"variant": variant.pk, "quantity": 5}]}
    assert client.post(reverse("api:receipt-list"), new, format="json").status_code == 403
    edit = reverse("api:receipt-detail", args=[receipt.pk])
    assert client.patch(edit, {"supplier": "X"}, format="json").status_code == 403
    assert client.post(reverse("api:job-close", args=[job.pk])).status_code == 403
    assert client.post(reverse("api:job-reopen", args=[job.pk])).status_code == 403
    variant.refresh_from_db()
    assert variant.quantity == 20  # factory 20, −1 order, +1 receipt; nothing more


@pytest.mark.django_db
def test_orders_receipts_and_jobs_cannot_be_deleted(records, manager):
    job, order, receipt = records
    client = authed(manager)

    for url in (
        reverse("api:order-detail", args=[order.pk]),
        reverse("api:receipt-detail", args=[receipt.pk]),
        reverse("api:job-detail", args=[job.pk]),
    ):
        assert client.delete(url).status_code == 405, url
    assert MaterialOrder.objects.filter(pk=order.pk).exists()
    assert SupplierReceipt.objects.filter(pk=receipt.pk).exists()
    assert Job.objects.filter(pk=job.pk).exists()


@pytest.mark.django_db
def test_variants_are_read_only(manager):
    variant = ProductVariantFactory(quantity=20)
    client = authed(manager)
    url = reverse("api:variant-detail", args=[variant.pk])

    assert client.patch(url, {"quantity": 999}, format="json").status_code == 405
    assert client.post(reverse("api:variant-list"), {}, format="json").status_code == 405
    variant.refresh_from_db()
    assert variant.quantity == 20


# ----- Docs -----


@pytest.mark.django_db
def test_schema_and_docs_render_for_signed_in_users(client, warehouse_user):
    client.force_login(warehouse_user)

    schema = client.get(reverse("api-schema"))
    assert schema.status_code == 200
    assert b"/api/v1/orders/" in schema.content
    assert client.get(reverse("api-docs")).status_code == 200


def test_docs_require_login(client, db):
    for name in ("api-schema", "api-docs"):
        response = client.get(reverse(name))
        assert response.status_code == 302
        assert response.url.startswith(reverse("login"))
