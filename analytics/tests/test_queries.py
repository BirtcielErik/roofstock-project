from datetime import date, timedelta
from decimal import Decimal

import pytest

from analytics.queries import (
    Slice,
    job_costs,
    reorder_list,
    slice_for,
    summary,
    usage,
    weekly,
)
from inventory.tests.factories import ProductFactory, ProductVariantFactory
from orders.models import Job
from orders.services import create_order
from orders.tests.factories import JobFactory

MARCH = Slice(start=date(2026, 3, 1), end=date(2026, 3, 31))


@pytest.fixture
def march_orders(manager):
    """Shingles ($30, two colors) and vents ($8) sent to two jobs in March, with returns."""
    shingles = ProductFactory(name="Shingles", price=Decimal("30.00"))
    charcoal = ProductVariantFactory(product=shingles, color="Charcoal", quantity=500)
    pewter = ProductVariantFactory(product=shingles, color="Pewter", quantity=500)
    vent = ProductVariantFactory(
        product__name="Ridge Vent", product__price=Decimal("8.00"), color=""
    )
    smith = JobFactory(name="Smith Roof")
    jones = JobFactory(name="Jones Roof")

    def order(job, day, *lines):
        create_order(job=job, created_by=manager, lines=lines, date=date(2026, 3, day))

    order(smith, 2, (charcoal, 10), (vent, 5))  # 300 + 40
    order(smith, 9, (charcoal, -2))  # -60
    order(jones, 10, (pewter, 4))  # 120
    order(jones, 24, (vent, 3), (pewter, -1))  # 24 - 30
    order(jones, 1, (vent, 1))  # 8
    smith.status = Job.Status.CLOSED
    smith.save()
    return {"shingles": shingles, "charcoal": charcoal, "vent": vent, "smith": smith}


def test_summary_counts_orders_jobs_and_the_return_rate(march_orders):
    result = summary(MARCH)

    assert result.net_cost == Decimal("402.00")
    assert result.sent_cost == Decimal("492.00")
    assert result.returned_cost == Decimal("90.00")
    assert (result.order_count, result.jobs_supplied, result.active_jobs) == (5, 2, 1)
    assert result.return_rate == Decimal("90") / Decimal("492")


def test_summary_of_an_empty_slice_is_zero_with_no_return_rate(db):
    result = summary(MARCH)

    assert (result.net_cost, result.order_count, result.jobs_supplied) == (0, 0, 0)
    assert result.return_rate is None


def test_usage_ranks_products_by_cost_and_switches_to_colors_for_one_product(march_orders):
    rows = usage(MARCH)
    assert [(r.label, r.sent, r.returned, r.net, r.cost) for r in rows] == [
        ("Shingles", 14, 3, 11, Decimal("330.00")),
        ("Ridge Vent", 9, 0, 9, Decimal("72.00")),
    ]

    by_color = usage(Slice(MARCH.start, MARCH.end, march_orders["shingles"]))
    assert [(r.label, r.net, r.cost) for r in by_color] == [
        ("Charcoal", 8, Decimal("240.00")),
        ("Pewter", 3, Decimal("90.00")),
    ]
    assert usage(Slice(MARCH.start, MARCH.end, march_orders["vent"].product))[0].label == (
        "Standard"
    )


def test_weekly_buckets_every_week_from_the_start_including_empty_ones(march_orders):
    weeks = weekly(Slice(date(2026, 3, 1), date(2026, 4, 6)))

    assert [w.start for w in weeks] == [date(2026, 3, d) for d in (1, 8, 15, 22, 29)] + [
        date(2026, 4, 5)
    ]
    assert [w.cost for w in weeks] == [
        Decimal("348.00"),  # 1st (8) and 2nd (340)
        Decimal("60.00"),  # 9th (-60) and 10th (120)
        Decimal("0"),
        Decimal("-6.00"),  # 24th
        Decimal("0"),
        Decimal("0"),
    ]
    shingle_weeks = weekly(Slice(MARCH.start, MARCH.end, march_orders["shingles"]))
    assert [w.units for w in shingle_weeks] == [10, 2, 0, -1, 0]


