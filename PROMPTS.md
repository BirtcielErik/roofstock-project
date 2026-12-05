# PROMPTS.md — AI Usage Log

This file is the record of AI use on this codebase. At the end of every
agent session, direct the agent to write the session log with this prompt:

> Append a session log to PROMPTS.md at the repo root, under today's date,
> newest entry at the top. Record every prompt I gave you this session, in
> order, including any corrections. End the entry with a short summary:
> the outcome, any places where I deviated from a recommended answer or
> asked follow-up questions, and anything that went sideways.

Two rules:

- Entries are added only by that prompt, never unprompted.
- New entries go at the top. Never rewrite or delete an old entry — the
  log is part of your work, and an honest log of a session that went
  sideways is worth more than a tidy one.

Each entry has this shape:

    ## YYYY-MM-DD — <one-line summary>

    ### Prompts
    1. ...

    ### Summary
    - **Outcome:** what was built and what was kept
    - **Deviations:** recommendations overridden, follow-up questions asked
    - **Sideways:** failures, wrong turns, and how they were caught

## 2026-12-04 — Reviewed README.md for grading; added demo logins, project structure and REST API sections

### Prompts
1. This application is for a class project - README.md needs enough information in it that my professor can use it to succesfully test my entire project. Please suggest any needed additions to README.md
2. Add short sections for 1, 4, and project structure
3. Update PROMPTS.md

### Summary
- **Outcome:**
  - **Suggestions only, at first:** I read `README.md`, `core/seed.py`, the URL configs, `pyproject.toml` and the manager-only views, then proposed six additions without editing anything:
    1. demo logins
    2. prerequisites (Python 3.14, internet for the first Tailwind build)
    3. a feature walkthrough checklist
    4. a REST API section
    5. a note on what the tests cover
    6. smaller items: project structure, design rules, doc pointers, troubleshooting
  - **`README.md` additions:**
    - **Demo logins:** the shared password `roofstock-demo` and a table of `manager` and `user` with what each role can see.
    - **Project structure:** a table of the six apps, plus pointers to `config/`, the PRD, the plan and `prototypes/`.
    - **REST API:** the docs at `/api/docs/`, `curl` commands to get a token and use it, a table of endpoints with filters and manager-only actions, and a note that there's no DELETE and price fields are left out for non-managers.
  - **Checks:** I confirmed in `api/views.py` and `config/settings.py` that `?low=true`, `?include_archived=true` and `?search=` work. I didn't run the `curl` commands or view the rendered Markdown. Nothing was committed.
- **Deviations:**
  - **Partial take-up:** the user chose demo logins, the REST API and project structure. The prerequisites, walkthrough, test notes, design rules and troubleshooting were left out.
  - **One unrequested line:** I added "Open http://127.0.0.1:8000/ and log in." under Setup. It comes from the prerequisites suggestion, which wasn't chosen.
- **Sideways:**
  - **README changed between reads:** my first edit failed because the user had edited `README.md` in the meantime: they commented each setup command, switched it to `seed --reset`, added test and lint commands, and removed the Development section. I re-read the file and put the new sections after the setup notes, leaving the user's changes alone.
  - **PROMPTS.md edit failed once:** my first anchor had the wrong indentation for the entry-shape example, as in Phases 5 and 6. I retried with the Phase 9 heading as the anchor.

## 2026-12-04 — Implemented Phase 9: REST API

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 9`
2. yes, go ahead
3. yes, make it pass
4. yes, go ahead
5. yes, make it pass
6. yes, go ahead
7. yes, make it pass
8. yes, go ahead
9. manual checks pass, go ahead

### Summary
- **Outcome:**
  - **New `api` app** under `/api/v1/`, using token and session auth. Token auth is listed first, so anonymous requests get 401 with `WWW-Authenticate: Token` instead of a login redirect.
  - **Endpoints:**
    - `auth/token/` and `me/` (username, role, `is_manager`).
    - Read-only `variants/` (search, ordering, 25 per page, `?low=true`, `?include_archived=true`).
    - `jobs/` (list, create, edit; names trimmed and unique ignoring case; status changes only through manager-only `close`/`reopen`).
    - `orders/` and manager-only `receipts/` (list, detail, create, PUT and PATCH with nested lines, `edits` history). There is no DELETE anywhere (405).
  - **Writes:** every write goes through `create_order` / `update_order` / `create_receipt` / `update_receipt` and returns `warnings`. Service errors become 400 `non_field_errors` with the web's messages. A closed job is rejected on the `job` field. PATCH without `lines` keeps the saved lines. Receipts follow the web's type rule: no new opening balances, and an existing one keeps its type.
  - **TDD cycle 1, order create:** stock moves exactly as on the web (sends, a send past zero, a return), with the negative-stock warning returned.
  - **TDD cycle 2, receipt update:** stock moves by the difference for changed, added and removed lines, and the edit is logged with who and what changed.
  - **TDD cycle 3, price confidentiality:** `ManagerOnlyFieldsMixin` drops `price`, `unit_price` and `line_total` for non-managers in every response, nested lines and write responses included.
  - **Docs:** drf-spectacular schema at `/api/schema/` and Swagger UI at `/api/docs/`, both behind the site login. The schema validates with `--fail-on-warn`.
  - **Checks:** 326 tests (39 new API tests), Ruff lint and format clean. CLAUDE.md's file map has an API entry.
- **Deviations:** None. All three proposed TDD behaviors were approved as written, and nothing was corrected during manual verification.
- **Sideways:**
  - **Login exemption:** I first exempted every API route from `LoginRequiredMiddleware` with a loop over the URL patterns. The docs test then showed that the schema view was public to anonymous users: DRF already marks its views `login_required = False`, so the loop did nothing and the docs were unprotected. I removed the loop and wrapped the two docs views in `login_required`.
  - **Swagger UI loads from a CDN** (drf-spectacular's default), unlike the vendored HTMX and Chart.js. I flagged this to the user and left it as is.
  - **Lint:** one long line in a test and one formatting difference, fixed by hand with the Edit tool.

## 2026-12-04 — Implemented Phase 8: Analytics dashboard

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 8`
2. Go ahead with 1 and 2
3. Approved, make it pass
4. Yes, move on to behavior 2
5. Approved, make it pass
6. Yes, build the rest of Phase 8
7. *(Correction, during manual verification)* When a product is under 3 weeks, it causes the Reorder list to have a sideways scroll bar - can we change the width of that badge so that it does not cause that tab to have to scroll?
8. *(Correction)* It is still too wide
9. That fixed it, manual checks pass

