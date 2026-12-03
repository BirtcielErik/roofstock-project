from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db.models import Count

from accounts.models import User
from accounts.tests.factories import UserFactory
from core import seed
from inventory.models import Product, ProductVariant
from inventory.tests.factories import ProductVariantFactory


def snapshot():
    """Everything the seed would touch, in a comparable form (no pks or password hashes)."""
    return (
        sorted(
            User.objects.values_list(
                "username", "first_name", "last_name", "role", "is_staff", "is_superuser"
            )
        ),
        sorted(
            Product.objects.values_list("name", "unit", "price", "low_stock_threshold", "is_active")
        ),
        sorted(
            ProductVariant.objects.values_list(
                "product__name", "color", "swatch", "quantity", "is_active"
            )
        ),
    )


def usernames():
    return set(User.objects.values_list("username", flat=True))


@pytest.fixture
def seeded(db):
    out = StringIO()
    call_command("seed", stdout=out)
    return out.getvalue()


def test_seed_creates_demo_accounts_and_prints_password(seeded, client):
    manager = User.objects.get(username="manager")
    warehouse = User.objects.get(username="user")

    assert (manager.role, manager.is_staff, manager.is_superuser) == ("manager", True, False)
    assert (warehouse.role, warehouse.is_staff) == ("warehouse", False)
    assert seed.DEMO_PASSWORD in seeded
    for username in ("manager", "user"):
        assert client.login(username=username, password=seed.DEMO_PASSWORD)


def test_seed_builds_curated_catalog(seeded):
    assert 25 <= Product.objects.count() <= 35
    assert Product.objects.filter(variants__color="").exists()  # single-color products
    assert Product.objects.annotate(n=Count("variants")).filter(n__gt=1).exists()  # multi-color

    archived = ProductVariant.objects.filter(is_active=False)
    assert archived.count() == 1
    assert archived.get().quantity > 0

    active = ProductVariant.objects.filter(is_active=True).select_related("product")
    low = [v for v in active if v.is_low]
    assert 2 <= len(low) <= 6


def test_seed_runs_without_reset_when_only_a_superuser_exists(db):
    UserFactory(username="admin", is_superuser=True, is_staff=True)

    call_command("seed", stdout=StringIO())

    assert {"admin", "manager", "user"} <= usernames()


@pytest.mark.django_db
@pytest.mark.parametrize("args", [(), ("--reset",)])
def test_seed_refuses_when_a_superuser_holds_a_demo_username(args):
    UserFactory(username="manager", is_superuser=True, is_staff=True, role="warehouse")
    before = snapshot()

    with pytest.raises(CommandError, match="manager"):
        call_command("seed", *args, stdout=StringIO())

    assert snapshot() == before


@pytest.mark.django_db
def test_reset_rolls_back_if_build_fails(monkeypatch):
    UserFactory(username="dana")
    before = snapshot()

    def boom():
        raise RuntimeError("build failed")

    monkeypatch.setattr(seed, "build", boom)

    with pytest.raises(RuntimeError):
        call_command("seed", "--reset", stdout=StringIO())

    assert snapshot() == before


@pytest.mark.django_db
def test_seed_refuses_existing_data_without_reset():
    UserFactory(username="dana")
    ProductVariantFactory(product__name="Shop-made flashing", color="", quantity=7)
    before = snapshot()

    with pytest.raises(CommandError, match="--reset"):
        call_command("seed", stdout=StringIO(), stderr=StringIO())

    assert snapshot() == before


@pytest.mark.django_db
def test_reset_keeps_superusers_and_reproduces_identical_data():
    UserFactory(username="admin", is_superuser=True, is_staff=True)
    UserFactory(username="dana")
    ProductVariantFactory(product__name="Shop-made flashing")

    call_command("seed", "--reset", stdout=StringIO())
    first = snapshot()
    call_command("seed", "--reset", stdout=StringIO())
    second = snapshot()

    assert "admin" in usernames()
    assert "dana" not in usernames()
    assert not Product.objects.filter(name="Shop-made flashing").exists()
    assert {"manager", "user"} <= usernames()
    assert first == second
