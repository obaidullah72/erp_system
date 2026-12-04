# Phase 3 inventory rules

Configure the inventory asset, opening offset, and adjustment offset accounts from **Inventory → Stock availability → Inventory policy**. Accounts can be created there by users with chart-of-accounts permission. The asset mapping is fixed after the first stock event. Valued postings require both the applicable inventory permission and accounting posting permission.

## Quantities and allocation

- Original quantities and units are recorded alongside signed base quantities. Conversions must produce an exact quantity at the configured base-unit precision, up to six decimal places. Costs entered on receipts are per base unit in business currency.
- Negative stock is rejected. Availability excludes reserved, expired, rejected, and quarantined quantities. Expiry is valid through the expiry day in the business timezone. Damage and downward corrections can explicitly remove unusable stock.
- Physical allocation supports FEFO by default, with undated lots after dated ones. FIFO orders by batch receipt date. Ties use a stable creation-time and ID order. Reservations hold particular stock buckets and can be partially consumed before release.
- A balance represents one business, product, warehouse, and optional batch. The batch stock view reads the same projection. Transfers post source and destination legs synchronously in one transaction.

## Valuation and posting

Perpetual moving weighted average runs independently for each product/warehouse/batch balance. Stock value and journal amounts use currency cents with half-up rounding. Full depletion clears the entire remaining value. Transfers carry the exact value of the source legs. Customer and supplier returns use recorded original movement cost and are capped by the unreturned quantity. A source reversal writes opposite movements and reverses the original account entries when the required stock and carrying value are still present.

Opening stock and other nonzero changes to total business stock value post a balanced journal atomically through the accounting kernel. Stock transactions store their own source reference and journal ID. Subsequent master catalog price edits have no effect on inventory value. Posting dates are nondecreasing within each business and cannot be in the future. Historical reports sum immutable dated movements. An explicit reporting start date divides movements into opening and period activity.

Creating a count captures the current balance and carrying value at the session creation timestamp. Enter the count for that cutoff. Finalization applies the captured variance to live stock, preserving intervening movements. Positive variance uses the captured carrying cost or an explicit unit cost for a previously empty bucket. Shortages use live issue cost. Post at a later accounting date if movements have since advanced the ledger date.

## Concurrency and alerts

Stock commands, catalog mutations, and the accounting kernel take the business settings lock first. This serializes writes for a business, including creation of new balance buckets, and allows unrelated businesses to post independently. POST and batch PATCH commands require an idempotency key. Both legs, journal, audit and projections roll back on failure. A repeated posting returns the existing result.

Low-stock visibility uses usable quantities, each product's minimum stock, and optional warehouse-specific thresholds. One active alert per stock location is retained until recovery. Committed alert records are available through alert history. The Celery beat task scans for expiry-driven transitions every five minutes. Run a single scheduler with the existing worker. API reads also evaluate expiry directly.

Use [OpenAPI](openapi.json) for the route and request contracts. `GET /api/v1/inventory/reconciliation` compares current balances with the movement ledger and reports both the total value difference and the number of stock transactions whose movement value differs from their linked inventory asset posting. The transaction count exposes discrepancies that cancel out in the overall total.
