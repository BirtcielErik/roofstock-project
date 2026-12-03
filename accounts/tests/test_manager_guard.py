import pytest
from django.urls import reverse


@pytest.mark.urls("accounts.tests.urls")
def test_manager_guard_allows_only_managers(client, manager, warehouse_user, crew_leader):
    url = reverse("manager-only")

    anonymous = client.get(url)
    assert anonymous.status_code == 302
    assert anonymous["Location"] == f"{reverse('login')}?next={url}"

    for non_manager in (warehouse_user, crew_leader):
        client.force_login(non_manager)
        assert client.get(url).status_code == 403, non_manager.role

    client.force_login(manager)
    assert client.get(url).status_code == 200
