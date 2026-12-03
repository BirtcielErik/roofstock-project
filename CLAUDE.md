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
- Only two service functions change stock (create material order, create supplier receipt). Web, API, and seed all go through them.
- Orders and receipts are permanent (no edit/delete); order and receipt lines are the history — no separate ledger model. History foreign keys use protect-on-delete; products and variants are archived, not deleted.
- Everything requires login. Price (supplier cost) is manager-only and must be removed from both templates and API serializers for non-managers.
- Test factories are for tests only and are kept separate from the `seed` command.

## References

- Requirements: `prd/roofstock.md`
- Phased implementation plan: `plans/roofstock.md`
- UI prototypes: `prototypes/material-order-ui.html`, `prototypes/analytics-ui.html`