### Summary
- **Outcome:**
  - **Query functions:** a new `analytics` app with no models. `analytics/queries.py` builds every figure from order lines at their saved prices (sends add, returns subtract) over a `Slice`: an inclusive date range plus an optional product. It has `summary`, `usage`, `weekly`, `job_costs`, `reorder_list` and `slice_for` (last 30 / 90 days, 6 months, year to date).
  - **TDD cycle 1, net material cost:** uses saved prices, subtracts returns, counts both ends of the range, and narrows to one product.
  - **TDD cycle 2, reorder rule:** flags `negative`, `low` (at or below threshold) or `running_out` (under 3 weeks at the net pace of the last 8 weeks). Each color gets only its most urgent status. Archived colors are left out. The date filter never applies.
  - **Dashboard (`/analytics/`, managers only):**
    - Laid out like prototype variant A: a filter row, five summary tiles, and a 2×2 grid of panels.
    - The panels are top products by cost, cost per week, cost per job (top 10), and the reorder list.
    - Choosing one product switches the charts to units and per-color breakdowns, and narrows the reorder list to that product.
    - The filters are a plain GET form that reloads the page. Bad values fall back to the defaults.
  - **Charts:** Chart.js 4.6.2 is vendored. `core/static/js/analytics.js` draws a single blue series with exact-value tooltips. The server-rendered tables show first; the Chart/Table toggle appears once a chart is drawn, and the chosen view is remembered.
  - **Navbar:** the Analytics link points to the dashboard and highlights there. `tailwind/input.css` now scans `analytics`.
  - **Checks:** 287 tests (query, view, permission, and a seed test that the demo history fills every figure in every range), Ruff lint and format clean.
- **Deviations:**
  - **Two TDD behaviors, not three:** I proposed three (net cost, reorder rule, weekly buckets). The user approved the first two, so the weekly buckets were tested normally.
  - **Decisions inside the reorder test:** archived colors are excluded, and only the most urgent status is shown. I flagged both when presenting the test, and the user approved it.
  - **Reorder panel has no chart**, following the prototype, though the plan says every panel has a toggle. I reported this after building.
  - **No HTMX on the dashboard:** I chose full page reloads, to keep Back/Forward simple with charts on the page.
- **Sideways:**
  - **Stray code and test arithmetic:** I left a dead `if False` expression in the week labels, a `28 - 27` day in a fixture, and an off-by-one 6-month date in a test. I caught and fixed all three before running the tests.
  - **Lint:** a long line, import order and two formatting differences, fixed by hand with the Edit tool.
  - **Reorder list scrolled sideways (found in the browser):** shortening the "Under 3 wks" badge to "<3 wks" (with a hover title) wasn't enough. The table went from six columns to five: color and unit under the product name, threshold under on hand as "min N", and shorter headers.

## 2026-12-04 — Implemented Phase 7: material orders

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 7`
2. approved, go ahead
3. approved, make it pass
4. keep it, move on to behavior 2
5. approved, make it pass
6. move on to behavior 3
7. approved, make it pass
8. leave it, go ahead with the rest of the phase
9. *(Correction, during manual verification)* The quantiity calculation is wrong when editing an order
10. When I click edit on Order #40, it shows 99 HDZ charcoal on hand, I change the quantity to -1, when I save the before and after column should show 99 -> 100, but instead it shows 99 -> 105. The main inventory page shows 105 on hand as well
11. When editing a material order, do not show the "on hand" column.
12. *(Correction, during manual verification)* When searching for a job name - if no jobs match, that drop down is transparent and shows the text behind it
13. manual checks pass, go ahead

### Summary
- **Outcome:**
  - **Models:** `MaterialOrder` (job, date, created by), `MaterialOrderLine` (variant, non-zero quantity, `unit_price` snapshot) and `MaterialOrderEdit` (who, when, a readable list of changes). History foreign keys use `PROTECT`, and the database enforces one line per color per order and no zero quantities.
  - **TDD cycle 1, sends and returns move stock:** in `create_order`, + sends material out (stock goes down) and − returns it (stock goes up). A line that leaves stock below zero is saved with a warning. Each line reports its before → after stock.
  - **TDD cycle 2, lines keep their saved price:** a new line copies the product's current price. `update_order` keeps an edited line's saved price; added lines take today's price.
  - **TDD cycle 3, closed jobs are refused:** creating an order on a closed job, editing an order whose job has since closed, or moving an order to a closed job all raise `ValidationError`, and nothing is saved.
  - **Editing:** `update_order` replaces the full line set (and optionally the job), moves stock by the difference, locks the order while saving, and logs a `MaterialOrderEdit`. Saving with no changes writes nothing.
  - **Order pages, open to all employees:**
    - A list: newest first, 25 per page, with Sent and Returned columns, plus Net cost for managers.
    - A detail page: return badges, before → after stock shown once after saving, a closed-job note, and Edit history.
    - Create and edit forms: a job type-ahead (`core/static/js/job-picker.js`, active jobs only) and the receipt line-entry pattern. A "↩ Return" label appears on negative quantities, and a "⚠ Leaves stock at X" hint shows before saving; it takes the saved quantity into account on edits.
    - Prices and totals show for managers only, in templates, in the saved-lines JSON and in the type-ahead. Orders can't be deleted.
  - **Navbar and admin:** the Material Orders link goes to the list. Orders are read-only in admin; a superuser can still delete one as a dev escape hatch.
  - **Seed:** now replays six months of history day by day through the services:
    - 22 deliveries, 3 stock counts and 39 job orders, including returns.
    - 2 orders entered with a typo and later fixed with an edit.
    - 4 colors end at low stock.
    - Jobs are created active and closed after their last order, so closed jobs still show late returns.
  - **Checks:** 270 tests, Ruff lint and format clean.
- **Deviations:**
  - **Return that leaves stock negative:** I asked whether a return that still leaves stock below zero should warn. The user kept the warning (prompt 4).
  - **Job not reloaded in `create_order`:** I offered to reload the job inside the transaction to catch one closed at the same moment. The user said to leave it (prompt 8).
  - **"Wrong quantity" on edit was the designed behavior:** the line had been +5. Changing it to −1 undoes the send of 5 and returns 1, so 99 → 105 is correct, and the edit history showed "+5 → −1". I explained that an edit's quantity is the line's new total, not an extra amount. Rather than change the math, the user had the "On hand" column hidden on the edit page, for the starting rows and for rows from "+ Add line". The cell stays hidden in each row so the stock hint keeps working. The type-ahead still shows each color's on-hand count.
  - **Additions not in the plan:** a `date` field on orders (the seed backdates them; the form uses today), the `/orders/new/line/` route for "Add line", and the read-only admin.
- **Sideways:**
  - **Database access errors:** two view-test fixtures were missing `db` and failed on first run. It was a mechanical fix.
  - **Seed typo orders never matched:** the seed looked up which orders to make typos on with `id()` of a freshly built tuple, which never matches. Fixed by comparing the event objects themselves.
  - **Seed stats script:** piping a script into `manage.py shell` failed because of the file's byte-order mark and the interactive console. I ran it with `shell -c` instead.
  - **Lint:** an unused loop variable, long lines and formatting differences, fixed by hand with the Edit tool.
  - **See-through "no results" box (found in the browser):** `opacity-70` was on the whole box, so its background faded too. Only the text is faded now. The variant type-ahead's "No matches" box had the same bug since Phase 3 and got the same fix.
  - **Context compacted:** the session ran out of context once and continued from a summary.

## 2026-12-03 — Implemented Phase 6: jobs

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 6`
2. Go ahead with 1 and 2
3. Looks right, make it pass
4. Yes, go ahead with behavior 2 - I'd prefer the error underneath the field
5. Looks right, make it pass
6. Yes, go ahead with the rest of the phase
7. *(Correction, during manual verification)* The active and closed badges do not have colors
8. *(Correction, during manual verification)* The edit button blends in with the background - please make it stand out
9. *(Correction, during manual verification)* the primary color's blue is too dark
10. *(Correction, during manual verification)* Why does the search/sort feature on this page work differently from the one on the inventory page? The two should be the same
11. Manual checks pass, go ahead and finish the phase

