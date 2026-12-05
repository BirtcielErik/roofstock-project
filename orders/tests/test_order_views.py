import re
from datetime import date
from decimal import Decimal

import pytest
from django.db.models import ProtectedError
from django.urls import reverse

from accounts.tests.factories import UserFactory
from inventory.tests.factories import ProductVariantFactory
from orders.models import MaterialOrder
from orders.services import create_order
from orders.tests.factories import JobFactory

NEW = reverse("orders:order_create")
LIST = reverse("orders:order_list")
ADD_LINE = reverse("orders:order_line")
PRICE = Decimal("42.37")  # distinctive, so a leak is easy to spot in HTML


def form_data(job, *lines, total_forms=None):
    """POST data for the order form. ``lines`` are ``(variant_pk, qty)``; None skips a row."""
    data = {
        "job": "" if job is None else str(job.pk),
        "lines-TOTAL_FORMS": str(total_forms if total_forms is not None else len(lines)),
        "lines-INITIAL_FORMS": "0",
        "lines-MIN_NUM_FORMS": "0",
        "lines-MAX_NUM_FORMS": "100",
    }
    for i, line in enumerate(lines):
        if line is None:
            continue  # a row removed in the browser
        variant_pk, quantity = line
        data[f"lines-{i}-variant"] = "" if variant_pk is None else str(variant_pk)
        data[f"lines-{i}-quantity"] = str(quantity)
    return data


@pytest.fixture
def job(db):
    return JobFactory(name="Smith Roof", customer="Pat Smith")


@pytest.fixture
def shingles(db):
    return ProductVariantFactory(
        product__name="Shingles", product__price=PRICE, color="Charcoal", quantity=20
    )


@pytest.fixture
def order(job, shingles, warehouse_user):
    return create_order(job=job, created_by=warehouse_user, lines=[(shingles, 5)]).order


def detail_url(order):
    return reverse("orders:order_detail", args=[order.pk])


def edit_url(order):
    return reverse("orders:order_edit", args=[order.pk])


# ----- Access -----


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["manager", "warehouse", "crew_leader"])
def test_every_employee_can_use_every_order_page(client, order, role):
    client.force_login(UserFactory(role=role))

    for url in (LIST, NEW, ADD_LINE, detail_url(order), edit_url(order)):
        assert client.get(url).status_code == 200, url


def test_anonymous_users_are_sent_to_login(client, order):
    for url in (LIST, NEW, ADD_LINE, detail_url(order), edit_url(order)):
        response = client.get(url)
        assert response.status_code == 302
        assert response.url.startswith(reverse("login"))


def test_navbar_links_to_orders(client, crew_leader):
    client.force_login(crew_leader)

    html = client.get(LIST).content.decode()

    assert f'href="{LIST}"' in html


# ----- Prices are manager-only -----


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["warehouse", "crew_leader"])
def test_non_managers_never_see_prices(client, order, shingles, role):
    client.force_login(UserFactory(role=role))
    add_line = client.get(ADD_LINE, {"lines-TOTAL_FORMS": "1"})
    rerendered = client.post(NEW, form_data(None, (shingles.pk, 3)))  # error: no job

    for response in (
        client.get(LIST),
        client.get(NEW),
        client.get(detail_url(order)),
        client.get(edit_url(order)),
        add_line,
        rerendered,
    ):
        html = response.content.decode()
        assert "42.37" not in html, response.request["PATH_INFO"]
        assert "211.85" not in html  # 5 × 42.37
        assert "Price / unit" not in html and "data-price" not in html


def test_managers_see_saved_prices_and_totals(client, manager, order, shingles):
    client.force_login(manager)
    shingles.product.price = Decimal("50.00")
    shingles.product.save()

    for url in (LIST, detail_url(order)):
        html = client.get(url).content.decode()
        assert "$211.85" in html, url  # the saved price, not today's
    edit = client.get(edit_url(order)).content.decode()
    assert "$42.37" in edit and "$50.00" not in edit
    assert '"price": "42.37"' in edit  # saved price for line-entry.js


# ----- Create -----


def test_form_page_shows_job_picker_one_line_and_sign_help(client, warehouse_user):
    client.force_login(warehouse_user)

    html = client.get(NEW).content.decode()

    assert 'name="job"' in html and 'type="hidden"' in html
    assert 'hx-get="' + reverse("orders:job_search") in html
    assert 'name="lines-0-variant"' in html and 'name="lines-1-variant"' not in html
    assert "<strong>positive</strong> quantity <strong>sends</strong>" in html
    assert "<strong>return</strong>" in html
    assert 'hx-get="' + ADD_LINE in html


