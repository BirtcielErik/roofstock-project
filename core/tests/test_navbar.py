import pytest
from django.urls import reverse

from accounts.tests.factories import UserFactory

EVERYONE = ["Inventory", "Jobs", "Material Orders"]
MANAGER_ONLY = ["Supplier Receipts", "Analytics"]


def nav_html(client, user):
    client.force_login(user)
    response = client.get(reverse("inventory:list"))
    assert response.status_code == 200
    html = response.content.decode()
    start = html.index('<nav class="navbar')
    return html[start : html.index("</nav>", start)]


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_see_shared_items_only(client, role):
    nav = nav_html(client, UserFactory(role=role))

    for label in EVERYONE:
        assert f">{label}</a>" in nav
    for label in MANAGER_ONLY:
        assert f">{label}</a>" not in nav
    assert ">Admin</a>" not in nav


def test_manager_sees_manager_items(client, manager):
    nav = nav_html(client, manager)

    for label in EVERYONE + MANAGER_ONLY:
        assert f">{label}</a>" in nav
    assert ">Admin</a>" not in nav  # not staff


@pytest.mark.django_db
def test_admin_link_follows_staff_flag_not_role(client):
    staff_warehouse = UserFactory(is_staff=True)

    nav = nav_html(client, staff_warehouse)

    assert ">Admin</a>" in nav
    assert reverse("admin:index") in nav
    for label in MANAGER_ONLY:
        assert f">{label}</a>" not in nav


@pytest.mark.django_db
def test_user_menu_shows_name_role_and_account_actions(client):
    user = UserFactory(first_name="Dana", last_name="Reyes", role="crew_leader")

    nav = nav_html(client, user)

    assert "Dana Reyes" in nav
    assert "Crew leader" in nav
    assert reverse("password_change") in nav
    assert f'action="{reverse("logout")}"' in nav


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["manager", "warehouse", "crew_leader"])
def test_inventory_page_renders_for_each_role(client, role):
    client.force_login(UserFactory(role=role))

    response = client.get(reverse("inventory:list"))

    assert response.status_code == 200
    assert "<h1" in response.content.decode() and "Inventory</h1>" in response.content.decode()


def test_login_page_has_no_navbar(client, db):
    response = client.get(reverse("login"))

    assert response.status_code == 200
    assert '<nav class="navbar' not in response.content.decode()
