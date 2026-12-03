import pytest
from django.urls import reverse

from accounts.models import User

pytestmark = pytest.mark.urls("accounts.tests.urls")


def test_manager_mixin_allows_only_managers(client, manager, warehouse_user, crew_leader):
    url = reverse("manager-only-cbv")

    anonymous = client.get(url)
    assert anonymous.status_code == 302
    assert anonymous["Location"] == f"{reverse('login')}?next={url}"

    for non_manager in (warehouse_user, crew_leader):
        client.force_login(non_manager)
        assert client.get(url).status_code == 403, non_manager.role

    client.force_login(manager)
    assert client.get(url).status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize("url_name", ["open-manager-only", "open-manager-only-cbv"])
def test_guards_redirect_anonymous_even_without_login_middleware(client, url_name):
    url = reverse(url_name)

    response = client.get(url)

    assert response.status_code == 302
    assert response["Location"] == f"{reverse('login')}?next={url}"


def test_is_manager_follows_role(db):
    assert User(role=User.Role.MANAGER).is_manager
    assert not User(role=User.Role.WAREHOUSE).is_manager
    assert not User(role=User.Role.CREW_LEADER).is_manager
    assert not User(is_superuser=True, is_staff=True).is_manager