def test_saving_updates_stock_and_shows_before_and_after_once(client, warehouse_user, job):
    client.force_login(warehouse_user)
    charcoal = ProductVariantFactory(product__name="Shingles", color="Charcoal", quantity=10)
    vent = ProductVariantFactory(product__name="Ridge Vent", color="", quantity=2)

    response = client.post(NEW, form_data(job, (charcoal.pk, 4), (vent.pk, -3)), follow=True)

    order = MaterialOrder.objects.get()
    assert response.redirect_chain[-1][0] == detail_url(order)
    assert (order.job, order.created_by) == (job, warehouse_user)
    charcoal.refresh_from_db()
    vent.refresh_from_db()
    assert (charcoal.quantity, vent.quantity) == (6, 5)

    html = response.content.decode()
    assert f"Order #{order.pk} saved for Smith Roof" in html
    changes = [c.split() for c in _cells(html, 'data-testid="stock-change"')]
    assert changes == [["10", "→", "6"], ["2", "→", "5"]]
    assert 'data-testid="return-badge"' in html

    again = client.get(detail_url(order)).content.decode()
    assert 'data-testid="stock-change"' not in again


def test_sending_past_zero_saves_with_a_warning(client, warehouse_user, job):
    client.force_login(warehouse_user)
    vent = ProductVariantFactory(product__name="Ridge Vent", color="", quantity=2)

    response = client.post(NEW, form_data(job, (vent.pk, 5)), follow=True)

    vent.refresh_from_db()
    assert vent.quantity == -3
    html = response.content.decode()
    assert "alert-warning" in html
    assert "Ridge Vent: this leaves stock at -3." in html


def test_archived_colors_can_be_sent_and_returned(client, warehouse_user, job):
    client.force_login(warehouse_user)
    archived = ProductVariantFactory(quantity=5, is_active=False)
    retired = ProductVariantFactory(quantity=5, product__is_active=False)

    client.post(NEW, form_data(job, (archived.pk, 2), (retired.pk, -1)))

    archived.refresh_from_db()
    retired.refresh_from_db()
    assert (archived.quantity, retired.quantity) == (3, 6)


@pytest.mark.parametrize(
    ("make_job", "lines", "message"),
    [
        pytest.param(lambda: None, lambda v: [(v.pk, 3)], "Choose a job.", id="no job"),
        pytest.param(
            lambda: JobFactory(name="Done Roof", closed=True),
            lambda v: [(v.pk, 3)],
            "Done Roof is closed. Pick an active job",
            id="closed job",
        ),
        pytest.param(
            lambda: JobFactory(), lambda v: [(v.pk, 0)], "Quantity can&#x27;t be zero.", id="zero"
        ),
        pytest.param(
            lambda: JobFactory(),
            lambda v: [(v.pk, "1.5")],
            "Enter a whole number.",
            id="fractional",
        ),
        pytest.param(
            lambda: JobFactory(), lambda v: [(None, 5)], "Choose a product.", id="no product"
        ),
        pytest.param(
            lambda: JobFactory(),
            lambda v: [(v.pk, 5), (v.pk, -2)],
            "This color is already on another line.",
            id="duplicate",
        ),
        pytest.param(
            lambda: JobFactory(), lambda v: [("", "")], "Add at least one line.", id="no lines"
        ),
    ],
)
def test_bad_input_shows_inline_errors_and_saves_nothing(
    client, warehouse_user, make_job, lines, message
):
    client.force_login(warehouse_user)
    variant = ProductVariantFactory(quantity=10)

    response = client.post(NEW, form_data(make_job(), *lines(variant)))

    assert response.status_code == 200
    assert message in response.content.decode()
    assert not MaterialOrder.objects.exists()
    variant.refresh_from_db()
    assert variant.quantity == 10


def test_rerendered_form_keeps_picked_job_color_and_values(client, warehouse_user, job):
    client.force_login(warehouse_user)
    variant = ProductVariantFactory(product__name="Timberline HDZ", color="Barkwood")

    html = client.post(NEW, form_data(job, (variant.pk, 0))).content.decode()

    assert f'name="job" value="{job.pk}"' in html
    assert "Smith Roof" in html and "Pat Smith" in html
    assert "Timberline HDZ" in html and "Barkwood" in html
    assert 'value="0"' in html


