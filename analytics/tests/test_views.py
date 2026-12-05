import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from inventory.tests.factories import ProductVariantFactory
from orders.services import create_order
from orders.tests.factories import JobFactory

URL = reverse("analytics:dashboard")


def charts(response):
    html = response.content.decode()
    start = html.index('<script id="analytics-charts" type="application/json">') + len(
        '<script id="analytics-charts" type="application/json">'
    )
    return json.loads(html[start : html.index("</script>", start)])


@pytest.fixture
def recent_orders(manager):
    """Shingles used 40 days ago (outside 30 days) and 5 days ago; vents 5 days ago."""
    today = timezone.localdate()
    charcoal = ProductVariantFactory(
        product__name="Shingles", product__price=Decimal("30.00"), color="Charcoal", quantity=200
    )
    vent = ProductVariantFactory(
        product__name="Ridge Vent", product__price=Decimal("8.00"), color="", quantity=200
    )
    job = JobFactory(name="Smith Roof")
    create_order(job=job, created_by=manager, lines=[(charcoal, 10)], date=today - timedelta(40))
    create_order(
        job=job, created_by=manager, lines=[(charcoal, 2), (vent, 5)], date=today - timedelta(5)
    )
    return {"charcoal": charcoal, "vent": vent}


def test_non_managers_get_403_and_anonymous_users_go_to_login(client, warehouse_user, crew_leader):
    response = client.get(URL)
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))

    for user in (warehouse_user, crew_leader):
        client.force_login(user)
        assert client.get(URL).status_code == 403


def test_dashboard_renders_tiles_panels_and_chart_data(client, manager, recent_orders):
    client.force_login(manager)

    response = client.get(URL)  # default: last 90 days, all products

    assert response.status_code == 200
    html = response.content.decode()
    assert "Analytics</h1>" in html
    assert "$400.00" in html  # 12 × $30 + 5 × $8
    for title in (
        "Top products by material cost",
        "Net material cost per week",
        "Material cost per job (top 10)",
        "Reorder list",
    ):
        assert title in html
    data = charts(response)
    assert data["usage"]["format"] == "usd"
    assert data["usage"]["labels"] == ["Shingles", "Ridge Vent"]
    assert data["usage"]["values"] == [360.0, 40.0]
    assert data["jobs"]["labels"] == ["Smith Roof"]
    assert len(data["trend"]["labels"]) == 13  # 90 days in 7-day weeks


def test_range_changes_every_figure(client, manager, recent_orders):
    client.force_login(manager)

    response = client.get(URL, {"range": "30"})

    html = response.content.decode()
    assert "$100.00" in html  # only the order 5 days ago: 2 × $30 + 5 × $8
    assert "$400.00" not in html
    assert charts(response)["usage"]["values"] == [60.0, 40.0]
    assert charts(response)["jobs"]["values"] == [100.0]
    assert 'value="30" aria-label="Last 30 days" checked' in html


def test_one_product_switches_charts_to_units_and_colors(client, manager, recent_orders):
    shingles = recent_orders["charcoal"].product
    client.force_login(manager)

    response = client.get(URL, {"product": shingles.pk})

    data = charts(response)
    assert all(data[k]["format"] == "units" for k in ("usage", "trend", "jobs"))
    assert data["usage"]["unit"] == "bundles"
    assert (data["usage"]["labels"], data["usage"]["values"]) == (["Charcoal"], [12])
    assert data["jobs"]["values"] == [12]
    assert sum(data["trend"]["values"]) == 12
    assert "Net bundles used by color" in response.content.decode()


def test_reorder_panel_ignores_the_date_range(client, manager):
    ProductVariantFactory(product__name="Ice Shield", color="", quantity=-3)
    client.force_login(manager)

    for range_key in ("30", "ytd"):
        html = client.get(URL, {"range": range_key}).content.decode()
        assert "Ice Shield" in html
        assert 'data-testid="badge-negative"' in html


def test_unknown_filter_values_fall_back_to_the_defaults(client, manager, recent_orders):
    client.force_login(manager)

    response = client.get(URL, {"range": "forever", "product": "abc"})

    assert response.status_code == 200
    assert 'value="90" aria-label="Last 90 days" checked' in response.content.decode()
    assert charts(response)["usage"]["format"] == "usd"


def test_empty_dashboard_renders(client, manager):
    client.force_login(manager)

    response = client.get(URL)

    assert response.status_code == 200
    html = response.content.decode()
    assert "No orders in this range." in html
    assert "Nothing needs reordering." in html