def test_job_costs_rank_jobs_by_net_cost(march_orders):
    rows = job_costs(MARCH)

    assert [
        (r.name, r.is_active, r.orders, r.returned_cost, r.cost, r.last_order) for r in rows
    ] == [
        ("Smith Roof", False, 2, Decimal("60.00"), Decimal("280.00"), date(2026, 3, 9)),
        ("Jones Roof", True, 3, Decimal("30.00"), Decimal("122.00"), date(2026, 3, 24)),
    ]


def test_slice_for_each_range_ends_today():
    today = date(2026, 6, 15)

    assert slice_for("30", today=today).start == date(2026, 5, 17)
    assert slice_for("90", today=today).start == date(2026, 3, 18)
    assert slice_for("182", today=today).start == date(2025, 12, 16)
    assert slice_for("ytd", today=today).start == date(2026, 1, 1)
    assert slice_for("bogus", today=today) == slice_for("90", today=today)
    assert slice_for("30", today=today).end == today


def test_net_cost_uses_saved_prices_subtracts_returns_and_respects_the_slice(manager):
    shingles = ProductVariantFactory(product__price=Decimal("30.00"), quantity=100)
    vent = ProductVariantFactory(product__price=Decimal("8.00"), quantity=100)
    job = JobFactory()

    def order(day, *lines):
        create_order(job=job, created_by=manager, lines=lines, date=day)

    order(date(2026, 3, 1), (shingles, 10), (vent, 5))  # 300 + 40
    order(date(2026, 3, 20), (shingles, -2))  # return: -60
    order(date(2026, 2, 28), (shingles, 50))  # before the range
    order(date(2026, 4, 1), (vent, 50))  # after the range

    # A later price change must not alter past costs.
    shingles.product.price = Decimal("99.00")
    shingles.product.save()

    march = Slice(start=date(2026, 3, 1), end=date(2026, 3, 31))
    assert summary(march).net_cost == Decimal("280.00")
    assert summary(Slice(march.start, march.end, shingles.product)).net_cost == Decimal("240.00")


def test_reorder_list_flags_negative_low_and_running_out_at_the_last_8_weeks_pace(manager):
    today = date(2026, 6, 1)
    job = JobFactory()

    def color(name, stock, used=()):
        """A color left at `stock` after the (days_ago, qty) orders in `used`."""
        variant = ProductVariantFactory(
            product__name=name, color="", quantity=stock + sum(q for _, q in used)
        )
        for days_ago, qty in used:
            create_order(
                job=job,
                created_by=manager,
                lines=[(variant, qty)],
                date=today - timedelta(days=days_ago),
            )
        return variant

    # Threshold is 10 for all of them.
    negative = color("A Negative", -2)
    low = color("B Low", 10)  # exactly at threshold
    running_out = color("C Running out", 30, used=[(7, 50), (40, 46)])  # 96 / 8 = 12 a week
    color("D Healthy", 40, used=[(7, 96)])  # 40 / 12 = 3.3 weeks
    color("E Old usage only", 20, used=[(60, 500)])  # outside the 8 weeks
    color("F Returned it all", 15, used=[(10, 80), (3, -80)])  # net zero use
    archived = color("G Archived", -5)
    archived.is_active = False
    archived.save()

    rows = reorder_list(today=today)

    assert [(r.variant, r.status) for r in rows] == [
        (negative, "negative"),
        (low, "low"),
        (running_out, "running_out"),
    ]
    assert rows[2].weeks_left == Decimal("2.5")
    assert rows[2].weekly_use == Decimal("12.0")


def test_reorder_list_narrows_to_one_product(db):
    shingles = ProductFactory()
    charcoal = ProductVariantFactory(product=shingles, quantity=-1)
    ProductVariantFactory(quantity=-1)  # another product

    assert [r.variant for r in reorder_list(product=shingles)] == [charcoal]
