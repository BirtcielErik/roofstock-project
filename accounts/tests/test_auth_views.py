import pytest
from django.urls import reverse

from accounts.tests.factories import TEST_PASSWORD, UserFactory


def test_login_lands_on_inventory(client, warehouse_user):
    response = client.post(
        reverse("login"), {"username": warehouse_user.username, "password": TEST_PASSWORD}
    )

    assert response.status_code == 302
    assert response["Location"] == reverse("inventory:list")


def test_login_honours_next(client, warehouse_user):
    response = client.post(
        reverse("login"),
        {"username": warehouse_user.username, "password": TEST_PASSWORD, "next": "/inventory/"},
    )

    assert response["Location"] == "/inventory/"


def test_root_redirects_logged_in_user_to_inventory(client, warehouse_user):
    client.force_login(warehouse_user)

    response = client.get(reverse("home"))

    assert response.status_code == 302
    assert response["Location"] == reverse("inventory:list")


def test_bad_password_shows_error(client, warehouse_user):
    response = client.post(
        reverse("login"), {"username": warehouse_user.username, "password": "wrong"}
    )

    assert response.status_code == 200
    assert "alert-error" in response.content.decode()
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_deactivated_user_cannot_log_in(client):
    user = UserFactory(is_active=False)

    response = client.post(reverse("login"), {"username": user.username, "password": TEST_PASSWORD})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_logout_ends_session(client, warehouse_user):
    client.force_login(warehouse_user)

    response = client.post(reverse("logout"))

    assert response.status_code == 302
    assert response["Location"] == reverse("login")
    assert client.get(reverse("inventory:list")).status_code == 302


def test_user_can_change_own_password(client, warehouse_user):
    client.force_login(warehouse_user)
    assert client.get(reverse("password_change")).status_code == 200

    response = client.post(
        reverse("password_change"),
        {
            "old_password": TEST_PASSWORD,
            "new_password1": "Shingle-Bundle-77",
            "new_password2": "Shingle-Bundle-77",
        },
    )

    assert response.status_code == 302
    assert response["Location"] == reverse("password_change_done")
    warehouse_user.refresh_from_db()
    assert warehouse_user.check_password("Shingle-Bundle-77")
    assert client.get(reverse("password_change_done")).status_code == 200


def test_password_change_rejects_wrong_old_password(client, warehouse_user):
    client.force_login(warehouse_user)

    response = client.post(
        reverse("password_change"),
        {
            "old_password": "nope",
            "new_password1": "Shingle-Bundle-77",
            "new_password2": "Shingle-Bundle-77",
        },
    )

    assert response.status_code == 200
    assert "text-error" in response.content.decode()
    warehouse_user.refresh_from_db()
    assert warehouse_user.check_password(TEST_PASSWORD)
