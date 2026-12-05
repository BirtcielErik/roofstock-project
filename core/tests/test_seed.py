from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.db.models import Count, Max, Min, Sum
from django.utils import timezone

from accounts.models import User
from accounts.tests.factories import UserFactory
from analytics import queries as analytics
from core import seed
from inventory.models import Product, ProductVariant, SupplierReceipt, SupplierReceiptLine
from inventory.services import create_receipt
from inventory.swatches import SWATCHES
from inventory.tests.factories import ProductVariantFactory
from orders.models import Job, MaterialOrder, MaterialOrderEdit, MaterialOrderLine
from orders.services import create_order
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
        sorted(
            MaterialOrderLine.objects.values_list(
                "order__date",
                "order__job__name",
                "order__created_by__username",
                "variant__product__name",
                "variant__color",
                "quantity",
                "unit_price",
            )
        ),
        sorted(MaterialOrderEdit.objects.values_list("order__job__name", "changes")),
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


def _totals(lines):
    return dict(
        lines.values("variant").annotate(total=Sum("quantity")).values_list("variant", "total")
    )


def test_every_colors_stock_equals_its_receipt_lines_minus_its_order_lines(seeded):
    received = _totals(SupplierReceiptLine.objects)
    ordered = _totals(MaterialOrderLine.objects)

    assert ordered  # orders really moved stock
    for variant in ProductVariant.objects.all():
        expected = received.get(variant.pk, 0) - ordered.get(variant.pk, 0)
        assert variant.quantity == expected, str(variant)


def test_seed_creates_six_months_of_orders_and_returns(seeded):
    today = timezone.localdate()
    orders = MaterialOrder.objects.all()
    span = orders.aggregate(first=Min("date"), last=Max("date"))

    assert orders.count() >= 25
    assert today - timedelta(days=185) <= span["first"] <= today - timedelta(days=150)
    assert span["last"] == today
    returns = orders.filter(lines__quantity__lt=0).distinct()
    assert returns.count() >= 8
    # Closed jobs keep their orders, late returns included.
    assert returns.filter(job__status=Job.Status.CLOSED).exists()
    assert set(orders.values_list("created_by__username", flat=True)) == {"manager", "user"}
    # Every order line carries its product's price, so Analytics has costs.
    for line in MaterialOrderLine.objects.select_related("variant__product"):
        assert line.unit_price == line.variant.product.price
    # A couple of orders show an edit in their history.
    assert 1 <= MaterialOrderEdit.objects.count() <= 3
    for edit in MaterialOrderEdit.objects.all():
        assert edit.changes and "→" in edit.changes[0]


def test_every_order_is_dated_after_its_job_started(seeded):
    for order in MaterialOrder.objects.select_related("job"):
        assert order.date >= timezone.localdate(order.job.created_at), order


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
    """Replaying receipts and orders in date order (receipts first on a shared day, as the
    seed plans them), no color's running stock goes under 1."""
    moves = [
        (day, 0, pk, variant, quantity)
        for day, pk, variant, quantity in SupplierReceiptLine.objects.values_list(
            "receipt__date", "pk", "variant", "quantity"
        )
    ] + [
        (day, 1, pk, variant, -quantity)
        for day, pk, variant, quantity in MaterialOrderLine.objects.values_list(
            "order__date", "pk", "variant", "quantity"
        )
    ]
    running = {}
    for _, _, _, variant_id, quantity in sorted(moves):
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
    old_job = JobFactory(name="Old job", created_by=UserFactory(username="jo"))
    # An order protects its job, variant and author too.
    create_order(job=old_job, created_by=UserFactory(username="kim"), lines=[(flashing, 1)])

    call_command("seed", "--reset", stdout=StringIO())
    first = snapshot()
    call_command("seed", "--reset", stdout=StringIO())
    second = snapshot()

    assert "admin" in usernames()
    assert "dana" not in usernames()
    assert not Product.objects.filter(name="Shop-made flashing").exists()
    assert not SupplierReceipt.objects.filter(supplier="Old supplier").exists()
    assert not Job.objects.filter(name="Old job").exists()
    assert "jo" not in usernames() and "kim" not in usernames()
    assert {"manager", "user"} <= usernames()
    assert first == second


def test_seeded_history_fills_every_analytics_figure(seeded):
    """Every range has costs, returns, jobs and weekly activity, and some colors need reordering."""
    for range_key in analytics.RANGES:
        s = analytics.slice_for(range_key)
        totals = analytics.summary(s)
        assert totals.net_cost > 0
        assert totals.returned_cost > 0
        assert totals.order_count > 0 and totals.jobs_supplied > 0
        assert len(analytics.usage(s)) > 1
        assert len(analytics.job_costs(s)) > 1
        assert sum(w.cost > 0 for w in analytics.weekly(s)) > 1
    assert analytics.reorder_list()
