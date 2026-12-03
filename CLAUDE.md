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
