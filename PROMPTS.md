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