def test_rerendered_form_shows_a_picked_closed_job_with_its_badge(client, warehouse_user):
    client.force_login(warehouse_user)
    closed = JobFactory(name="Done Roof", closed=True)

    html = client.post(NEW, form_data(closed, (ProductVariantFactory().pk, 3))).content.decode()

    assert "Done Roof" in html
    assert 'data-testid="job-closed-badge"' in html


def test_add_line_returns_the_next_row_and_bumps_the_form_count(client, warehouse_user):
    client.force_login(warehouse_user)

    html = client.get(ADD_LINE, {"lines-TOTAL_FORMS": "3"}).content.decode()

    assert "data-line-row" in html and "↩ Return" in html
    assert 'name="lines-3-variant"' in html and 'name="lines-3-quantity"' in html
    assert 'id="id_lines-TOTAL_FORMS"' in html and 'value="4"' in html
    assert 'hx-swap-oob="true"' in html


# ----- List and detail -----


def test_list_shows_orders_newest_first_with_sent_and_returned(client, manager, job):
    client.force_login(manager)
    a = ProductVariantFactory(product__price=Decimal("10.00"))
    b = ProductVariantFactory(product__price=Decimal("4.00"))
    old = create_order(job=job, created_by=manager, date=date(2026, 1, 5), lines=[(a, 2)])
    new = create_order(
        job=JobFactory(name="Jones Roof"),
        created_by=manager,
        date=date(2026, 3, 9),
        lines=[(a, 6), (b, -5)],
    )

    response = client.get(LIST)
    html = response.content.decode()

    assert [o.pk for o in response.context["page"]] == [new.order.pk, old.order.pk]
    assert "Jones Roof" in html and "Smith Roof" in html
    assert "↩ 5" in html
    assert "$40.00" in html  # 6 × 10 − 5 × 4
    assert "$20.00" in html


def test_list_is_paginated_25_per_page(client, warehouse_user, job):
    client.force_login(warehouse_user)
    variant = ProductVariantFactory()
    for _ in range(27):
        create_order(job=job, created_by=warehouse_user, lines=[(variant, 1)])

    assert len(client.get(LIST).context["page"].object_list) == 25
    assert len(client.get(LIST, {"page": 2}).context["page"].object_list) == 2


def test_detail_shows_job_lines_and_returns(client, warehouse_user, job):
    client.force_login(warehouse_user)
    hickory = ProductVariantFactory(
        product__name="Timberline HDZ", color="Hickory", is_active=False
    )
    order = create_order(job=job, created_by=warehouse_user, lines=[(hickory, -2)]).order

    html = client.get(detail_url(order)).content.decode()

    assert "Smith Roof" in html and "Pat Smith" in html
    assert "Timberline HDZ" in html and "Hickory" in html
    assert 'data-testid="archived-badge"' in html
    assert 'data-testid="return-badge"' in html
    assert f'href="{edit_url(order)}"' in html
    assert "Not edited since it was entered." in html


def test_orders_cannot_be_deleted(client, warehouse_user, order):
    client.force_login(warehouse_user)

    html = client.get(detail_url(order)).content.decode()

    assert ">Delete<" not in html
    for method in (client.post, client.put, client.patch, client.delete):
        assert method(detail_url(order)).status_code == 405
    assert MaterialOrder.objects.filter(pk=order.pk).exists()


def test_jobs_and_colors_with_orders_cannot_be_deleted(order, job, shingles):
    with pytest.raises(ProtectedError):
        job.delete()
    with pytest.raises(ProtectedError):
        shingles.delete()


def test_missing_order_is_404(client, warehouse_user):
    client.force_login(warehouse_user)

    assert client.get(reverse("orders:order_detail", args=[999])).status_code == 404
    assert client.get(reverse("orders:order_edit", args=[999])).status_code == 404


# ----- Edit -----


def test_edit_page_starts_filled_in_from_the_order(client, crew_leader, order, shingles, job):
    client.force_login(crew_leader)

    html = client.get(edit_url(order)).content.decode()

    assert html.count("data-line-row") == 1  # the saved line, no extra blank row
    assert f'name="lines-0-variant" value="{shingles.pk}"' in html
    assert 'name="lines-0-quantity" value="5"' in html
    assert f'name="job" value="{job.pk}"' in html and "Smith Roof" in html
    assert 'data-testid="edit-help"' in html
    assert '"qty": 5' in html  # saved quantity for the "leaves stock at" hint


