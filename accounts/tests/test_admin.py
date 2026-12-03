import pytest
from django.urls import reverse

from accounts.models import User
from accounts.tests.factories import UserFactory


@pytest.fixture
def admin_client(client, db):
    client.force_login(UserFactory(manager=True, is_staff=True, is_superuser=True))
    return client


def test_custom_user_model_is_active():
    from django.contrib.auth import get_user_model

    assert get_user_model() is User


def test_admin_can_create_user_with_role(admin_client):
    response = admin_client.post(
        reverse("admin:accounts_user_add"),
        {
            "username": "newcrew",
            "password1": "Shingle-Bundle-77",
            "password2": "Shingle-Bundle-77",
            "usable_password": "true",
            "role": User.Role.CREW_LEADER,
        },
    )

    assert response.status_code == 302, response.content.decode()[:2000]
    assert User.objects.get(username="newcrew").role == User.Role.CREW_LEADER


def test_admin_change_form_exposes_role_and_active(admin_client):
    user = UserFactory()

    html = admin_client.get(reverse("admin:accounts_user_change", args=[user.pk])).content.decode()

    assert 'name="role"' in html
    assert 'name="is_active"' in html


def test_admin_cannot_delete_users(admin_client):
    user = UserFactory()

    response = admin_client.get(reverse("admin:accounts_user_delete", args=[user.pk]))

    assert response.status_code == 403
    assert User.objects.filter(pk=user.pk).exists()


def test_non_staff_cannot_use_admin(client, manager):
    client.force_login(manager)

    response = client.get(reverse("admin:index"))

    assert response.status_code == 302
    assert reverse("admin:login") in response["Location"]