### Summary
- **Outcome:**
  - **New `orders` app** with the `Job` model: name, customer, status (Active / Closed), created at, and created by (`PROTECT`).
  - **TDD cycle 1, unique names ignoring case and spacing:** `normalize_name` trims the ends and collapses inner runs of spaces, and `Job.save()` applies it. A `UniqueConstraint(Lower("name"))` backs this up in the database. `JobForm.clean_name` checks for duplicates (excluding the job being edited), so the error shows under the Name field.
  - **TDD cycle 2, close and reopen:** both are manager-only (`manager_required`) and POST-only. They redirect back to the list through a `next` value that is checked to be on this site.
  - **Jobs list:** follows the inventory-list pattern: an HTMX filter form with search (job or customer), sort (active first, name, newest, oldest) and status. Results come from the `_job_results.html` partial, the URL is pushed, the response varies on `HX-Request`, and `url-state.js` handles Back/Forward. 25 per page.
  - **Create and edit:** any employee may create or edit a job, closed ones included. Editing never changes status.
  - **Job type-ahead:** `/jobs/search/` lists active jobs only, ready for the Phase 7 order form.
  - **Other wiring:** the Jobs navbar link now points at the jobs list. Jobs are in Django admin. The Tailwind build now scans the `orders` folder.
  - **Seed:** 12 jobs over the last 6 months, 5 of them closed, with backdated creation dates. Reset removes jobs before users.
  - **Docs:** CLAUDE.md's file map covers jobs.
  - **Checks:** 212 tests, Ruff lint and format clean.
- **Deviations:**
  - **TDD scope:** I proposed three behaviors; the user approved two. The active-only type-ahead was tested normally instead.
  - **Name error moved under the field:** the database constraint put the error in the form-wide alert. At the user's request, I added an explicit check in `clean_name`. The cycle-1 assertion became `form.errors["name"]`, approved in the same prompt.
  - **"Ignoring spaces" interpretation:** I took it to mean collapsing inner spaces as well as trimming the ends, and said so before the test was approved.
  - **Deleting a job with orders:** the plan defers this check to Phase 7, when orders exist.
- **Sideways:**
  - **Migration regenerated from the shell:** after adding the constraint, I deleted the uncommitted `0001_jobs.py` with a shell command and regenerated it. That goes against the "edit files with Edit/Write" rule, and I said so at the time.
  - **Badges had no color (found in the browser):** `tailwind/input.css` only scans the folders it lists, so classes used only in `orders` templates were never compiled. Fixed by adding `@source "../orders"`. The `analytics` and `api` apps will need the same line.
  - **Edit button styling took two tries:** ghost was invisible and primary was too dark. Settled on `btn-info btn-outline`.
  - **Jobs list didn't match the inventory list:** I first built it as a plain form with a Filter button and no sort, instead of reusing the established pattern. The user caught it, and it was rebuilt on the inventory pattern with sort and HTMX tests.
  - **PROMPTS.md edit failed once:** my first anchor didn't match the file's indentation, as in Phase 5. This time I checked the result and retried before staging.

