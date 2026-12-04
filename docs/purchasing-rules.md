# Purchase orders, receiving, and receipt matching

Configure the inventory asset account in Inventory Policy, then choose distinct liability accounts for receipt clearing and supplier payables under **Purchase orders → Purchase account mappings**. Posting requires both purchase posting and accounting posting permissions. Order approval requires purchase approval permission.

1. Save and approve an order. Each order line retains the ordered unit, converted base quantity, and cost per base unit.
2. Open the approved order and post a receipt. Each line accepts a partial quantity in the ordered unit and an optional purchased batch. Quantities above the remaining order amount are rejected. A valued receipt debits inventory and credits receipt clearing.
3. Open the receipt and create the supplier invoice from the quantities you want to match. Posting debits the receipt's original clearing account and credits supplier payables, without another stock movement. Invoice due dates use the supplier terms captured at draft creation. An invoice may match several receipts for the same supplier through the API.

The purchase lists can be filtered by supplier. Supplier transaction history includes receipts and invoices.

Values are rounded half-up to currency cents when received. Partial matches consume a proportional amount of the original receipt value, and the last match consumes the remaining cents. While goods remain unmatched, their recorded cost remains in receipt clearing. Entries and stock changes commit atomically. POST and PATCH commands use an idempotency key.

This workflow applies the order cost to received quantities and bills at the matched receipt value. Purchase settlements, supplier returns, tax, discounts, invoice price differences, and landed charges require additional workflows. See the [OpenAPI contract](openapi.json).