def test_on_hand_column_is_shown_on_new_orders_but_not_on_edits(client, warehouse_user, order):
    client.force_login(warehouse_user)

    new_html = client.get(reverse("orders:order_create")).content.decode()
    edit_html = client.get(edit_url(order)).content.decode()
    added_html = client.get(ADD_LINE, {"lines-TOTAL_FORMS": "1", "editing": "1"}).content.decode()

    assert "On hand</th>" in new_html
    assert "On hand</th>" not in edit_html
    assert f"{ADD_LINE}?editing=1" in edit_html  # added rows hide it too
    for html in (edit_html, added_html):
        assert 'class="text-right tabular-nums align-top hidden" data-on-hand' in html


def test_any_employee_can_edit_and_the_edit_is_logged(client, crew_leader, order, shingles):
    client.force_login(crew_leader)
    other_job = JobFactory(name="Jones Roof")
    drip = ProductVariantFactory(product__name="Drip Edge", color="", quantity=10)

    response = client.post(
        edit_url(order), form_data(other_job, (shingles.pk, 8), (drip.pk, -2)), follow=True
    )

    order.refresh_from_db()
    shingles.refresh_from_db()
    drip.refresh_from_db()
    assert order.job == other_job
    assert (shingles.quantity, drip.quantity) == (12, 12)  # 15 − 3 more sent; 10 + 2 back
    html = response.content.decode()
    assert f"Order #{order.pk} updated" in html
    assert [c.split() for c in _cells(html, 'data-testid="stock-change"')] == [
        ["15", "→", "12"],
        ["10", "→", "12"],
    ]
    assert 'data-testid="edit-history"' in html
    assert "Job: Smith Roof → Jones Roof" in html
    assert "Shingles — Charcoal: +5 → +8" in html
    assert "Added Drip Edge: -2" in html
    assert order.edits.get().edited_by == crew_leader


def test_removing_a_saved_line_puts_its_stock_back(client, warehouse_user, job):
    client.force_login(warehouse_user)
    a = ProductVariantFactory(quantity=10)
    b = ProductVariantFactory(quantity=10)
    order = create_order(job=job, created_by=warehouse_user, lines=[(a, 3), (b, 7)]).order

    client.post(edit_url(order), form_data(job, (a.pk, 3), None, total_forms=2))

    b.refresh_from_db()
    assert b.quantity == 10
    assert list(order.lines.values_list("variant_id", flat=True)) == [a.pk]


def test_saving_an_edit_with_no_changes_says_so(client, warehouse_user, order, job, shingles):
    client.force_login(warehouse_user)

    html = client.post(edit_url(order), form_data(job, (shingles.pk, 5)), follow=True)

    assert "Nothing changed" in html.content.decode()
    assert not order.edits.exists()


def test_order_on_a_closed_job_cannot_be_edited_until_reopened(
    client, warehouse_user, order, job, shingles
):
    client.force_login(warehouse_user)
    job.status = job.Status.CLOSED
    job.save()

    detail = client.get(detail_url(order)).content.decode()
    response = client.post(edit_url(order), form_data(job, (shingles.pk, 9)))

    assert 'data-testid="job-closed-note"' in detail
    assert response.status_code == 200
    assert "Smith Roof is closed" in response.content.decode()
    assert order.lines.get().quantity == 5
    shingles.refresh_from_db()
    assert shingles.quantity == 15


def test_bad_edit_shows_errors_and_changes_nothing(client, warehouse_user, order, job, shingles):
    client.force_login(warehouse_user)

    response = client.post(edit_url(order), form_data(job, (shingles.pk, 0)))

    assert response.status_code == 200
    assert "Quantity can&#x27;t be zero." in response.content.decode()
    assert order.lines.get().quantity == 5
    assert not order.edits.exists()


def _cells(html, marker):
    """Text of each element carrying ``marker``, with tags stripped."""
    cells = []
    for match in re.finditer(rf"<td[^>]*{re.escape(marker)}[^>]*>(.*?)</td>", html, re.S):
        cells.append(re.sub(r"<[^>]+>", " ", match.group(1)).strip())
    return cells