## 2026-12-03 — Implemented Phase 5: inventory search, sort, filter, pagination and badges

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 5`
2. approved, go ahead
3. approved, go ahead
4. approved, go ahead
5. approved, go ahead
6. approved, go ahead
7. approved, go ahead
8. approved, go ahead
9. *(Correction, during manual verification)* When using the back button to return to a previous page, the URL and sort stay correct, but the options selected in the sort form revert to their default state
10. *(Correction, during manual verification)* It still does not work correctly. I changed the sort to color name, navigated to page 2, and when I press the back button, the sort by picker reverts to Product / color
11. I want to change the indicator for a low stock product - would it be possible to get rid of the badge and instead have a dashed red-line border around that row?
    - *(Answer to "What should negative-stock rows look like?")* Border + Negative badge (Recommended)
12. approved, go ahead
13. *(Correction, during manual verification)* The dashed red border does not appear - I did rebuild the CSS first
14. *(Correction, during manual verification)* the bottom of the border is cut off
15. On second thought, revert back to the low stock badge - it is more intuitive for a user
16. manual checks pass, go ahead
17. *(Correction, after rejecting the staging command)* Do not commit yet - You did not update PROMPTS.md

### Summary
- **Outcome:**
  - **TDD cycle 1, search combined with sort:** every word must match the product name or the color. `search_query` in `inventory/views.py` is now shared with the variant type-ahead. Sorts are `product` (default, grouped), `on_hand`, `-on_hand` and `color`; an unknown value falls back to the default.
  - **TDD cycle 2, "Low stock only" and badges:** `low=1` keeps rows at or below the threshold, negative ones included. `inventory/_stock_badge.html` shows "Low" (amber, arrow) or "Negative" (red, warning icon, instead of Low), each with an icon and label. It's reusable for Analytics.
  - **TDD cycle 3, "N of M colors" on non-default sorts:** rows are flat, each with its product name. N is how many of the product's colors match the current filters across all pages; M is all of its colors the user can see. Single-color products get no hint, and the default sort keeps the grouped layout.
  - **HTMX list:** one GET form holds search (300 ms delay), sort, "Low stock only" and, for managers, "Show archived", now a checkbox instead of a separate button. HTMX requests get `_inventory_results.html` and push the URL. A full load of the same URL renders the same view, and the response varies on `HX-Request`.
  - **Pagination:** 25 per page, with Previous/Next links built with `{% querystring %}`, so they keep the other parameters. The list shows a "Page X of Y · N colors" count and an empty-filter message.
  - **Back/Forward:** `hx-history="false"` makes Back re-request the page, which shows current stock. `core/static/js/url-state.js` resets any `data-url-state` form from the URL after any restore.
  - **Docs:** CLAUDE.md's file map covers the list's URL parameters, the results partial, the badge partial and `url-state.js`.
  - **Checks:** 186 tests, Ruff lint and format clean.
- **Deviations:**
  - **"Name" sort read as color name:** the plan lists product/color, on hand and name sorts. I read "name" as color name and added on-hand in both directions.
  - **Definition of N in "N of M colors":** the plan doesn't define N. I chose "colors matching the current filters" and said so before writing the test.
  - **"Show archived" became a checkbox:** a link outside the results area would have dropped the current filters after an HTMX change.
  - **Low-stock border tried and dropped:** the user asked for a dashed red row border instead of the Low badge. I noted that the PRD calls for icon-plus-label badges and added a screen-reader label. The user took my recommendation to keep the Negative badge on negative rows. The cycle-2 test was revised and re-approved. After two browser fixes, the user reverted to the badge as more intuitive. The originally approved test, template and CSS were restored.
  - **Additions not in the plan:** total-value notes when filters are on, and the history-restore handling.
- **Sideways:**
  - **Scaffolding in cycle 2:** the first run failed with an `IndexError` in the test helper, not an assertion. I added a `data-testid` hook on the color cell and re-ran to get a real RED.
  - **Mechanical test repairs:** a Phase 2 test checked `>-3</td>`, and the on-hand cell now also holds the badge, so it now checks `>-3<`. Two seeded tests now look at the whole result list, not page 1.
  - **Back button restored stale controls (found in the browser, two attempts):**
    - HTMX snapshots copy HTML attributes, not live control state.
    - `hx-history="false"` alone didn't fix it. HTMX 2.0.11 keeps snapshots in sessionStorage, which a hard refresh doesn't clear, so snapshots from before the fix were still served. I found this by reading the vendored HTMX source.
    - `url-state.js` fixed it.
  - **Border not drawn (found in the browser):** daisyUI's `.table` uses `border-collapse: separate`, where `<tr>` borders are never painted. The tests only checked HTML attributes, so they couldn't catch it. I moved the border onto the cells.
  - **Bottom edge cut off (found in the browser):** daisyUI's cell divider sits in Tailwind's `utilities` layer, which beat my `components`-layer rule. Moving the rule to `utilities` fixed it. All of the border work was then reverted at the user's request.
  - **Tried to stage before PROMPTS.md was updated:** my first PROMPTS.md edit failed because the anchor text didn't match the file's indentation. I sent the staging command in the same turn without checking the result. The user rejected it and pointed out the missing log, and the edit was redone before committing.

## 2026-12-03 — Implemented Phase 4: product management (managers)

### Prompts
1. `/implement @plans/roofstock.md Implement Phase 4`
2. yes, go ahead
3. yes, make it pass
4. yes, go ahead
5. Show the red step
6. yes, restore the guards
7. yes, go ahead
8. yes, make it pass
9. Continue with the rest of the phase
10. *(Correction, during manual verification)* The edit and restore links on the inventory page are too dark - the blue is barely visible against the black background
11. *(Correction, during manual verification)* Having to use a hexcode to pick a color swatch is not user friendly - the users of the app are not developers.
12. Can we get something a little simpler for the color picker? Maybe a picker that has preset color choices so that Weathered Wood can be the same swatch across multiple products?
13. Manual checks pass

### Summary
- **Outcome:**
  - **TDD cycle 1, starting stock becomes one "Opening balance" receipt:** `add_colors(product, colors=[NewColor(...)], added_by=...)` in `inventory/services.py` creates the new colors at 0 and passes any starting quantities to `create_receipt` as a single Opening balance receipt. It returns `None` when nothing starts with stock, and runs in one transaction, so a rejected quantity rolls back the new colors too.
  - **TDD cycle 2, the product form can't change stock:** existing colors have no quantity field, and they are saved with `update_fields=["color", "swatch", "is_active"]`, so neither a forged POST value nor a stale stock count can be written.
  - **TDD cycle 3, "Show archived" is manager-only:** `?archived=1` adds archived products and colors for managers and is ignored for everyone else. The total inventory value still covers active items only.
  - **Product form (`/inventory/products/new/`, `/inventory/products/<pk>/edit/`, manager-only):**
    - Fields: name, unit, price and low-stock threshold, plus an Active box on edit for archiving and restoring.
    - An inline color table with HTMX "+ Add color" (`/inventory/products/new/color/`). Starting qty is shown on new rows only; existing rows show on-hand stock and an Active box.
    - Leaving every row blank makes a single-color product.
    - Duplicate colors get a readable error.
    - Archiving something that still holds stock saves and shows a warning.
  - **Swatch palette:** `inventory/swatches.py` holds 25 named roofing colors: the seed's 19 plus 6 common ones. The swatch is a dropdown of names with a live color dot (`core/static/js/swatch-picker.js`).
    - Typing a preset name selects its swatch, in the browser and on save. A manual pick wins over the name.
    - A saved swatch that isn't a preset stays as a "Custom" option on its row only.
    - A seed test keeps seeded swatches equal to the palette.
  - **Inventory list:** for managers, "+ New product", a Show/Hide archived toggle, Edit links per product, and Archived badges with Restore links that go to the edit page.
  - **Checks:** 177 tests, Ruff lint and format clean.
- **Deviations:**
  - **Restore goes through the edit page:** the plan lists no restore URL, so restoring means ticking Active on the product form, reached from a Restore link on the list. I offered to add a one-click restore button, and the user didn't ask for it.
  - **Swatch input changed twice at the user's request:** a hex text box, then the browser's color picker, then the preset dropdown with name matching.
  - **Additions not in the plan:** the `/inventory/products/new/color/` route for "Add color", and the single-color fallback when no colors are entered.
- **Sideways:**
  - **TDD cycle 2 skipped RED at first:** I built the product form and view as scaffolding with the guards already in place, so the test passed on its first run. I said so, and at the user's request temporarily put back a naive version (a quantity field on every row, saved directly). The test then failed with `999 == 30`, and I restored the guards. The `update_fields` part only matters when two saves overlap, and the test doesn't cover it.
  - **One test too many in cycle 1:** I wrote two tests for the first behavior. I removed the second before running anything and added it after the cycle as a normal test.
  - **Test confused by waiting messages:** two archive tests checked raw list HTML, which also contained the archive warning still waiting to be displayed. They now check the list's `variants` context.
  - **Links too dark (found in the browser):** `link-primary` is a dark navy in the Business theme. Switched to `link-info`.
  - **Color picker side effects:** a color picker always submits a value, so I had to make untouched pickers count as unchanged. The preset dropdown that replaced it doesn't have this problem.
  - **Lint:** import order fixed by hand.

## 2026-12-03 — Started Phase 4; trimmed up-front exploration in the implement skill and CLAUDE.md

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 4`
2. Is there a way for you to read less files at the beginning of implementing a new phase? You are using a lot of tokens before we even start implementation
3. Make changes 2 and 3
4. Append a session log to PROMPTS.md at the repo root, under today's date, newest entry at the top. Record every prompt I gave you this session, in order, including any corrections. End the entry with a short summary: the outcome, any places where I deviated from a recommended answer or asked follow-up questions, and anything that went sideways.

