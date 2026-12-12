# Phase 6 manufacturing rules and verification

Configure the inventory asset accounts and the manufacturing WIP and production loss accounts before releasing a work order. Inventory supports separate raw-material and finished-goods asset accounts. Manufacturing supports an optional scrap expense account. The work order keeps the account mappings in effect at release.

Approve a BOM version before using it on an order. Approval validates the component graph for cycles. Release converts and rounds requirements to the component's base unit precision, freezes the planned quantities and material estimate, and reserves stock. Replace a reservation with manufacturing approval when the job needs a different lot or additional material.

Schedules use an IANA timezone, selected weekdays, an inclusive effective date range, and dated run or skip exceptions. Processing advances a watermark through dates already evaluated, including skipped dates. Schedule edits affect future processing. Each generated order has a unique schedule and occurrence date within the business, so retrying a run or restarting a worker cannot create a second order for that date.

## Production postings

| Activity | Accounting and stock effect |
| --- | --- |
| Production material issue | Issues the reserved lot at its inventory carrying cost and transfers that value to WIP. |
| Normal waste | Reduces raw stock and adds its cost to WIP. The cost is absorbed into output without counting the waste as productive input. |
| Abnormal material loss | Reduces raw stock and charges the production loss account immediately. |
| Labor and overhead | Transfers an approved allocation from a posted expense debit to WIP. Allocations across orders cannot exceed the source debit. |
| Accepted output | Releases the finished batch to eligible inventory and transfers its allocated value from WIP. |
| Rejected or scrapped output | Charges the allocated value to the production loss or configured scrap account. The batch stays unavailable for sale. |
| Quarantined or rework output | Holds the batch out of sellable inventory until a later inspection establishes a final disposition. |

Costs pool on the order. The least-covered BOM component determines the quantity supported by productive material issues. Each finalized batch draws its share from the remaining WIP according to its quantity and the remaining supported output. An authorized variance requires a reason. Closing requires a disposition and finalization for all staged batches, with approval for any remaining WIP or quantity variance. Post known labor and overhead before finalizing the batch that should absorb them.

Completion posts inventory, journals, batch genealogy and order state in the same transaction. The business transaction lock serializes completion, including requests with different idempotency keys. Each output links to the productive material issues recorded on the order at its finalization. When an order pools material across multiple output batches, these links identify potentially affected batches. Purchase receipts and sales allocations provide the upstream and downstream links. Batch profit uses attributable net sales less net cost of sales and recorded batch losses.

The order's dated execution is recorded in its material issues, production outputs, inspections and costs. Material issue lines are the inventory movements linked to a consumption transaction. Each inspection saves its checklist results with the quality check, and labor and overhead share the `production_costs` table with the source journal line and cost kind.

## Scenario evidence

The [manufacturing integration scenarios](../backend/tests/integration/test_manufacturing.py) cover stock shortage at release, frozen BOM requirements after approval of a later recipe, partial production, cost absorption limits, quality and rollback, concurrent completion, receipt-to-sale genealogy, and Friday recurrence with exceptions.

| Scenario | Reconciliation |
| --- | --- |
| Partial output and rejection | 30 of raw material plus 15 of labor and overhead produces 45 of WIP. Four accepted units absorb 18, leaving 27 in WIP. Six rejected units expense the remaining 27. One accepted unit sells for 20 with a cost of 4.50, leaving 3 units on hand and 15.50 of realized batch profit. |
| Material waste | Four raw units costing 3 each leave stock. Two productive units and one unit of normal waste move 9 into WIP, then into two finished units. One unit of abnormal loss expenses 3 directly. Final WIP is zero. |

The [browser scenario](../frontend/tests/e2e/manufacturing.spec.js) opens a planned order through the authenticated workspace and checks its BOM requirement and remaining output.
