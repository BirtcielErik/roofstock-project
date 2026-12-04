from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db.models import Count, Max, Min, Sum
from django.utils import timezone

from accounts.models import User
from accounts.tests.factories import UserFactory
from core import seed
from inventory.models import Product, ProductVariant, SupplierReceipt, SupplierReceiptLine
from inventory.services import create_receipt
from inventory.swatches import SWATCHES
from inventory.tests.factories import ProductVariantFactory
from orders.models import Job
from orders.tests.factories import JobFactory


@pytest.mark.django_db
def test_seeded_colors_use_the_preset_swatch_palette():
    """Seeded colors match the palette managers pick from, so a name looks the same everywhere."""
    call_command("seed", stdout=StringIO())

    for color, swatch in ProductVariant.objects.exclude(color="").values_list("color", "swatch"):
        assert SWATCHES.get(color) == swatch, color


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
        sorted(
            SupplierReceipt.objects.values_list(
                "date", "type", "supplier", "reference", "notes", "received_by__username"
            )
        ),
        sorted(
            SupplierReceiptLine.objects.values_list(
                "receipt__date",
                "receipt__reference",
                "variant__product__name",
                "variant__color",
                "quantity",
            )
        ),
        sorted(Job.objects.values_list("name", "customer", "status", "created_by__username")),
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


def test_every_colors_stock_equals_the_sum_of_its_receipt_lines(seeded):
    received = dict(
        SupplierReceiptLine.objects.values("variant")
        .annotate(total=Sum("quantity"))
        .values_list("variant", "total")
    )

    for variant in ProductVariant.objects.all():
        assert variant.quantity == received.get(variant.pk, 0), str(variant)


def test_every_color_starts_with_one_opening_balance(seeded):
    opening = SupplierReceipt.objects.get(type=SupplierReceipt.Type.OPENING_BALANCE)

    assert opening.lines.count() == ProductVariant.objects.count()
    assert opening.date == SupplierReceipt.objects.aggregate(first=Min("date"))["first"]
    assert not opening.lines.filter(quantity__lte=0).exists()


def test_receipts_cover_about_six_months(seeded):
    today = timezone.localdate()
    span = SupplierReceipt.objects.aggregate(first=Min("date"), last=Max("date"))
    deliveries = SupplierReceipt.objects.filter(type=SupplierReceipt.Type.DELIVERY)
    counts = SupplierReceipt.objects.filter(type=SupplierReceipt.Type.STOCK_COUNT)

    assert today - timedelta(days=200) <= span["first"] <= today - timedelta(days=170)
    assert today - timedelta(days=14) <= span["last"] <= today
    assert deliveries.count() >= 15
    assert set(deliveries.values_list("supplier", flat=True)) == {
        "ABC Supply",
        "Beacon Roofing Supply",
        "SRS Distribution",
    }
    assert 2 <= counts.count() <= 4
    assert counts.filter(lines__quantity__lt=0).exists()  # some counts found missing stock
    assert set(SupplierReceipt.objects.values_list("received_by__username", flat=True)) == {
        "manager"
    }


def test_seeded_stock_never_dips_below_one(seeded):
    """Replaying receipts in date order, no color's running stock goes under 1."""
    running = {}
    lines = SupplierReceiptLine.objects.order_by("receipt__date", "receipt__pk", "pk")
    for variant_id, quantity in lines.values_list("variant", "quantity"):
        running[variant_id] = running.get(variant_id, 0) + quantity
        assert running[variant_id] >= 1


def test_seed_creates_a_dozen_jobs_some_closed(seeded):
    today = timezone.localdate()
    statuses = list(Job.objects.values_list("status", flat=True))

    assert 10 <= len(statuses) <= 14
    assert 2 <= statuses.count(Job.Status.CLOSED) < len(statuses) - 2
    oldest = Job.objects.aggregate(first=Min("created_at"))["first"]
    assert today - timedelta(days=200) <= timezone.localdate(oldest) <= today - timedelta(days=150)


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
    admin = UserFactory(username="admin", is_superuser=True, is_staff=True)
    UserFactory(username="dana")
    flashing = ProductVariantFactory(product__name="Shop-made flashing")
    # A receipt protects its variant and user, so reset has to clear history first.
    create_receipt(received_by=admin, supplier="Old supplier", lines=[(flashing, 3)])
    JobFactory(name="Old job", created_by=UserFactory(username="jo"))

    call_command("seed", "--reset", stdout=StringIO())
    first = snapshot()
    call_command("seed", "--reset", stdout=StringIO())
    second = snapshot()

    assert "admin" in usernames()
    assert "dana" not in usernames()
    assert not Product.objects.filter(name="Shop-made flashing").exists()
    assert not SupplierReceipt.objects.filter(supplier="Old supplier").exists()
    assert not Job.objects.filter(name="Old job").exists()
    assert "jo" not in usernames()
    assert {"manager", "user"} <= usernames()
    assert first == second