### Summary
- **Outcome:**
  - **Phase 4 not started in code.** I proposed three TDD behaviors and am waiting for approval:
    1. A new product's starting quantities become one "Opening balance" receipt with matching lines.
    2. Editing a product can't change stored stock.
    3. "Show archived" is manager-only.

    No application code was written and nothing was committed.
  - **`.claude/skills/implement/SKILL.md`:** step 1 now keeps the up-front reading small:
    - From the plan, read only the decisions header and the phase's own section; grep the PRD when needed instead of reading it whole.
    - Rely on CLAUDE.md for conventions and file locations.
    - Read only the files the phase will change, plus one test file for style.
    - Open JS, the seed, templates and PROMPTS.md only when the work reaches them.

    The suggested usage now leaves out the PRD: `/implement @plans/<feature>.md implement phase <N>`.
  - **`CLAUDE.md`:** a new "File map" section lists where things live: the stock services, forms and the line formset, the line-entry templates and JS, the shared templates and money filter, and the test factories and fixtures.
  - **Memory:** a saved preference to read only what a phase touches and open other files lazily.
- **Deviations:**
  - **Follow-up question about token use:** I listed what had been unnecessary and proposed three changes:
    1. Drop the PRD from the `/implement` arguments.
    2. Tighten the implement skill.
    3. Add a file map to CLAUDE.md.

    The user chose 2 and 3. Option 1 is reflected only in the skill's suggested usage; how the command is invoked is up to the user.
- **Sideways:**
  - **Over-reading before proposing anything:** I read about 20 files before proposing TDD behaviors:
    - all of PROMPTS.md
    - the full receipt-view, seed and inventory-list test modules
    - `line-entry.js`, `seed.py`, `base.html`, `permissions.py` and several partials

    The `@` arguments had also loaded the full PRD and plan. Most of this wasn't needed to choose the behaviors. The user caught it, which led to the skill and CLAUDE.md changes above.

## 2026-12-02 — Implemented Phase 3: supplier receipts with type-ahead line entry, plus receipt editing

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 3`
2. Go ahead with only 1 and 2
3. Approved, go ahead and make it pass
4. Yes, move on to the bad-input rejection test
5. Approved, go ahead and make it pass
6. Yes, implement the rest of Phase 3
7. When searching for a product, the search results get cut off - they are contained inside the scroll window for that section - they should be on top of everything else
8. When selecting a product, the on hand, price/unit, and line total columns remain blank
9. When attempting to save with a non-valid product or quantity, the form resets with the correct error messages, but it also reloads all lines that have been previously deleted
10. I would like to be able to edit previously entered supplier receipts instead of having to create a new one in order to fix mistakes
    - *(Answer to "How should fixing a receipt work?")* Full edit in place
11. I will want the ability to edit material orders as well - go ahead and update the PRD, plan, and CLAUDE.md to reflect this change.
    - *(Answer to "Who should be able to edit a saved material order?")* Any employee
    - *(Answer to "Should the REST API also allow editing orders and receipts?")* API edits too (Recommended)
12. Manual checks pass

### Summary
- **Outcome:**
  - **Models:** `SupplierReceipt` (date, supplier, reference #, type Delivery / Opening balance / Stock count adjustment, notes, received by) and `SupplierReceiptLine` (variant, non-zero quantity). The database enforces one line per color per receipt and no zero quantities. `ProductVariant.is_archived` covers a color archived itself or through its product.
  - **TDD cycle 1, stock moves by line quantity and the receipt is saved with its lines:** `create_receipt` runs in one transaction and increments stock in SQL (`F()`), so concurrent saves can't overwrite each other.
  - **TDD cycle 2, bad input is rejected and nothing is saved:** no lines, zero, non-whole or duplicate quantities raise `ValidationError` before anything is written, and a failure mid-save rolls everything back.
  - **Other service behavior:** one warning per negative line, before → after stock for each line, an optional date (default today), and archived colors can be received.
  - **Receipt pages, manager-only (403 for others):** a list (newest first, 25 per page, totals at the current price), a detail page, and a create form.
    - The form has the header fields, help text on the sign of quantities, an HTMX "Add line", inline errors, and live line and grand totals in `core/static/js/line-entry.js`.
    - After saving, the detail page shows each color's stock before → after, once.
    - "Opening balance" isn't offered on the form; it's reserved for new colors in Phase 4.
  - **Variant type-ahead (`/inventory/variants/search/`):** open to every logged-in employee, since orders will use it. Every word must match the product or color. It shows the swatch, on-hand stock and an Archived badge, sorts archived colors last, returns at most 10, and sends price to managers only.
  - **Receipt editing (added at the user's request):** `update_receipt` replaces the receipt's lines and header and moves stock only by the difference, so each color's stock still equals the sum of its receipt lines. It locks the receipt while saving.
    - Each edit is logged in a new `SupplierReceiptEdit` (who, when, a readable list of changes) and shown as Edit history on the detail page.
    - Saving with no changes writes nothing. Edits that remove stock produce warnings, and an opening balance keeps its type. Receipts still can't be deleted.
  - **Admin:** receipts, their lines and their edit history are read-only. A superuser can still delete a receipt as a dev escape hatch, which does **not** reverse stock.
  - **Seed:** all stock now comes from receipts created through the service. Each color gets one Opening balance, then about 26 weeks of deliveries from 3 suppliers and 3 stock counts (some negative), all received by `manager`. The opening balance is worked out backward from each color's target, so the low-stock colors and the archived Hickory color end up where Phase 2 had them, and running stock never drops below 1 (tested).
  - **Docs:** the PRD, plan and CLAUDE.md now say orders and receipts can be edited (through update services, with an edit log) but never deleted. Any employee can edit orders, and the Phase 9 API gets PUT/PATCH but no DELETE. Phase 7 will build order editing.
  - **Checks:** 139 tests, Ruff lint and format clean, no missing migrations.
- **Deviations:**
  - **TDD scope:** I proposed three behaviors; the user approved only 1 and 2. The third, seeded stock equals the sum of receipt lines, became a normal test.
  - **Receipt editing reverses a PRD decision:** the PRD made receipts permanent and fixed with correcting entries. I flagged that and recommended a "Correct this receipt" button that saves a linked correcting receipt. The user chose full edit in place instead, and I added the edit log so receipts remain a reliable history.
  - **Order editing:** the user extended the same change to material orders. I recommended managers-only editing; the user chose any employee. The user took my recommendation to allow edits through the API. I chose the remaining defaults and listed them for the user: edited order lines keep their price snapshot, and editing needs an active job.
  - **Additions not in the plan:** the `/inventory/receipts/new/line/` route for "Add line" (now in the plan), the `is_archived` helper, and receipt totals calculated at the current product price, since receipts don't snapshot price.
- **Sideways:**
  - **TDD cycle 2 failed in the wrong way at first:** the zero and duplicate cases failed with `IntegrityError` from the new database constraints rather than an assertion. I explained this when presenting the red test. The mid-save rollback case already passed thanks to cycle 1's transaction, and I flagged it as a regression guard.
  - **Private formset method:** the first "Add line" view used Django's private `_construct_form`; I replaced it with a plain `LineForm` built with the right prefix.
  - **Search results clipped (found in the browser):** the dropdown was positioned inside the table's horizontal-scroll box. It is now positioned against the browser window and placed under its input by JS.
  - **Picked product didn't fill its row (found in the browser):** result buttons carry the same `data-on-hand` / `data-price` attributes as the row's cells and came first on the page, so the values were written into the clicked result, which was then removed with the list. Lookups are now limited to the row's own cells.
  - **Removed rows came back after a validation error (found in the browser):** the error page redrew every numbered slot, gaps included. It now redraws only rows that had input, and a test covers it.
  - **Missed doc line:** when receipts became editable I didn't update the Phase 9 "no PUT/PATCH" line in the plan. I caught it while updating the docs for order editing and fixed it with the user's API decision.
  - **Lint:** import order and a few long lines, fixed by hand.

## 2026-12-02 — Implemented Phase 2: products, colors, read-only inventory list, and the seed command

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 2`
2. Approved
3. Approved, go ahead and make it pass
4. *(Correction, after rejecting a shell command that edited the template)* Do not edit files directly from the command line - always use the Write/Edit tool so I can see the diff
5. Yes, move on to the seed refusal test
6. Approved, go ahead and make it pass
7. Yes, move on to the reset test
8. Approved, go ahead and make it pass
9. Yes, implement the rest of Phase 2
10. If a product only has a single color - can all of the column info be consolidated into the single row with the product name?
11. Revert the change so I can see the original implementation in the browser to compare
12. Keep the original - the single-row layout is difficult to read
13. I want to add an Extended Cost column on the far right that displays unit cost * units on hand. I also want the page to clearly display the total value of all inventory on hand
14. *(Correction)* You do not need to spin up a scratch server and take screenshots - I will manually verify each phase in the browser
15. Manual checks pass

