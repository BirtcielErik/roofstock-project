# How commercial inventory systems keep counts accurate

**Question:** How do modern commercial inventory management systems keep inventory counts accurate?

> **Note (2026-12-02):** Disregard the recommendation of a separate `StockMovement` ledger model. As the PRD (`prd/roofstock.md`) decided, RoofStock has no separate ledger: material order lines and supplier receipt lines are the stock history. The project's intended scale doesn't need a separate ledger. The rest of this research still applies as background.

**Researched:** 2026-11-30. Sources are vendor documentation, first-party API references, source code, and standards bodies. Each claim links to its source. Claims I could not confirm from a primary source are marked **[unverified]** and also listed at the end.

## Summary

Commercial systems use two loops. The **preventive loop** keeps the recorded number right as stock moves:

- Every change is an append-only transaction (a stock move or ledger entry) with a reason and a reference document.
- On-hand, reserved, and available are kept as separate quantities.
- Writes are atomic and concurrency-safe. Systems use row locks, database-side increments, compare-and-swap, and idempotency keys.

The **corrective loop** finds and fixes drift between the record and the shelf:

- Cycle counts are scheduled by ABC class, frequency, or threshold.
- Counts are blind, and variances are checked against tolerances.
- Out-of-tolerance counts go to recount or approval.
- Approved variances post as adjustment transactions, which keeps the audit trail.
- Accuracy is measured as a hit rate, or inventory record accuracy (IRA).

---

## 1. Transaction ledger and real-time (perpetual) updates

