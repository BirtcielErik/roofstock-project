# PRD: RoofStock — Roofing Inventory Management

## Problem Statement

The company has no reliable record of what material is in the shop. Material goes out to jobsites, leftovers come back, and supplier shipments arrive, but nothing is tracked in one place. Counts drift, crews hit shortages, reordering is guesswork, and job material costs are inaccurate. Supplier pricing must stay visible to managers only, and management wants a future mobile app.

## Solution

An internal, login-only Django app that keeps a live count per product **color** and updates it automatically:

- **Material orders** send material to one job (positive qty) or record returns (negative qty).
- **Supplier receipts** (managers only) add incoming stock, separate from jobs.
- Saved orders and receipts can be edited to fix mistakes (orders by any employee, receipts by managers); stock moves by the difference and every edit is logged. Neither can be deleted.
- Multi-color products are one product with color variants, each with its own count.
- Price (supplier cost) is visible only to managers, in pages and API.
- A manager Analytics dashboard covers usage, job cost, trends, and reordering.
- A token-authenticated REST API with docs supports a future mobile app.
- A `seed` command builds a realistic demo world.

## User Stories

### Access
1. As an employee, I want login required for everything, so that company data stays internal.
2. As an employee, I want to change my own password, so that I can keep my account secure.
3. As a manager with admin access, I want to create users, assign roles (manager / warehouse / crew leader), reset passwords, and deactivate accounts, so that access matches each person's job.
4. As a non-manager, I want manager-only menu items hidden and manager-only URLs blocked, so that access rules are enforced.

### Inventory
5. As an employee, I want an inventory list with one row per color, grouped by product with color swatches, so that I can see exact counts and which products have multiple colors.
6. As an employee, I want to search, sort, filter (including "Low stock only"), and paginate the list, with state kept in the URL, so that I can find things and share views.
7. As an employee, I want "Low" and "Negative" badges per color, so that problems stand out.
8. As a manager, I want to see prices, and as a non-manager I want them never shown, so that supplier pricing stays confidential.
9. As a manager, I want a "Show archived" filter, so that I can find and restore discontinued items.

### Products (managers)
10. As a manager, I want to add a product (name, unit, price, low-stock threshold) and its colors on one form, so that setup is one step.
11. As a manager, I want to set a starting quantity only when creating a color, recorded automatically as an "Opening balance" receipt, so that all stock has a history and counts can't be silently overwritten.
12. As a manager, I want to edit product details and archive/unarchive products or colors (with a warning if stock remains), so that discontinued items disappear without breaking history.

### Jobs
13. As an employee, I want to create and edit jobs (name, customer), with names unique ignoring case and spaces, so that job costing isn't split across duplicates.
14. As a manager, I want to close and reopen jobs, so that finished jobs drop out of the order picker but can still take late returns.
15. As an employee, I want jobs with orders to be undeletable, so that history can't vanish.

### Material orders
16. As an employee, I want to create an order for one active job, chosen by type-ahead search, so that material is charged to the right job.
17. As an employee, I want to add lines with an "Add line" button and find products by type-ahead showing on-hand stock, so that entry is fast.
18. As an employee, I want positive quantities to send and negative to return, with returns labeled, so that one screen handles both.
19. As an employee, I want archived colors available (badged) for sending and returning, so that discontinued shingles can still be used for repairs.
20. As an employee, I want duplicate colors rejected and negative-stock lines warned about but allowed, so that orders are unambiguous and trucks aren't held up.
21. As an employee, I want saving to update inventory immediately and atomically, with a confirmation of stock changes, so that counts are always current.
22. As an employee, I want to edit a saved order (its job and lines), with stock moving by the difference and each edit logged with who, when and what changed, so that I can fix mistakes in place and job history stays honest.
23. As a manager, I want to see price per unit and line totals, with prices saved on each line, so that past job costs never change.

### Supplier receipts (managers)
24. As a manager, I want a separate receipts page with date, supplier, reference #, type (Delivery / Stock count adjustment), and notes, so that shipments are recorded apart from job usage.
25. As a manager, I want to enter lines the same way as orders, with help text that positive adds stock, so that there's one entry pattern to learn.
26. As a manager, I want negative lines allowed on any receipt type with a warning, so that I can correct typos and count discrepancies.
27. As a manager, I want receipts to update stock atomically, and to edit a saved receipt (stock moves by the difference, each edit logged with who, when and what changed), so that I can fix mistakes in place and receiving history can still be trusted.