### Summary
- **Outcome:**
  - **Models:** `inventory.Product` (name, unit, price, low-stock threshold default 10, active) and `ProductVariant` (color, blank = single color; quantity, may go negative; active; unique per product). Both are in admin, with quantity read-only. Deleting a product that has variants is blocked (`PROTECT`).
  - **TDD cycle 1, price is hidden from non-managers:** the inventory list shows price only when `user.is_manager`. The test searches the whole HTML for a distinctive price value.
  - **TDD cycle 2, `seed` won't overwrite existing data:** it raises a `CommandError` naming `--reset` and changes nothing. "Existing data" means any product or any non-superuser user, so a fresh database holding only a superuser can still be seeded.
  - **TDD cycle 3, reset keeps superusers and repeats exactly:** `seed --reset` deletes products, variants and non-superuser users. Two reset runs produce field-for-field identical data.
  - **Seed:** the catalog lives in `core/seed.py`, separate from the test factories. It has 31 roofing products (19 single-color), 4 colors deliberately at or below threshold, and one archived color (Timberline HDZ "Hickory") that still has stock. It creates `manager` (staff, manager role) and `user` (warehouse), and prints the demo password. **Temporary:** stock is set directly until Phase 3 adds receipts.
  - **Seed hardening after TDD:** the whole run happens in one transaction, so a failed build rolls back the reset. If a superuser holds a demo username, the command refuses with a clear message.
  - **Inventory list:** one row per active color, with each product name shown once as a header row, color swatches, and dashed circles for single-color items. Archived products and colors are hidden.
  - **Extended cost and total, manager-only:** an Extended Cost column (price × on hand) and a total inventory value, shown in a stat card and in a table footer row. The total is a database aggregate over active items. Both are manager-only, because extended cost ÷ on hand reveals the price.
  - **Money format:** a reusable `usd` template filter (`$1,234.56`, `-$127.50`) in `core/templatetags/money.py`.
  - **Docs:** README and CLAUDE.md list the `seed` command.
  - **Checks:** 68 tests, and Ruff lint and format are clean.
- **Deviations:**
  - **Swatch field:** I added an optional `swatch` hex field on variants, which the PRD doesn't list. The prototype hard-coded a color-name lookup; a stored field lets the Phase 4 product form set it.
  - **Single-row layout tried and dropped:** the user asked whether single-color products could be one row. I built it, then reverted it on request so the user could compare in the browser. The user kept the original grouped layout because the single-row version was harder to read.
  - **Extended cost and total:** added at the user's request; neither is in the PRD or plan. I made both manager-only without asking, since they reveal supplier price. The total excludes archived stock, so it matches the rows on screen.
- **Sideways:**
  - **Shell edit rejected:** I tried to change the template with an inline Python script run from the shell. The user rejected it because shell edits hide the diff, and I redid it with the Edit tool. That's now a saved preference.
  - **TDD scaffolding for cycle 3:** to get an assertion failure rather than a duplicate-username crash, I first wrote a deliberately naive `reset()` that deleted all users, superusers included, and said so when presenting the red test. The repeat-identical check passed without any code change, thanks to the fixed random seed; I flagged that it guards against regressions rather than driving code.
  - **Missing database mark:** a new non-manager test lacked `@pytest.mark.django_db` and errored on first run. It was a mechanical fix.
  - **Formatting:** Ruff wanted to expand the catalog table to about 150 lines. I wrapped it in `# fmt: off` and fixed the other formatting issues by hand.
  - **Unneeded screenshots:** I rendered pages from a scratch database and took headless-Edge screenshots in the scratchpad. The user said this isn't needed because they verify every phase in the browser, and that's now a saved preference. The screenshots did catch a heading misaligned beside the new stat card before hand-off.