- **Odoo uses stock moves as the ledger.** Applying a count does not overwrite the quantity. `_apply_inventory` builds `stock.move` records to or from the product's `property_stock_inventory` location (a virtual "inventory adjustment" location). It flags them `'is_inventory': True` and validates them with `moves._action_done()`. ([odoo/odoo 18.0 `stock_quant.py`](https://raw.githubusercontent.com/odoo/odoo/18.0/addons/stock/models/stock_quant.py))
- Applying an adjustment in Odoo "creates a stock move line that appears in the Moves History report for traceability." Entering a counted quantity only records the count. Stock changes when the count is *applied*, and Odoo asks for confirmation if stock moved after the count. ([Odoo 18 docs: Inventory adjustments](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/inventory/warehouses_storage/inventory_management/count_products.html))
- **Dynamics 365 derives on-hand from transactions.** "The on-hand inventory list provides a summarized view of all inventory and warehouse transactions." It "is automatically updated when transactions are made in inventory." Users can drill from any on-hand figure to the **Inventory transactions** and **Warehouse transactions** behind it. ([Microsoft Learn: Inventory on-hand list](https://learn.microsoft.com/en-us/dynamics365/supply-chain/inventory/inventory-on-hand-list))
- **Square stores movements and computes the count.** An `InventoryAdjustment` moves a quantity from one state to another, for example `IN_STOCK` to `SOLD` on a sale or to `WASTE` for damage. "InventoryPhysicalCount is a provided value and InventoryCount is a computed value." Square recalculates the count on each adjustment or physical count. A physical count replaces the computed estimate. In Square's example, a computed 94 became a counted 93. ([Square: Inventory API overview](https://developer.squareup.com/docs/inventory-api/what-it-does))
- **Perpetual vs. periodic.** Odoo's valuation docs describe *manual* valuation (people physically count products) and *automated* valuation (Odoo creates valuation entries as stock moves happen). The page does not use the words "perpetual" or "periodic." Mapping manual and automated onto those terms is my inference. ([Odoo 18 docs: Using inventory valuation](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/inventory/product_management/inventory_valuation/using_inventory_valuation.html))

## 2. On-hand vs. reserved vs. available (ATP)

- **Shopify** tracks named quantity states per location: `available`, `committed`, `reserved`, `damaged`, `safety_stock`, `quality_control`, and `incoming`. **`on_hand` = available + committed + reserved + damaged + safety_stock + quality_control.** `incoming` is not counted as on hand. `committed` is "managed by Shopify through actions such as creating and fulfilling orders" and cannot be changed through the API. ([Shopify: Manage inventory quantities and states](https://shopify.dev/docs/apps/build/orders-fulfillment/inventory-management-apps/manage-quantities-states))
- **Dynamics 365** defines **Available physical = Physical inventory − Physical reserved**. It defines **Total available = Available physical + Ordered in total − On order**. Items that are "Ordered reserved" "aren't physically available in inventory" and can't be picked. ([Microsoft Learn: Inventory on-hand list](https://learn.microsoft.com/en-us/dynamics365/supply-chain/inventory/inventory-on-hand-list))
- **Odoo** stores `quantity` and `reserved_quantity` on each quant (product × location × lot), and computes `available_quantity` from them. ([`stock_quant.py`](https://raw.githubusercontent.com/odoo/odoo/18.0/addons/stock/models/stock_quant.py)) Each operation type has a reservation policy: *At Confirmation*, *Manually*, or *Before scheduled date*. ([Odoo 18 docs: Reservation methods](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/inventory/shipping_receiving/reservation_methods.html))

## 3. Concurrency control and preventing oversell

- **Database row locks.** In PostgreSQL, `SELECT ... FOR UPDATE` locks the rows it returns. This "prevents them from being locked, modified or deleted by other transactions until the current transaction ends." ([PostgreSQL docs: Explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html))
- **Odoo locks quants in raw SQL.** It runs `SELECT id FROM stock_quant WHERE id IN %s ORDER BY lot_id LIMIT 1 FOR NO KEY UPDATE SKIP LOCKED` when updating available quantity. ([`stock_quant.py`](https://raw.githubusercontent.com/odoo/odoo/18.0/addons/stock/models/stock_quant.py))
- **Database-side arithmetic (Django `F()`).** The docs say "having the database - rather than Python - update a field's value avoids a race condition." With a read-modify-write in Python, "the work of the first thread will be lost." ([Django docs: Query expressions, F()](https://docs.djangoproject.com/en/stable/ref/models/expressions/))
- **Django `select_for_update()`** "lock[s] rows until the end of the transaction" and must run inside `transaction.atomic()`. **On SQLite it "will have no effect."** The `postgresql`, `oracle`, and `mysql` backends support it. Use `TransactionTestCase` to test it, because `TestCase` wraps each test in a transaction. ([Django docs: QuerySet API, select_for_update](https://docs.djangoproject.com/en/stable/ref/models/querysets/))
- **Compare-and-swap (Shopify).** Quantity mutations accept `changeFromQuantity`, the last known value. If the current value differs, "the mutation fails with a `CHANGE_FROM_QUANTITY_STALE` error." ([Shopify: quantities and states](https://shopify.dev/docs/apps/build/orders-fulfillment/inventory-management-apps/manage-quantities-states))
- **Idempotency keys.**
  - Shopify's `@idempotent(key: ...)` directive guards against "duplicate adjustments caused by race conditions or network failures." It is required on inventory mutations as of API 2026-04. ([Shopify: quantities and states](https://shopify.dev/docs/apps/build/orders-fulfillment/inventory-management-apps/manage-quantities-states))
  - Square's `BatchChangeInventory` takes an `idempotency_key`, described as "a client-supplied, universally unique identifier (UUID) for the request." ([Square API reference: BatchChangeInventory](https://developer.squareup.com/reference/square/inventory-api/batch-change-inventory))
- **Central soft reservations across channels (Dynamics 365 Inventory Visibility).**
  - The feature targets organizations with "at least two different systems that are directly taking outbound orders" that want to stop double-booking "the last piece of stock."
  - Each channel calls the reserve API. The service validates the request against an *available-for-reservation* (AFR) calculated measure and rejects requests that exceed it. In Microsoft's example: AFR = `fno.availphysical + pos.inbound − pos.outbound − iv.SoftReservPhysical` = 70 + 50 − 20 − 90 = 10.
  - When the ERP order reaches hard reservation, the soft reservation is "offset."

  ([Microsoft Learn: Inventory Visibility reservations](https://learn.microsoft.com/en-us/dynamics365/supply-chain/inventory/inventory-visibility-reservations))

## 4. Adjustments, reason codes, and audit trail

- **Shopify** quantity changes take a `reason` from a fixed list of 17 values. Examples are `correction`, `cycle_count_available`, `damaged`, `received`, `restock`, and `shrinkage`. Changes can also carry `referenceDocumentUri`, "a freeform URI that represents why the inventory change happened." For states other than `available`, a `ledgerDocumentUri` is required that "identifies the exact inventory movement in your system." ([Shopify: quantities and states](https://shopify.dev/docs/apps/build/orders-fulfillment/inventory-management-apps/manage-quantities-states))
- **Dynamics 365** cycle counting posts with a default *adjustment type code* set in Warehouse management parameters. ([Microsoft Learn: Cycle counting](https://learn.microsoft.com/en-us/dynamics365/supply-chain/warehousing/cycle-counting))
- **Odoo** posts adjustments as `is_inventory` stock moves to or from the inventory-adjustment location. They appear in Moves History and carry an accounting date. (Odoo sources in section 1.)

## 5. Cycle counting

- **ABC classes drive frequency.**
  - **Oracle E-Business Suite (EBS)** cycle count classes are built from an ABC analysis. Each class has the "number of times per year you want to count each item in this class." For example, class A counted 52 times a year means weekly. The scheduler uses class size, frequency, and the workday calendar to decide which items to count. ([Oracle EBS Inventory: Defining cycle count classes](https://docs.oracle.com/cd/E18727_01/doc.121/e13450/T291651T292438.htm))
  - **SAP S/4HANA** marks materials with a *cycle counting indicator* (A/B/C/D) and sets a counting interval for each indicator in Customizing. An ABC analysis program (RMCBIN00) can assign the indicators. **[unverified: the SAP Help pages didn't render when fetched, so this comes from search-result snippets of help.sap.com pages, e.g. [Cycle Counting Method of Physical Inventory](https://help.sap.com/docs/SAP_S4HANA_ON-PREMISE/91b21005dded4984bcccf4a69ae1300c/7861bd534f22b44ce10000000a174cb4.html)]**
- **Plans, thresholds, and spot counts (Dynamics 365).** Count work can be created in three ways:
  - by **threshold**, when a location drops below a quantity. In Microsoft's example, 60 units with a threshold of 40, then 25 picked, triggers a count.
  - by a scheduled **plan**, with a maximum number of counts and days between counts.
  - by hand, including **spot** counts.

  On-hand stock is *not blocked* while count work is open. ([Microsoft Learn: Cycle counting](https://learn.microsoft.com/en-us/dynamics365/supply-chain/warehousing/cycle-counting))
- **Per-location frequency (Odoo).** Each location has an *Inventory Frequency* in days. After counts are applied, the next count date is set automatically. An *Annual Inventory Day* (default December 31) schedules the full count. ([Odoo 18 docs: Cycle counts](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/inventory/warehouses_storage/inventory_management/cycle_counts.html))
- **Blind counts.** In Dynamics 365, "The system never shows the expected quantity to count. This design prevents intentional miscounts." A *Number of attempts* setting allows recounts on the device. ([Microsoft Learn: Cycle counting](https://learn.microsoft.com/en-us/dynamics365/supply-chain/warehousing/cycle-counting))
- **Tolerances, recount, and approval.**
  - **Dynamics 365:** a count outside a worker's *Maximum percentage limit* or *Maximum quantity limit* goes to *Pending review*. If no limits are set, any difference does. Supervisors accept or reject the count, and a rejected count is not posted. ([Microsoft Learn: Cycle counting](https://learn.microsoft.com/en-us/dynamics365/supply-chain/warehousing/cycle-counting))
  - **Oracle EBS:** adjustments beyond a quantity % or an adjustment value, where `(count qty − system qty) × item cost`, "are held for approval." Class-level tolerances override header-level ones. ([Oracle EBS](https://docs.oracle.com/cd/E18727_01/doc.121/e13450/T291651T292438.htm))
  - **NetSuite Smart Count:** counts move through Approved, Pending (out of tolerance or awaiting approval), Recount, and Rejected states. ([NetSuite: Smart Count dashboard portlets](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/article_1224100517.html))
  - **NetSuite WMS:** until a count is completed, "you cannot release or start a new inventory count for that item." (search snippet of [NetSuite: Completing Inventory Counts](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_155993309646.html), page not opened)

## 6. Full physical inventory

- Odoo's physical inventory screen lists every quant with **On Hand**, **Counted**, and **Difference** columns. You can request counts, record them, and then apply them. ([Odoo 18 docs: Inventory adjustments](https://www.odoo.com/documentation/18.0/applications/inventory_and_mrp/inventory/warehouses_storage/inventory_management/count_products.html))
- Its *Annual Inventory Day* sets the date of the full count. (Odoo cycle counts doc, section 5.)
- I could not confirm a vendor's "posting block" or warehouse freeze during a wall-to-wall count from a primary source. **[unverified]**

## 7. Barcode and RFID data capture

- **Dynamics 365** counts are entered on the Warehouse Management mobile app. The worker registers the location, item, and quantity. Count modes are user directed, system directed, grouped, and spot. ([Microsoft Learn: Cycle counting](https://learn.microsoft.com/en-us/dynamics365/supply-chain/warehousing/cycle-counting))
- **GS1 EPC/RFID.** The EPC memory bank of a RAIN RFID tag "contains the Electronic Product Code (EPC), which uniquely identifies the object to which the tag is or will be attached." GS1's Tag Data Standard defines EPC encodings for GS1 keys such as SGTIN, SSCC, GIAI, and GRAI. ([GS1 Support: How is data stored on a RAIN RFID tag?](https://support.gs1.org/support/solutions/articles/43000734153-how-is-data-stored-on-a-rain-rfid-tag-); [GS1 EPC Tag Data Standard](https://ref.gs1.org/standards/tds/); [GS1 Gen2 UHF air interface](https://ref.gs1.org/standards/gen2/))
- I did not confirm from a GS1 page that RFID allows bulk reads without line of sight, or that SGTIN = GTIN + serial number. gs1.org returned HTTP 403, and the TDS PDF could not be parsed. **[unverified]**

## 8. Multi-location and multi-channel sync

- **Shopify** keeps quantities per inventory item per location (see the quantities doc in section 2). Its webhook guidance:
  - Deduplicate deliveries with `X-Shopify-Webhook-Id`.
  - Order is not guaranteed, so sort by `X-Shopify-Triggered-At` or `updated_at`.
  - Because "Webhook delivery isn't always guaranteed," run reconciliation jobs that "periodically fetch data from Shopify."

  ([Shopify: Webhook best practices](https://shopify.dev/docs/apps/build/webhooks/best-practices))
- **Dynamics 365 Inventory Visibility** acts as the shared source of truth across order channels, using soft reservations and offsets (section 3).
- I did not confirm the exact `inventory_levels/update` webhook topic text or Square's inventory webhook names from primary pages. **[unverified]**

## 9. Measuring accuracy (IRA and hit/miss)

- **NetSuite Smart Count:** **IRA = Approved ÷ (Approved + Recount Suggested + Rejected) × 100**, shown per user. ([NetSuite: Smart Count dashboard portlets](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/article_1224100517.html))
- **Oracle EBS hit/miss:** a first count within the Hit/Miss % tolerance is a "hit." The tolerance "is used to evaluate the accuracy of your cycle counting procedures rather that the actually accuracy of inventory." ([Oracle EBS](https://docs.oracle.com/cd/E18727_01/doc.121/e13450/T291651T292438.htm))
- I did not verify a vendor-neutral or APICS/ASCM standard definition of IRA from a primary source. **[unverified]**

---

## Relevance to RoofStock (Django + SQLite)

These are inferences from the sources above, not vendor claims.

- **Use a ledger.** Record each material order line and receipt as a movement row with a signed quantity, user, timestamp, and reason. Update `Product.quantity` in the same `transaction.atomic()` block, so the count can always be rebuilt and audited.
- **Make decrements atomic.** Use `F("quantity") - n`. `select_for_update()` does nothing on SQLite, so on SQLite `F()` with `atomic()` is the practical guard. Lock rows only if the project moves to PostgreSQL.
- **Treat manual corrections as adjustments.** Post them as movements with a reason code such as "count correction" or "damaged". Don't edit `quantity` directly.

## Unverified claims

1. SAP S/4HANA cycle counting indicator, intervals, and RMCBIN00. These come from help.sap.com search snippets only, because the pages didn't render.
2. NetSuite WMS "cannot start a new count until completed." This comes from a search snippet; the page was not opened.
3. RFID bulk or no-line-of-sight reading, and SGTIN structure. gs1.org returned 403.
4. A freeze or posting block during a full physical inventory.
5. The exact Shopify `inventory_levels/update` and Square inventory webhook topics.
6. A standards-body (APICS/ASCM) definition of IRA.
7. The mapping of "perpetual vs. periodic" onto Odoo's automated vs. manual valuation.
