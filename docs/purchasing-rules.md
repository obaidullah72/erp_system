# Phase 4 purchasing, sales, and POS

## Configuration

An administrator configures inventory mappings in **Inventory → Stock availability → Inventory policy**, purchase mappings in **Purchases → Purchase orders**, and sales mappings and cash or bank payment methods in **Sales → Sales invoices**. A payment method records a confirmed receipt or disbursement against its configured asset account. The application does not initiate or confirm transfers with an external provider.

## Purchasing

Approve an order, receive all or part of the quantity, match the receipt to a supplier invoice, then post any payments from the invoice. The receipt debits inventory and credits receipt clearing. The invoice clears the original receipt account and credits supplier payables without increasing inventory again.

The standard receipt limit is the ordered base quantity. A configured percentage tolerance and purchase approval permission are both required for over-receipt. Order details show gross received, returned, and unreceived quantities. A return does not reopen the purchase commitment.

A receipt can include a landed charge billed by the same supplier. The system allocates the charge by goods value, or by base quantity if every goods value is zero. Cumulative rounding allocates the entire charge to the nearest cent. The total capitalized value enters receipt clearing and is matched by the invoice. The approved invoice discount posts to the configured expense variance account. Recoverable tax uses the purchase policy rate captured when the invoice is drafted and applies after the discount.

When a separate carrier bills freight at receiving, enter the supplier, carrier invoice number, amount, and optional due date on the receipt. The same allocation basis adds freight to inventory. Receipt clearing carries the goods supplier amount only. A separate carrier payable posts in the receipt journal and can be settled from **Supplier invoices**. Neither the carrier invoice nor the goods invoice increases received quantity a second time. When goods are returned, the historical external freight share comes out of inventory and posts to the purchase variance expense account. The carrier bill stays payable until settled or adjusted separately.

Return unbilled goods from the receipt to reduce receipt clearing and the available matching quantity. Return billed goods from the supplier invoice to reduce payables, reclaim the original receipt cost and reverse the corresponding tax and discount. For amounts above the unpaid invoice balance, select the original payment only after the supplier has reimbursed the business. That reimbursement is recorded against the original payment account. A return can be rejected if the recorded quantity or value can no longer be removed from the original stock bucket.

## Selling and checkout

Create a sales draft or use **Sales → POS checkout**. Product search accepts name, SKU and barcode. The operator can select a warehouse, unit, and optional eligible batch and see available base stock and the selected price list. Prices come from the retail or wholesale catalog. Discounts require sales approval and remain subject to the minimum selling price. The invoice snapshots the line price, quantity, terms, and tax.

Posting credits sales revenue and any tax liability, debits receivables, and posts the inventory issue and cost of goods sold. POS can record one confirmed payment in the same transaction. A walk-in transaction requires full payment. An unpaid balance requires a customer and must fit the customer's credit limit. Subsequent payments can be posted from the invoice. Cash or bank moves only when a payment is recorded. The invoice separates total, payments, credits, refunds and balance, and provides a printable view.

Sales returns reference the original stock allocation. Resalable goods return at historical issue cost. Quarantined goods go to a separate ineligible batch. Damaged goods do not return to stock and their cost remains expensed. The return credits the customer for the original net price and tax in proportion to returned units. Refunds above the unpaid balance require refund permission and a confirmed refund against an original payment. Reversal is restricted to posted invoices without payments or prior returns.

## Credit and debit notes

Use **Credit and debit notes** in Accounting, Sales, or Purchases to record a standalone price or charge adjustment against a posted invoice. A sales credit decreases receivables and a sales debit increases them. A supplier debit decreases payables and a supplier credit increases them. Select the associated income or expense account and, when appropriate, apply the original invoice tax rate. Notes create their own journals and do not move stock or cash.

If a credit exceeds the unpaid amount, choose a separate noncash party credit account. The remainder is recorded as an unapplied balance in **Accounting → Advances** and can be allocated to another posted invoice for the same party. Returns and notes share limits based on the original document value and tax. Reverse a note through a separate posting after correcting any settlements or allocations it funded.

## Transaction guarantees and boundaries

The stock ledger, journals, payment allocations and audit records commit together. The business lock serializes stock and settlement writes, and posting commands require an idempotency key. Inventory, payments and journals maintain tenant-scoped references. Repeated submissions with the same key and payload resolve to the original document.

Each settlement targets one invoice. Each refund or reimbursement targets one original payment. The sales and purchase policies use one configured tax rate per document.

See the implemented [OpenAPI contract](openapi.json) for route and payload details.