## 2026-12-02 — Implemented Phase 1: project skeleton, login, and navbar shell

### Prompts
1. `/implement @prd/roofstock.md @plans/roofstock.md Implement Phase 1`
2. Go ahead with only 1 and 2
3. Approved, go ahead and make it pass
4. Yes, move on to the manager-only guard
5. Approved, go ahead and make it pass
6. Yes, implement the rest of Phase 1
7. *(Correction, during manual verification)* The text above all of the input text boxes is too close to the box. When the input box is selected, the active border cuts off the bottom of the text above it
8. That fixed things. Manual checks pass

### Summary
- **Outcome:**
  - A uv-managed Django 6.1 project (`config`) with the `accounts`, `core` and `inventory` apps. The custom `accounts.User` (with `role` and an `is_manager` helper) is in the first migration.
  - **TDD cycle 1, login required everywhere:** done with Django's `LoginRequiredMiddleware`, so new views are protected by default.
  - **TDD cycle 2, the manager-only guard:** `accounts.permissions.manager_required` returns 403 to non-managers and redirects anonymous users. Afterwards I added a class-based `ManagerRequiredMixin`, tested normally.
  - **Admin:** shows and filters by role. Users can be deactivated but not deleted.
  - **Auth pages:** login, logout (POST) and password change, using Django's built-in views with DaisyUI templates.
  - **Navbar:** manager-only items are hidden from non-managers, and Admin shows only for staff. Jobs, Orders, Receipts and Analytics use plain paths and 404 until their phases are built.
  - **Placeholder:** the Inventory page is a placeholder.
  - **CSS and JS:** built by `manage.py tailwind build|watch` (pytailwindcss, Tailwind v4.3.5), with DaisyUI 5.8.3 vendored at `tailwind/daisyui.mjs`. The compiled CSS is gitignored. HTMX 2.0.11 is vendored.
  - **Checks:** Ruff config is in `pyproject.toml`. There are 29 pytest tests, covering the guard, navbar per role, auth flows, admin and smoke checks, and they run in under a second with a fast test hasher.
  - **Docs:** `CLAUDE.md` gained Commands and Conventions sections, now that the tooling exists. `README.md` has setup steps.
- **Deviations:**
  - Of the three proposed TDD behaviors, the user kept only login-required and the manager guard. Navbar visibility was tested normally after the cycles.
  - Superusers are not treated as managers; access follows `role` only, as the PRD says. I flagged this, and it was not changed.
- **Sideways:**
  - **Labels jammed against inputs:** the user found the form labels pressed against the inputs, with the focus outline cutting off the label text. I had used DaisyUI 4's `form-control`, which DaisyUI 5 removed. I switched both forms to DaisyUI 5's `fieldset` and `fieldset-legend` and confirmed the fix with headless-Chrome screenshots. My own screenshot pass before handing over had missed it.
  - **Mixin bug before testing:** `ManagerRequiredMixin` first called `is_manager` on `AnonymousUser`, which would have raised an error. I caught it while writing the mixin and added tests that bypass the login middleware.
  - **Screenshot server:** the "failed" notifications came from the scratch dev server used for screenshots, which I stopped on purpose.

## 2026-12-02 — Broke the PRD into a 9-phase plan and wrote the initial CLAUDE.md

### Prompts
1. `/prd-to-plan @prd/roofstock.md`
2. Merge 10 and 11, merge 12 and 13, fold 8 into 3
3. *(Correction, after rejecting the first write of the plan file)* Can we build the seed command earlier in the implemenation so that the website has realistic data from an earlier stage?
4. yes, write the plan
5. Create the initial CLAUDE.md for this project. Keep it to about 20-30 lines. Include only: (1) a one-line project description, (2) the approved technology stack and package manager, (3) durable, project-wide architecture decisions already established in the PRD, (4) short pointers to the PRD, plan, and prototypes instead of repeating their details. Do not add commands yet because the project tooling has not been installed or verified. Do not predict project structure, paths, template conventions, URL conventions, or testing commands that do not exist yet. Do not copy business requirements, user stories, implementation phases, rejected alternatives, or detailed feature rules into CLAUDE.md. Do not invent new architectural conventions.
6. Append a session log to PROMPTS.md at the repo root, under today's date, newest entry at the top. Record every prompt I gave you this session, in order, including any corrections. End the entry with a short summary: the outcome, any places where I deviated from a recommended answer or asked follow-up questions, and anything that went sideways.
7. *(Correction, after rejecting the first draft of this log entry)* I agree with the PRD's decision to not have a separate stock movement ledger. The intended scale of this project does not require the separate ledger. Make a note to disregard the research's recommendation.

### Summary
- **Outcome:**
  - `plans/roofstock.md` has 9 vertical-slice phases:
    1. skeleton, login and navbar
    2. products, read-only inventory list and the start of `seed`
    3. supplier receipts with type-ahead line entry
    4. product management
    5. inventory search, sort and filter
    6. jobs
    7. material orders
    8. Analytics dashboard
    9. REST API

    The header records the durable decisions: namespaced URL paths, models and owning apps, the two stock services, the manager-only check and price hiding, and the seed growing phase by phase.
  - `CLAUDE.md` (about 25 lines) holds the stack, the PRD-level architecture decisions, and pointers to the PRD, plan and prototypes. It has no commands or predicted conventions.
  - A dated note at the top of `docs/research/inventory-count-accuracy.md` says to disregard its separate `StockMovement` ledger recommendation.
  - Nothing was committed.
- **Deviations:**
  - Of the 13 phases I first proposed, the user merged the two Analytics phases and the two API phases, and folded the type-ahead/HTMX line-entry phase into the receipts phase.
  - The user then moved the seed command earlier. Instead of a separate phase late in the plan, it starts in Phase 2 and grows with receipts (3), jobs (6) and orders (7). The tradeoff: between Phases 2 and 3, seeded stock counts are set directly, with no receipts behind them.
  - **Ledger conflict resolved:** the user confirmed the PRD's decision to have no separate stock ledger, because the project's scale doesn't need one. This settles the conflict with the 2026-11-30 research entry, which recommended a `StockMovement` model.
- **Sideways:**
  - The first plan write was rejected because the seed was still in the late position. I proposed the incremental-seed layout and wrote the plan only after the user confirmed it.
  - The URL paths in the plan header (for example `/inventory/receipts/`, `/jobs/`, `/api/v1/...`) are my own proposal. The PRD doesn't fix them, so they should be treated as decided by the plan, not by the PRD.
  - The first draft of this log entry was rejected. It still listed the ledger conflict as unconfirmed, and the user resolved that conflict before the entry was written.

## 2026-11-30 — Grilled the RoofStock plan, prototyped two screens, wrote the PRD

