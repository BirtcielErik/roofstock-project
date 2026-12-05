# RoofStock

Internal, login-only Django app that tracks roofing material inventory per product color for a roofing company.

## Stack

- Python managed with **uv**; Django, Django REST Framework, SQLite.
- Ruff (lint + format), pytest + pytest-django + factory-boy, drf-spectacular.
- Tailwind + DaisyUI 5 (Business theme) via Tailwind's standalone CLI through a Python wrapper — no Node. Compiled CSS is not committed.
- HTMX and Chart.js are vendored as static files.

## Architecture

- Apps: `accounts`, `inventory`, `orders`, `analytics`, `api`, `core`. Dependencies flow `orders` → `inventory` → `accounts`; `api` and `analytics` only read from the others.
- Custom user model with a `role` field; it must exist before the first migration.
- Only the stock services change stock (create and update material order; create and update supplier receipt). Web, API, and seed all go through them.
- Orders and receipts can be edited but never deleted. Update services replace the full line set, move stock by the difference, and log an edit entry (`MaterialOrderEdit` / `SupplierReceiptEdit`). Edited order lines keep their price snapshot. Order and receipt lines are the history (each color's stock equals its receipt lines minus its order lines) — no separate ledger model. History foreign keys use protect-on-delete; products and variants are archived, not deleted.
- Everything requires login. Price (supplier cost) is manager-only and must be removed from both templates and API serializers for non-managers.
- Test factories are for tests only and are kept separate from the `seed` command.

## File map

- Stock services: `inventory/services.py` (`create_receipt`, `update_receipt`, `validate_lines`); `orders/services.py` (`create_order`, `update_order`; + sends, − returns; closed jobs refused).
- Material orders: `orders/views.py` (list, detail, create/edit through `order_form_page`; prices manager-only); order line row `orders/_order_line.html` (on-hand hidden when editing); job picker JS `core/static/js/job-picker.js`.
- Forms: `<app>/forms.py`. The receipt line formset (`LineForm`, `LineFormSet`) is the pattern for line entry.
- Line-entry UI: `inventory/templates/inventory/_receipt_line.html` (+ `_receipt_line_added.html` for the HTMX "Add line" row and out-of-band TOTAL_FORMS), `_variant_label.html`, `_swatch.html`, `_variant_options.html`. Row behavior is in `core/static/js/line-entry.js`.
- Inventory list: `inventory_list` in `inventory/views.py` (URL params `q`, `sort`, `low`, `archived`, `page`; HTMX requests get `_inventory_results.html`). Filter forms marked `data-url-state` are reset from the URL after Back/Forward by `core/static/js/url-state.js`. Stock status badge (icon + label, Negative beats Low): `inventory/_stock_badge.html`.
- Jobs: `orders/models.py` (`Job`; names normalized by `normalize_name`, unique on `Lower(name)`), `orders/views.py` (`job_list` follows the inventory-list pattern: URL params `q`, `status`, `sort`, `page`; HTMX requests get `_job_results.html`; create/edit; manager-only POST close/reopen honoring a safe `next`). Job type-ahead for the order form: `job_search` → `orders/_job_options.html` (active jobs only, `data-job-option`/`data-job-id`).
- Analytics (managers only, no models): figures in `analytics/queries.py` (`Slice`, `slice_for`, `summary`, `usage`, `weekly`, `job_costs`, `reorder_list`; reorder always uses the last 8 weeks). `dashboard` in `analytics/views.py` (URL params `range`, `product`; plain GET reloads) passes chart data via `json_script`; `core/static/js/analytics.js` draws Chart.js (vendored `chart.umd.min.js`) and runs the Chart/Table toggles.
- REST API (`/api/v1/`, token + session auth, 401 for anonymous): `api/views.py` (`MeView`, viewsets for variants (read-only; `low`, `include_archived`), jobs (manager-only `close`/`reopen` actions), orders, receipts (manager-only); `WarningsOnWriteMixin` gives create/PUT/PATCH with `warnings` and no delete), `api/serializers.py` (writes call the stock services; service errors → 400 `non_field_errors`; `ManagerOnlyFieldsMixin` drops price fields for non-managers). DRF views skip `LoginRequiredMiddleware` on their own; the docs at `/api/schema/` and `/api/docs/` are wrapped in `login_required` in `config/urls.py`.
- Shared templates: `core/templates/core/base.html`, `_navbar.html`. Money filter: `core/templatetags/money.py` (`usd`).
- Tests: `<app>/tests/`. Factories in `accounts/tests/factories.py` and `inventory/tests/factories.py`; `manager` / `warehouse_user` / `crew_leader` fixtures in the root `conftest.py`.

## Commands

- Build CSS: `uv run python manage.py tailwind build` (or `watch`); DaisyUI is vendored at `tailwind/daisyui.mjs`.
- Run: `uv run python manage.py migrate` then `uv run python manage.py runserver`.
- Demo data: `uv run python manage.py seed` (`--reset` to rebuild; superusers kept). Demo data lives in `core/seed.py`.
- Lint/format: `uv run ruff check .` and `uv run ruff format --check .`
- Tests: `uv run pytest`

## Conventions

- Login is enforced by `LoginRequiredMiddleware`; mark public views `@login_not_required`.
- Manager-only views use `accounts.permissions.manager_required` / `ManagerRequiredMixin` (403 for non-managers). Access follows `User.role`, not `is_superuser`.

## References

- Requirements: `prd/roofstock.md`
- Phased implementation plan: `plans/roofstock.md`
- UI prototypes: `prototypes/material-order-ui.html`, `prototypes/analytics-ui.html`