### Analytics (managers)
28. As a manager, I want a dashboard filtered by date range and product, so that every figure reflects the same slice.
29. As a manager, I want summary figures (net material cost, orders, jobs supplied, return rate, colors needing reorder), so that I get the headline fast.
30. As a manager, I want charts for top products by cost, cost per week, and cost per job (top 10), switching to units/colors when one product is selected, so that I understand usage and job costing.
31. As a manager, I want a reorder list (negative, at/below threshold, or under 3 weeks of stock at the last 8 weeks' pace), so that I know what to order.
32. As a manager, I want each chart to have a table view and hover tooltips, so that I can read exact values.

### API
33. As a mobile developer, I want token login and a current-user/role endpoint, so that the app can authenticate and adapt to the role.
34. As a mobile developer, I want endpoints for inventory (read), jobs, material orders, and receipts (managers), so that field work can be done from a phone.
35. As a non-manager, I want prices omitted from API responses, so that pricing stays confidential on every client.
36. As a mobile developer, I want the API to enforce the same rules as the website and to have generated docs, so that I can build against it safely.

### Demo
37. As a presenter, I want a `seed` command creating `manager` and `user` (warehouse) accounts, ~30 realistic products, and ~6 months of jobs, orders, returns, and receipts, so that every page, including Analytics, looks real.
38. As a developer, I want seeding to be repeatable and to refuse to overwrite data without a reset flag (never deleting superusers), so that I don't lose data by accident.

## Implementation Decisions

### Stack
- uv, Django, DRF, SQLite, Ruff (lint + format, modest rules, no pre-commit hook), pytest + pytest-django + factory-boy, drf-spectacular.
- Tailwind + DaisyUI 5 (Business theme) built with Tailwind's standalone CLI via a Python wrapper; no Node. Compiled CSS not committed.
- HTMX and Chart.js vendored as static files.

### Apps
- **accounts**: custom user, role helpers, permissions, auth views.
- **inventory**: products, variants, receipts, inventory list, product management, receipt service.
- **orders**: jobs, material orders, order service.
- **analytics**: query functions and dashboard (no models).
- **api**: serializers, viewsets, routing, token auth.
- **core**: base templates, navbar, shared HTMX partials, `seed` command.
- Dependencies flow orders → inventory → accounts; api and analytics only read from others.
- The custom user model must exist before the first migration.

### Data model
- **User**: custom, with `role` (manager / warehouse / crew_leader). Deactivated, never deleted.
- **Product**: name, unit (bundle / roll / box / piece / each), price (supplier cost), low-stock threshold (default 10), active flag.
- **ProductVariant**: product, color (blank = single color), stored quantity (may be negative), active flag.
- **Job**: name (case-insensitive unique, trimmed), customer, status (Active / Closed), created at/by.
- **MaterialOrder** → one Job; **MaterialOrderLine**: variant, non-zero qty (+ sent / − returned), unit price snapshot. One line per variant per order.
- **SupplierReceipt**: date, supplier (text), reference #, notes, type (Delivery / Opening balance / Stock count adjustment), received by; **SupplierReceiptLine**: variant, non-zero qty (+ adds / − removes). One line per variant per receipt.
- **MaterialOrderEdit** / **SupplierReceiptEdit**: one per saved edit — the order or receipt, edited by, edited at, and a readable list of what changed (header fields; lines added, removed, or changed old → new).
- History foreign keys use protect-on-delete. Products and variants are archived, not deleted. No separate ledger model: order and receipt lines are the history, so each color's stock equals its receipt lines minus its order lines, edits included.

### Stock services
- Only the stock services change stock (create and update order; create and update receipt), used by both web and API.
- Each runs in one transaction with database-level atomic increments, saves header and lines, and accepts an optional date (for seeding).
- Updates replace the full set of lines and move stock by the difference: a changed line by new − old, an added line by its quantity, a removed line by reversing its old quantity. Each update that changes something writes an edit-log entry; saving with no changes writes nothing.
- Validation (create and update): active job (orders), at least one line, non-zero whole quantities, no duplicate variants.
- Non-blocking warnings: order (or order edit) leaving stock negative; negative receipt line; receipt edit that removes stock.
- Order lines copy the current product price when added; editing a line's quantity keeps its saved price, so past job costs don't shift.
- New variants with a starting quantity get an "Opening balance" receipt via the receipt service.
- Orders and receipts can be edited but never deleted, in UI or API. Superuser admin deletion only as a dev escape hatch.

### Permissions
- Everything requires login. Manager-only: product management, receipts, job close/reopen, Analytics, "Show archived".
- Non-managers get 403; anonymous users are redirected (web) or get 401 (API).
- Price fields are removed from both templates and serializers for non-managers.

### Web UI
- Top navbar shell: Inventory, Jobs, Material Orders, plus Supplier Receipts and Analytics (managers), Admin (staff), user/role menu with logout and change password.
- **Inventory list**: one row per variant; default sort product then color, grouped with the product name shown once; other sorts show the full name plus an "N of M colors" hint. HTMX search/sort/filter/pagination (25 per page) via URL query parameters.
- **Order form**: job type-ahead (active only); formset line table (Product/Color, On hand, Qty, Price per unit and Line total for managers, remove); HTMX "Add line"; variant type-ahead with swatch, archived badge, and on-hand. No projected-stock column. Inline return labels, warnings, and errors.
- **Receipt form**: same line pattern; header fields as in the model; prices always shown.
- **Product form**: inline variant table with HTMX "Add color"; starting quantity only for new variants; archive/unarchive per variant.
- Jobs list/create/edit; order and receipt lists, detail pages (with edit history), and edit pages that reuse the create form pre-filled; post-save confirmation showing before → after stock.
- Password change via Django's built-in view; no email reset.

### Analytics
- Dashboard grid (prototype variant A): one filter row (last 30 / 90 days, 6 months, year to date; product), summary tiles, and a 2×2 grid of panels with Chart/Table toggles: top products by cost, cost per week, cost per job (top 10), reorder list.
- Dollars are the default measure, since units can't be summed across products; units and per-color breakdowns appear when one product is selected.
- The reorder list always uses the last 8 weeks and ignores the date filter.
- Queries live in testable functions; tables first, then Chart.js (single blue series, tooltips). Status badges use icon + label.

### API
- Token + Session auth. Endpoints: token, current user, variants (read with search/filter/ordering/pagination), jobs (list/create/update, manager close/reopen), orders (list/detail/create/update with nested lines), receipts (manager list/detail/create/update). No delete for orders or receipts.
- Writes go through the service functions and return warnings. Product management and analytics are not in the API. Docs via drf-spectacular.

### Seed
- `manager` (staff) and `user` (warehouse) with a printed demo password.
- ~30 curated products, including one archived color and a few colors below threshold; ~12 jobs (some closed); ~6 months of backdated orders, returns, and receipts using a fixed random seed and the real services.
- Refuses to run on existing data without a reset flag; reset never deletes superusers. Separate from test factories.

### Testing
- Services: stock math in both directions, warnings, duplicate rejection, rollback, price snapshot, closed-job rejection, opening-balance receipt; edits move stock by the difference, keep line prices, and are logged.
- Permissions (403 / redirect / 401), no prices in HTML or JSON for non-managers, model rules, seed behavior, analytics queries with known inputs.
- Smoke tests for main pages. Factories for tests only; TDD for the service functions.

## Out of Scope

- Deleting orders or receipts; a separate ledger or manual-adjustment feature.
- Supplier model, purchase orders, per-shipment cost, automatic price updates, per-color pricing.
- Job stages beyond Active/Closed; selling price, revenue, invoicing.
- In-app user management, self-registration, email password reset.
- Different permissions for warehouse vs. crew leader (the role exists for future use).
- API for product management and analytics; JWT and token expiry.
- The mobile app; browser end-to-end tests; CSV export; multiple locations; barcode scanning; notifications.

## Further Notes

- UI prototypes are in the prototypes folder. Material order: line-table layout with a top navbar, no "after" column, price per unit for managers, archived colors allowed for send and return. Analytics: dashboard grid. (The order prototype renders in a light theme because it doesn't load DaisyUI's extra themes; layout decisions are unaffected.)
- "Price" means supplier cost, so Analytics reports material **cost**, not revenue.
- Sign conventions differ: on orders, + means material leaves the shop; on receipts, + means it arrives. The UI must say so.
- Negative stock is allowed so data-entry lag never blocks work, and it is clearly flagged.