### Prompts
1. `/grill-me @docs/project-idea.md`
2. Go with Option B in case I need the differentiation in the future
3. Option A, price on the parent product
4. Does Option A involve some kind of transaction history model that is separate from the Products and ProductsVariant models?
5. Option A, allow negative stock with a warning
6. Option A, and I agree with the job rule
7. Option A, allow archiving with stock and show a warning
8. `/prototype`
9. Go with A, but with B's Navbar. Get rid of the "After" column. For managers, add a "Price per Unit" column. Archived variants should be available for sending out and for returns - a discontinued shingle might be sent out for a small repair
10. *(Correction, after rejecting my edits to the prototype)* You don't need to change the prototype - just note those changes for the implementation
11. Option B, per product threshold with a default of 10
12. Option A, and both points work for me
13. Option A, snapshot pricing
14. Option A, Price is what we pay the supplier
15. Option A, closing is manager-only, and use type-ahead search
16. Option A, a crew leader user is not needed, keep factories for tests only
17. Option A, and I agree on password change
18. Go with A
19. Option A, and those assumptions are fine
20. Option A, and the Ruff setup is fine
21. Option A, and add the API docs
22. Option A, and yes add a Unit field
23. Walk me through how a receipt of a new inventory shipment is entered? Is it like entering a material order for a job or is it its own unique page/process?
24. Yes, allow negatives on any type with a warning
25. `/prototype the Analytics page`
26. The page is completely blank - the prototype switcher is present but does not switch between anything
27. Go with A, and I agree on both points
28. `/to-prd`
29. *(Correction, after rejecting the first PRD draft)* Please be more succint where possible
30. Append a session log to PROMPTS.md at the repo root, under today's date, newest entry at the top. Record every prompt I gave you this session, in order, including any corrections. End the entry with a short summary: the outcome, any places where I deviated from a recommended answer or asked follow-up questions, and anything that went sideways.

### Summary
- **Outcome:** An 18-question grilling of `docs/project-idea.md` covered:
  - roles
  - the product/color model
  - stock updates
  - whether orders and receipts can be changed after saving
  - archiving
  - the order screen
  - the inventory list
  - API login
  - Analytics
  - receipts
  - jobs
  - seed data
  - user management
  - app layout
  - Tailwind build
  - testing
  - API scope
  - the product form

  Two throwaway UI prototypes were built in `prototypes/`:
  - `material-order-ui.html`, where the line-table version was chosen
  - `analytics-ui.html`, where the dashboard grid was chosen

  The final PRD is `prd/roofstock.md`. No application code was written and nothing was committed.
- **Deviations:**
  - **Overridden recommendations:**
    - Chose a custom User model with a `role` field over Django Groups.
    - Put price on the parent Product instead of each color.
    - Chose one inventory row per color over one row per product.
    - Declined a crew-leader demo user.
  - **Combined or changed answers:**
    - The order screen combines version A's table with version B's navbar, drops the "After" column, and adds Price per unit for managers.
    - Archived colors can be sent out as well as returned. I had proposed returns only.
  - **Follow-up questions:**
    - Whether "stored quantity" meant a separate history model. Answer: no, the order and receipt lines are the history.
    - How entering a supplier receipt differs from a material order. This raised a new decision: negative receipt lines are allowed on any type, with a warning.
- **Sideways:**
  - **Rejected prototype edits:** After choosing the order layout, I started editing the prototype. The user rejected the edits; they only wanted the changes noted for the implementation.
  - **Blank Analytics page:**
    - *Cause:* The Analytics prototype first loaded as a blank page because product color IDs were off by one (the generator looked up `501`, but the IDs started at `500`).
    - *Why it slipped through:* Node isn't installed, so I handed it over without running it.
    - *How it was caught and fixed:* The user reported it. I then found headless Chrome on the machine, read the console error, fixed the bug, and checked screenshots of all three versions.
  - **Business theme never loaded:** The screenshots also showed the DaisyUI Business theme wasn't loading, because the CDN file lacks the extra themes. This left the dark-mode chart labels nearly invisible, and I fixed it in the Analytics prototype. The material order prototype has the same bug and was left unfixed, noted in the PRD. It was never tested in a browser.
  - **PRD too long:** The first PRD draft was rejected as too long and was rewritten at about half the length.
  - **Conflicts with the earlier research session:** The previous entry recommended a separate `StockMovement` ledger model. In this session I recommended against a separate ledger (order and receipt lines are the history), and the user agreed. I didn't point out that this contradicts the earlier research, so that difference should be confirmed on purpose before implementation.

## 2026-11-30 — Researched inventory count accuracy; discussed a stock ledger model

### Prompts
1. `/research How do modern commercial inventory management systems keep inventory counts accurate?`
2. With your recommendation of a ledger for RoofStock, would that ledger be its own Python model separate from the Products model?
3. Append a session log to PROMPTS.md at the repo root, under today's date, newest entry at the top. Record every prompt I gave you this session, in order, including any corrections. End the entry with a short summary: the outcome, any places where I deviated from a recommended answer or asked follow-up questions, and anything that went sideways.

### Summary
- **Outcome:** A background agent wrote `docs/research/inventory-count-accuracy.md`, citing a source for each claim (Odoo, Dynamics 365, Shopify, Square, NetSuite, Oracle, PostgreSQL and Django docs). It covers the ledger of stock movements, on-hand vs. reserved vs. available stock, preventing overselling, cycle counting, adjustment reason codes, accuracy (IRA) metrics and keeping channels in sync. The repo had no convention for research notes, so it created `docs/research/`. Nothing was committed. Recommendation, not yet built: a separate `StockMovement` model with a foreign key to `Product`. `Product.quantity` would be a stored running total, updated with `F()` inside `transaction.atomic()` through a single `record_movement` service. Manager edits to quantity would be recorded as adjustment movements with a reason, and corrections would be added as reversing movements instead of edits or deletes.
- **Deviations:** No recommendations were overridden and there were no corrections. There was one follow-up question, about whether the ledger should be its own model. Claude said yes, and flagged two open design decisions: whether the ledger's foreign key should point at a per-color variant (requirement 4), and whether to use a single `StockMovement` table or derive stock from the order and receipt line tables (Claude recommends the single table).
- **Sideways:** Some primary sources could not be fetched (help.sap.com pages didn't render; gs1.org returned 403). Seven claims are therefore tagged **[unverified]** in the research note, including SAP cycle counting, RFID details and an official IRA definition. The research skill asks for a background agent; the agent that was already running it did the work itself instead of starting another one. The SQLite point (`select_for_update()` does nothing there) came from the research agent and was passed on without Claude checking it independently. The ledger advice was based only on `docs/project-idea.md`, because no application code exists yet.