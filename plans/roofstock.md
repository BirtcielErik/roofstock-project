# Plan: RoofStock — Roofing Inventory Management

> Source PRD: [prd/roofstock.md](../prd/roofstock.md)

## Architectural decisions

Durable decisions that apply across all phases:

- **Stack**: uv, Django, DRF, SQLite, Ruff, pytest + pytest-django + factory-boy, drf-spectacular. Tailwind + DaisyUI 5 (Business theme) via the standalone CLI and a Python wrapper (no Node, compiled CSS not committed). HTMX and Chart.js vendored as static files.
- **Apps and dependency direction**: `accounts` ← `inventory` ← `orders`; `analytics` and `api` only read from the others; `core` holds base templates, the navbar, shared HTMX partials and the `seed` command.
- **URLs** (integer pks, no slugs; every app's URLs are namespaced):
  - `/` → redirects to the inventory list
  - `/accounts/login/`, `/accounts/logout/`, `/accounts/password_change/` (Django built-in auth views)
  - `/admin/` (Django admin; staff only)
  - `inventory:` `/inventory/` (list), `/inventory/products/new/`, `/inventory/products/<pk>/edit/`, `/inventory/variants/search/` (type-ahead partial), `/inventory/receipts/`, `/inventory/receipts/new/`, `/inventory/receipts/new/line/` (HTMX "Add line" partial), `/inventory/receipts/<pk>/`, `/inventory/receipts/<pk>/edit/`
  - `orders:` `/jobs/`, `/jobs/new/`, `/jobs/<pk>/edit/`, `/jobs/<pk>/close/`, `/jobs/<pk>/reopen/`, `/jobs/search/` (type-ahead partial), `/orders/`, `/orders/new/`, `/orders/<pk>/`, `/orders/<pk>/edit/`
  - `analytics:` `/analytics/`
  - `api:` `/api/v1/auth/token/`, `/api/v1/me/`, `/api/v1/variants/`, `/api/v1/jobs/` (+ `close/`, `reopen/` actions), `/api/v1/orders/`, `/api/v1/receipts/`; docs at `/api/schema/` and `/api/docs/`
- **Models** (owning app):
  - `accounts.User`: custom user (created before the first migration), `role` ∈ manager / warehouse / crew_leader; deactivated, never deleted.
  - `inventory.Product`: name, unit (bundle / roll / box / piece / each), price, low-stock threshold (default 10), active.
  - `inventory.ProductVariant`: FK Product; color (blank = single color); stored quantity (may be negative); active.
  - `inventory.SupplierReceipt`: date, supplier (text), reference #, notes, type (Delivery / Opening balance / Stock count adjustment), received_by FK User. `inventory.SupplierReceiptLine`: FK receipt, FK variant, non-zero qty; unique (receipt, variant). `inventory.SupplierReceiptEdit`: FK receipt, edited_by FK User, edited_at, changes (readable list).
  - `orders.Job`: name (trimmed, case-insensitive unique), customer, status (Active / Closed), created_at, created_by FK User.
  - `orders.MaterialOrder`: FK Job, created_at, created_by. `orders.MaterialOrderLine`: FK order, FK variant, non-zero qty (+ sent / − returned), unit price snapshot; unique (order, variant). `orders.MaterialOrderEdit`: FK order, edited_by FK User, edited_at, changes (readable list).
  - History FKs use `PROTECT`. No ledger model: order and receipt lines are the history.
- **Stock changes**: only the stock services change stock (create and update receipt in `inventory`, create and update order in `orders`). The web, the API and the seed command all call them. Each runs in one transaction with database-level atomic increments, accepts an optional date, and returns non-blocking warnings. Updates replace the full line set, move stock by the difference, lock the record being edited, and log an edit entry; orders and receipts are never deleted.
- **Auth/authorization**: login required everywhere. A role helper on `User` (is manager) drives a reusable manager-only guard for views and a DRF permission class. Anonymous users are redirected to login on the web and get 401 from the API. Non-managers get 403. Price fields are removed from templates and from serializers for non-managers.
- **Seed**: `seed` lives in `core` and grows phase by phase. Each phase that adds a model or service also extends the seed, so the site always shows realistic data. It uses a fixed random seed and is separate from the test factories.
- **Testing**: TDD for service functions; factories for tests only; permission, price-leak, and smoke tests for every page added; seed tests updated whenever the seed grows.

---

## Phase 1: Project skeleton, login, and navbar shell

**User stories**: 1, 2, 3, 4

### What to build

A running Django project managed with uv, with Ruff and pytest wired up, the Tailwind/DaisyUI build working through the Python wrapper, and HTMX vendored. The custom `User` model with `role` exists from the very first migration and is manageable in Django admin (create users, set roles, reset passwords, deactivate). Login, logout and change-password pages work. Every page requires login. The base template shows the top navbar: Inventory, Jobs and Material Orders for everyone; Supplier Receipts and Analytics only for managers; Admin only for staff; a user menu showing name and role, with logout and change password. A placeholder Inventory page sits behind login, and the manager-only guard exists and is tested.

### Acceptance criteria

- [ ] `uv run` commands start the dev server, run Ruff lint/format checks, run pytest, and build the CSS.
- [ ] `AUTH_USER_MODEL` points at the custom user; the role can be set in admin, and users can be deactivated there.
- [ ] Anonymous requests to any page redirect to login; after login the user lands on the inventory page.
- [ ] Users can change their own password; logout works.
- [ ] Manager-only navbar items are hidden for warehouse and crew-leader users; the Admin link is shown only to staff.
- [ ] A test-only manager-guarded view returns 403 for non-managers and redirects anonymous users.

---

## Phase 2: Products, colors, read-only inventory list, and the seed command

**User stories**: 5 (basic), 8, 37 (accounts and products), 38

### What to build

`Product` and `ProductVariant` models, registered in admin. The inventory page lists one row per variant, sorted by product then color. The product name appears once per group, with a color swatch for each variant. Columns show unit, on-hand count and threshold, and price for managers only. Archived products and variants are excluded.

The `seed` command is introduced here. It creates `manager` (staff, manager role) and `user` (warehouse role) accounts and prints the demo password. It adds about 30 curated roofing products, some with several colors, including one archived color and a few colors below threshold. A fixed random seed makes runs repeatable. It refuses to run on existing data unless a reset flag is passed, and the reset never deletes superusers. **Temporary:** stock counts are set directly on variants because the receipt service doesn't exist yet. Phase 3 replaces this.

### Acceptance criteria

- [ ] Product/variant fields, defaults, and choices match the data model; a blank color means single-color.
- [ ] The inventory list shows one row per active variant, grouped under its product with swatches.
- [ ] Managers see price; the price value never appears in the HTML for non-managers (tested).
- [ ] `seed` on an empty database creates both accounts and the product catalog; logging in as either account shows a populated inventory list.
- [ ] Running `seed` on existing data without the reset flag exits with a message and changes nothing.
- [ ] Reset removes seeded data but keeps superusers; two reset runs produce identical data.
- [ ] Smoke test: the inventory page renders for each role.

---

## Phase 3: Supplier receipts with type-ahead line entry (managers)

**User stories**: 24, 25, 26, 27 (and the line-entry parts of 17 and 19), 37 (receipts)

### What to build

The receipt service, built test-first: one transaction, atomic stock increments, header and lines saved together, an optional date, at least one line, non-zero whole quantities, no duplicate variants, and a warning for each negative line. A manager-only Supplier Receipts section with a list, a detail page, and a create form. The header has date, supplier, reference #, type (Delivery / Stock count adjustment) and notes. The line table supports HTMX "Add line" and a variant type-ahead that shows the swatch, on-hand stock, and an archived badge (archived variants are selectable). Help text says that positive quantities add stock. Inline errors and warnings appear on the form. After saving, a confirmation page shows each variant's stock before → after. Prices are always shown on receipts. Receipts can be edited (header and lines) through an update service that moves stock by the difference and logs each edit (who, when, what changed) in an edit history shown on the detail page; receipts cannot be deleted.

The seed stops setting stock directly. It now creates "Opening balance" receipts, plus about 6 months of backdated deliveries and a few stock-count adjustments, all through the receipt service.

### Acceptance criteria

- [ ] Service tests: stock rises/falls correctly, duplicates rejected, empty and zero-qty rejected, negative lines warned but saved, failure mid-save rolls back everything, optional date honored.
- [ ] The receipt form saves through the service and shows a before → after confirmation.
- [ ] "Add line" adds a row via HTMX; the variant type-ahead returns matches with swatch, on-hand, and an archived badge.
- [ ] Non-managers get 403 on all receipt URLs; receipts are absent from their navbar.
- [ ] Receipts can be edited: stock moves by the difference (changed, added and removed lines), each edit is logged and shown as edit history, and no delete is available.
- [ ] After seeding, the receipt list shows ~6 months of history, and every variant's stock equals the sum of its receipt lines (tested).

---

## Phase 4: Product management (managers)

**User stories**: 9, 10, 11, 12

### What to build

A manager-only product form: name, unit, price and low-stock threshold, plus an inline variant table with HTMX "Add color". Starting quantity can be entered only for new variants, and becomes an "Opening balance" receipt created through the receipt service. Editing a product never exposes a quantity field. Products and individual variants can be archived and unarchived, with a warning when stock remains. A manager-only "Show archived" filter on the inventory list reveals archived items, links to them, and lets managers restore them (the seeded archived color is visible here).

### Acceptance criteria

- [ ] Creating a product with colors and starting quantities produces the variants and one "Opening balance" receipt with matching lines.
- [ ] On edit, existing variants have no quantity field; stored quantity can't be changed through the form.
- [ ] Archiving with non-zero stock shows a warning; archived items disappear from the default list and reappear under "Show archived".
- [ ] Unarchiving restores the item to the default list.
- [ ] Non-managers get 403 on product URLs and can't use "Show archived".

---

## Phase 5: Inventory list: search, sort, filter, pagination, badges

**User stories**: 5 (full), 6, 7

### What to build

The inventory list becomes fully interactive through HTMX. Search covers product name and color. Sort options include product/color (default), on hand and name. Filters include "Low stock only". Results come 25 to a page. All state is kept in URL query parameters, so views can be bookmarked and shared, and a full page load reproduces the same view. The default sort keeps the grouped layout. Other sorts show the full product name on each row plus an "N of M colors" hint. Each variant gets a "Low" badge (at or below threshold) or a "Negative" badge (below zero), each with an icon and label.

### Acceptance criteria

- [ ] Search, sort, filter, and page changes update the list without a full reload and update the URL.
- [ ] Loading a URL with query parameters directly renders the same results.
- [ ] Non-default sorts show full names and the "N of M colors" hint.
- [ ] Low and Negative badges appear on the correct rows; "Low stock only" includes negative rows.
- [ ] Pagination is 25 per page and preserves the other parameters.

---

## Phase 6: Jobs

**User stories**: 13, 14, 15, 37 (jobs)

### What to build

A jobs list with create and edit pages for all employees. Job names are trimmed, and uniqueness is enforced ignoring case and whitespace at both the form and database level. Managers can close and reopen jobs. The list shows status and can filter on it. A job type-ahead endpoint returns active jobs only. Jobs that have orders can't be deleted (`PROTECT`). There is no delete in the UI.

The seed adds about 12 realistic jobs, some of them closed.

### Acceptance criteria

- [ ] Creating " Smith Roof " when "smith roof" exists is rejected with a clear error.
- [ ] Managers can close/reopen; non-managers get 403 on those URLs and don't see the buttons.
- [ ] The job type-ahead returns only active jobs.
- [ ] After seeding, the jobs list shows ~12 jobs with a mix of Active and Closed.
- [ ] Deleting a job that has orders is blocked at the database level (tested in Phase 7).

---

## Phase 7: Material orders

**User stories**: 16, 18, 19, 20, 21, 22, 23, 37 (orders and returns)

### What to build

The order service, built test-first: one transaction, atomic decrements for sends and increments for returns, an active job required, at least one line, non-zero whole quantities, no duplicate variants, a warning when a line leaves stock negative, each line's unit price copied from the product, and an optional date. A Material Orders section, open to all employees, with a list, a detail page, and a create form. The form has a job type-ahead (active jobs only) and the same line-entry pattern as receipts: HTMX "Add line" and a variant type-ahead with on-hand stock and an archived badge. The table columns are Product/Color, On hand, Qty, and remove; managers also see Price per unit and Line total. There is no projected-stock column. Negative quantities are labeled "Return" inline. Help text explains that positive sends material out and negative returns it. Saving shows the before → after confirmation. Any employee can edit a saved order (job and lines) through an update service, following the receipt pattern: the create form pre-filled, stock moved by the difference, each edit logged and shown as edit history on the detail page. An edited line keeps its saved unit price; a newly added line copies the current price. Saving an edit requires an active job, as creating does (a manager reopens a closed job first). Orders cannot be deleted.

The seed adds about 6 months of backdated orders and returns across the seeded jobs through the order service. This includes late returns on closed jobs and enough usage to put a few colors below threshold.

### Acceptance criteria

- [ ] Service tests: send decreases and return increases stock, negative-stock warning, duplicates rejected, closed job rejected, rollback on failure, price snapshot unchanged after the product price later changes.
- [ ] Update-service tests: changed, added and removed lines move stock by the difference; edited lines keep their price snapshot; closed job rejected; bad input rolls back; each edit is logged and a no-change save writes nothing.
- [ ] The order form saves through the service, shows inline return labels, warnings and errors, then a before → after confirmation.
- [ ] Archived variants can be sent and returned and are badged in the type-ahead.
- [ ] Managers see price per unit and line totals on the form, list, and detail pages; non-managers never see price values in HTML.
- [ ] Any employee can edit an order from its detail page; the edit history shows who changed what; jobs with orders and orders themselves cannot be deleted.
- [ ] After seeding, every variant's stock equals its receipt lines minus its order lines (tested), and the reset flag still reproduces identical data.

---

## Phase 8: Analytics dashboard

**User stories**: 28, 29, 30, 31, 32

### What to build

A manager-only Analytics page with the dashboard-grid layout (prototype variant A). One filter row offers a date range (last 30 / 90 days, 6 months, year to date) and a product. Summary tiles show net material cost, order count, jobs supplied, return rate and colors needing reorder. A 2×2 grid of panels has Chart/Table toggles: top products by cost, cost per week, cost per job (top 10), and the reorder list. Dollars are the default measure. When a single product is selected, the charts switch to units and per-color breakdowns. The reorder list always covers the last 8 weeks and ignores the date filter. It flags colors that are negative, at or below threshold, or have under 3 weeks of stock at the recent pace. Status badges use an icon plus a label. All figures come from query functions that can be tested on their own. Tables render first, then Chart.js draws a single blue series with tooltips. The seeded 6-month history fills the dashboard.

### Acceptance criteria

- [ ] Query-function tests with known inputs: net cost (returns subtract), order and job counts, return rate, top products, weekly totals, top-10 jobs, reorder rules.
- [ ] Changing the date range or product updates every tile and panel consistently; the reorder panel ignores the date range.
- [ ] Selecting one product switches charts to units and per-color breakdowns.
- [ ] Every panel has a working Chart/Table toggle, and chart tooltips show exact values.
- [ ] Non-managers get 403 and don't see Analytics in the navbar; the dashboard renders meaningfully against seeded data.

---

## Phase 9: REST API

**User stories**: 33, 34, 35, 36

### What to build

A DRF API under `/api/v1/` with token and session authentication. It provides token login, a current-user endpoint that returns the user's role, and read-only variants with search, filter, ordering and pagination. Jobs support list, create and update, with manager-only close and reopen actions. Orders support list, detail, create and update (PUT/PATCH) with nested lines. Receipts (manager-only) support list, detail, create and update with nested lines. Writes, updates included, go through the same service functions as the web and return warnings in the response; updates are logged in the same edit history. Price fields are removed from every serializer for non-managers. There is no delete for orders and receipts. drf-spectacular generates the schema and the interactive docs.

### Acceptance criteria

- [ ] Token login returns a token; requests without credentials get 401; non-managers get 403 on receipts and job close/reopen.
- [ ] `/api/v1/me/` returns username and role.
- [ ] Creating or updating an order or receipt through the API changes stock exactly as the web does, enforces the same validation and permissions, logs edits, and returns warnings.
- [ ] No price field appears in any API response for non-managers (tested across variants, orders, and receipts).
- [ ] DELETE on orders and receipts is not allowed.
- [ ] `/api/schema/` and `/api/docs/` render.
