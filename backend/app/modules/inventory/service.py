"""Inventory commands. Callers own the database transaction and authorize the command."""
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from functools import cached_property
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.db.model_registry import Account, BusinessSettings, IdempotencyRecord, JournalEntryLine
from app.modules.accounting.posting import post_event
from app.modules.accounting.schemas import PostingEvent, PostingLine
from app.modules.audit_logs.service import audit
from app.modules.inventory import models as m
from app.modules.inventory.valuation import ASSET_FIELDS, inventory_asset, inventory_assets
from app.modules.master_data import models as master
from app.modules.master_data.repository import get_record, lock_business
from app.modules.master_data.service import active_ref
from app.shared.errors import BusinessError

ZERO = Decimal(0)
CENT = Decimal("0.01")
MAX_QUANTITY = Decimal("100000000000000")
MAX_VALUE = MAX_QUANTITY
RECEIPTS = {"stock_in", "increase", "customer_return"}


def invalid(message):
    raise BusinessError("invalid_inventory", message, 422)


def rounded(value, scale):
    return value.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)


def money(value):
    if abs(value) >= MAX_VALUE:
        invalid("Stock value is too large")
    result = value.quantize(CENT, rounding=ROUND_HALF_UP)
    if abs(result) >= MAX_VALUE:
        invalid("Stock value is too large")
    return result


def serialize(row):
    return {column.key: getattr(row, column.key) for column in row.__table__.columns}


def eligible(batch, day):
    return batch is None or (
        batch.status == "eligible" and (batch.expiry_date is None or batch.expiry_date >= day)
    )


class InventoryService:
    def __init__(self, db, business_id, actor_id=None, request_id=None):
        self.db = db
        self.business_id = business_id
        self.actor_id = actor_id
        self.request_id = request_id

    @property
    def settings(self):
        return self.db.get(BusinessSettings, self.business_id)

    @cached_property
    def today(self):
        return datetime.now(ZoneInfo(self.settings.timezone)).date()

    @property
    def policy(self):
        return self.db.get(m.InventoryPolicy, self.business_id)

    def record(self, model, record_id):
        return get_record(self.db, model, self.business_id, record_id)

    def audit(self, action, row):
        audit(self.db, self.business_id, self.actor_id, "inventory." + action, row, self.request_id)

    def execute(self, operation, key, payload, model, apply):
        # Shared first lock with catalog mutations and the accounting kernel. It also
        # covers new balance rows and idempotency keys that do not yet exist.
        lock_business(self.db, self.business_id)
        values = payload.model_dump(mode="json") if payload is not None else {}
        digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        existing = self.db.scalar(select(IdempotencyRecord).filter_by(
            business_id=self.business_id, operation=operation, key=key,
        ))
        if existing:
            if existing.request_hash != digest:
                raise BusinessError("idempotency_conflict", "Key already used with a different request")
            return self.record(model, existing.result_id)
        row = apply()
        self.db.flush()
        self.db.add(IdempotencyRecord(
            business_id=self.business_id, operation=operation, key=key,
            request_hash=digest, result_id=row.id,
        ))
        audit(self.db, self.business_id, self.actor_id, operation, row.id, self.request_id)
        self.db.flush()
        return row

    def product(self, product_id):
        product = active_ref(self.db, master.Product, self.business_id, product_id)
        if product.kind == "service":
            invalid("Services cannot hold stock")
        return product

    def warehouse(self, warehouse_id):
        return active_ref(self.db, master.Warehouse, self.business_id, warehouse_id)

    def batch(self, batch_id, product_id):
        if batch_id is None:
            return None
        batch = self.record(m.Batch, batch_id)
        if batch.product_id != product_id:
            invalid("Batch belongs to a different product")
        return batch

    def quantity(self, item):
        product = self.product(item.product_id)
        base = active_ref(self.db, master.Unit, self.business_id, product.base_unit_id)
        unit = active_ref(self.db, master.Unit, self.business_id, item.unit_id)
        factor = Decimal(1)
        if unit.id != base.id:
            conversion = self.db.scalar(select(master.ProductUnitConversion).filter_by(
                business_id=self.business_id, product_id=product.id, unit_id=unit.id,
                active=True, archived=False,
            ))
            if conversion is None:
                invalid("No active conversion is configured for this product and unit")
            factor = conversion.factor
        converted = item.quantity * factor
        if (converted >= MAX_QUANTITY or item.quantity != rounded(item.quantity, unit.precision)
                or converted != rounded(converted, base.precision)):
            invalid("Quantity does not fit the configured unit precision or range")
        self.batch(item.batch_id, product.id)
        return converted

    def balance(self, product_id, warehouse_id, batch_id, *, create=False):
        identity = dict(business_id=self.business_id, product_id=product_id,
                        warehouse_id=warehouse_id, batch_id=batch_id)
        row = self.db.scalar(select(m.StockBalance).filter_by(**identity))
        if row is None and create:
            row = m.StockBalance(**identity, on_hand=ZERO, reserved=ZERO, value=ZERO)
            self.db.add(row)
            self.db.flush()
        return row

    def allocation(self, item, warehouse_id, quantity, *, unusable=False):
        self.warehouse(warehouse_id)
        statement = (
            select(m.StockBalance, m.Batch)
            .outerjoin(m.Batch, m.StockBalance.batch_id == m.Batch.id)
            .where(m.StockBalance.business_id == self.business_id,
                   m.StockBalance.product_id == item.product_id,
                   m.StockBalance.warehouse_id == warehouse_id,
                   m.StockBalance.on_hand > m.StockBalance.reserved)
        )
        if item.batch_id is not None:
            statement = statement.where(m.StockBalance.batch_id == item.batch_id)
        received = func.coalesce(m.Batch.received_date, func.date(m.StockBalance.created_at))
        order = [received, m.StockBalance.created_at, m.StockBalance.id]
        if self.policy is None or self.policy.allocation == "FEFO":
            order.insert(0, m.Batch.expiry_date.asc().nulls_last())
        remaining = quantity
        result = []
        for row, batch in self.db.execute(statement.order_by(*order)):
            if not unusable and not eligible(batch, self.today):
                continue
            take = min(remaining, row.on_hand - row.reserved)
            if take <= 0:
                continue
            result.append((row, take))
            remaining -= take
            if remaining == 0:
                return result
        raise BusinessError("insufficient_stock", "Available stock is insufficient")

    def start(self, kind, document, *, reverses_id=None):
        if document.accounting_date > self.today:
            invalid("Inventory date cannot be in the future")
        last_date = self.db.scalar(select(func.max(m.InventoryTransaction.accounting_date))
                                   .where(m.InventoryTransaction.business_id == self.business_id))
        if last_date and document.accounting_date < last_date:
            invalid("Inventory date precedes the last posted stock event")
        row = m.InventoryTransaction(
            business_id=self.business_id, kind=kind, reference=document.reference,
            reason=document.reason, accounting_date=document.accounting_date,
            actor_id=self.actor_id, reverses_id=reverses_id,
        )
        row.id = uuid4()
        return row

    def movement(self, event, row, unit_id, original, quantity, value):
        if row.batch_id and quantity > 0 and event.kind not in {"production_finish", "transfer", "reversal", "sale_return", "customer_return"}:
            from app.modules.manufacturing.models import ProductionOutput

            output = self.db.scalar(select(ProductionOutput).filter_by(business_id=self.business_id, batch_id=row.batch_id))
            if output and (not output.finalized_on or output.disposition != "pass" or event.kind in {"opening", "purchase_receipt", "stock_in"}):
                invalid("Only production completion can add original stock to a manufactured batch")
        on_hand = row.on_hand + quantity
        carrying_value = money(row.value + value)
        if on_hand < row.reserved or carrying_value < 0:
            raise BusinessError("insufficient_stock", "The movement would leave negative stock or value")
        if on_hand >= MAX_QUANTITY or (on_hand == 0 and carrying_value != 0):
            invalid("Movement would leave an invalid quantity or residual value")
        row.on_hand = on_hand
        row.value = carrying_value
        line = m.InventoryMovement(
            business_id=self.business_id, transaction_id=event.id, product_id=row.product_id,
            warehouse_id=row.warehouse_id, batch_id=row.batch_id, unit_id=unit_id,
            original_quantity=original, quantity=quantity, value=value,
        )
        self.db.add(line)
        return line

    @staticmethod
    def issue_cost(row, quantity):
        return row.value if quantity == row.on_hand else money(row.value * quantity / row.on_hand)

    def issue(self, event, item, warehouse_id, quantity, *, unusable=False, allocation=None):
        allocations = allocation or self.allocation(item, warehouse_id, quantity, unusable=unusable)
        allocated = ZERO
        entered = ZERO
        lines = []
        for row, take in allocations:
            allocated += take
            cumulative = rounded(item.quantity * allocated / quantity, 6)
            original = cumulative - entered
            entered = cumulative
            if original <= 0:
                invalid("The allocation cannot represent the original unit to six decimal places; use the base unit")
            lines.append(self.movement(event, row, item.unit_id, -original, -take, -self.issue_cost(row, take)))
        return lines

    def finish(self, event, lines, *, offset_account_id=None, extra_offsets=(), permission='accounting:post'):
        policy = self.policy
        asset_values = defaultdict(lambda: ZERO)
        for line in lines:
            if line.value:
                if policy is None:
                    invalid("Configure inventory account mappings before posting")
                product_kind = self.record(master.Product, line.product_id).kind
                asset_values[inventory_asset(policy, product_kind)] += line.value
        if any(asset_values.values()):
            value = money(sum(asset_values.values(), ZERO))
            offset = offset_account_id or (
                policy.opening_account_id if event.kind == "opening" else policy.adjustment_account_id
            )
            if event.reverses_id:
                original = self.record(m.InventoryTransaction, event.reverses_id)
                original_lines = list(self.db.scalars(select(JournalEntryLine).where(
                    JournalEntryLine.entry_id == original.journal_id,
                    JournalEntryLine.business_id == self.business_id,
                ))) if original.journal_id else []
                if original_lines:
                    mappings = {str(i): line.account_id for i, line in enumerate(original_lines)}
                    journal_lines = tuple(
                        PostingLine(mapping=str(i), debit=line.credit, credit=line.debit)
                        for i, line in enumerate(original_lines)
                    )
                else:
                    invalid("Original journal is required to reverse a valued movement")
            else:
                offsets = [(offset, -value - sum((amount for _, amount in extra_offsets), ZERO)), *extra_offsets]
                if any(account in inventory_assets(policy) for account, amount in offsets if amount):
                    invalid("Inventory offsets must use a different account from inventory assets")
                entries = [(account, amount) for account, amount in [*asset_values.items(), *offsets] if amount]
                mappings = {str(index): account for index, (account, _) in enumerate(entries)}
                journal_lines = tuple(PostingLine(
                    mapping=str(index), debit=max(amount, ZERO), credit=max(-amount, ZERO),
                ) for index, (_, amount) in enumerate(entries))
            event.journal_id = post_event(self.db, PostingEvent(
                business_id=self.business_id, actor_id=self.actor_id, source_type="inventory",
                source_id=str(event.id), event=event.kind, accounting_date=event.accounting_date,
                currency=self.settings.currency, lines=journal_lines,
            ), mappings, str(event.id), request_id=self.request_id, permission=permission)
        self.db.add(event)
        self.db.flush()
        for product_id, warehouse_id in {(line.product_id, line.warehouse_id) for line in lines}:
            self.refresh_alert(product_id, warehouse_id)
        return event

    def opening(self, payload):
        self.warehouse(payload.warehouse_id)
        quantity = self.quantity(payload)
        batch = self.batch(payload.batch_id, payload.product_id)
        if batch and batch.received_date > payload.accounting_date:
            invalid("Stock receipt cannot precede the batch receipt date")
        event = self.start("opening", payload)
        existing = self.db.scalar(select(m.InventoryMovement.id).where(
            m.InventoryMovement.business_id == self.business_id,
            m.InventoryMovement.product_id == payload.product_id,
            m.InventoryMovement.warehouse_id == payload.warehouse_id,
            m.InventoryMovement.batch_id == payload.batch_id,
        ).limit(1))
        if existing:
            raise BusinessError("opening_exists", "Opening stock must precede other movements for this stock record")
        row = self.balance(payload.product_id, payload.warehouse_id, payload.batch_id, create=True)
        line = self.movement(event, row, payload.unit_id, payload.quantity, quantity, money(quantity * payload.unit_cost))
        return self.finish(event, [line])

    def adjust(self, payload):
        self.warehouse(payload.warehouse_id)
        quantity = self.quantity(payload)
        event = self.start(payload.kind, payload)
        if payload.reservation_id and payload.kind != "stock_out":
            invalid("Reservations can only be consumed by stock out")
        if payload.kind in RECEIPTS:
            batch = self.batch(payload.batch_id, payload.product_id)
            if batch and batch.received_date > payload.accounting_date:
                invalid("Stock receipt cannot precede the batch receipt date")
            row = self.balance(payload.product_id, payload.warehouse_id, payload.batch_id, create=True)
            if payload.kind == "customer_return":
                value, original = self.return_value(payload, quantity, event, incoming=True)
                payload_batch = original.batch_id
                if payload_batch != payload.batch_id:
                    invalid("Customer return must use the original batch")
            else:
                if payload.unit_cost is None:
                    invalid("A receipt requires a cost per base unit")
                if payload.original_movement_id:
                    invalid("Original movement is only supported for returns")
                value = money(quantity * payload.unit_cost)
            lines = [self.movement(event, row, payload.unit_id, payload.quantity, quantity, value)]
        elif payload.kind == "supplier_return":
            value, original = self.return_value(payload, quantity, event, incoming=False)
            if original.batch_id != payload.batch_id:
                invalid("Supplier return must use the original batch")
            row = self.balance(payload.product_id, payload.warehouse_id, payload.batch_id, create=True)
            lines = [self.movement(event, row, payload.unit_id, -payload.quantity, -quantity, -value)]
        else:
            if payload.unit_cost is not None or payload.original_movement_id:
                invalid("Issues use recorded carrying cost")
            allocation = self.consume_reservation(payload, quantity) if payload.reservation_id else None
            lines = self.issue(event, payload, payload.warehouse_id, quantity,
                               unusable=payload.kind in {"damage", "decrease"}, allocation=allocation)
        return self.finish(event, lines)

    def return_value(self, payload, quantity, event, *, incoming):
        if not payload.original_movement_id or payload.unit_cost is not None:
            invalid("Returns require an original movement and use its recorded cost")
        original = self.record(m.InventoryMovement, payload.original_movement_id)
        source = self.record(m.InventoryTransaction, original.transaction_id)
        allowed = {"stock_out"} if incoming else {"stock_in", "opening"}
        if (source.kind not in allowed or original.product_id != payload.product_id
                or original.warehouse_id != payload.warehouse_id):
            invalid("Movement is not an eligible original issue or receipt")
        if self.db.scalar(select(m.InventoryTransaction.id).filter_by(
            business_id=self.business_id, reverses_id=source.id,
        )):
            invalid("Original movement has been reversed")
        reversal = aliased(m.InventoryTransaction)
        prior_quantity, prior_value = self.db.execute(
            select(func.coalesce(func.sum(func.abs(m.InventoryMovement.quantity)), 0),
                   func.coalesce(func.sum(func.abs(m.InventoryMovement.value)), 0))
            .join(m.InventoryTransaction, m.InventoryMovement.transaction_id == m.InventoryTransaction.id)
            .where(m.InventoryTransaction.business_id == self.business_id,
                   m.InventoryTransaction.kind == event.kind,
                   m.InventoryTransaction.original_movement_id == original.id,
                   ~select(reversal.id).where(
                       reversal.reverses_id == m.InventoryMovement.transaction_id
                   ).correlate(m.InventoryMovement).exists())
        ).one()
        available = abs(original.quantity) - prior_quantity
        if quantity > available:
            invalid("Returned quantity exceeds the unreturned original quantity")
        event.original_movement_id = original.id
        value = abs(original.value) - prior_value
        return (value if quantity == available else min(value, money(abs(original.value) * quantity / abs(original.quantity)))), original

    def reserve(self, payload):
        quantity = self.quantity(payload)
        allocations = self.allocation(payload, payload.warehouse_id, quantity)
        for row, amount in allocations:
            row.reserved += amount
        reservation = m.StockReservation(
            business_id=self.business_id, reference=payload.reference,
            allocations=[{"balance_id": str(row.id), "quantity": str(amount)} for row, amount in allocations],
        )
        self.db.add(reservation)
        self.db.flush()
        self.refresh_alert(payload.product_id, payload.warehouse_id)
        return reservation

    def reservation_rows(self, reservation):
        return [
            (self.record(m.StockBalance, UUID(entry["balance_id"])),
             Decimal(entry.get("remaining", entry["quantity"])))
            for entry in reservation.allocations
        ]

    def guard_manufacturing_reservation(self, reservation_id, allow_manufacturing):
        if not allow_manufacturing:
            from app.modules.manufacturing.models import OrderMaterial

            if self.db.scalar(select(OrderMaterial.id).filter_by(
                business_id=self.business_id, reservation_id=reservation_id,
            )):
                invalid("Manage this reservation through its manufacturing order")

    def release(self, reservation_id, *, allow_manufacturing=False):
        self.guard_manufacturing_reservation(reservation_id, allow_manufacturing)
        reservation = self.record(m.StockReservation, reservation_id)
        if reservation.status == "active":
            rows = self.reservation_rows(reservation)
            for row, amount in rows:
                row.reserved -= amount
            reservation.status = "released"
            self.db.flush()
            self.refresh_alert(rows[0][0].product_id, rows[0][0].warehouse_id)
        return reservation

    def consume_reservation(self, payload, quantity, *, allow_manufacturing=False):
        self.guard_manufacturing_reservation(payload.reservation_id, allow_manufacturing)
        reservation = self.record(m.StockReservation, payload.reservation_id)
        rows = self.reservation_rows(reservation)
        if reservation.status != "active":
            invalid("Issue requires an active reservation")
        remaining = quantity
        allocations = []
        updated = []
        for (row, held), entry in zip(rows, reservation.allocations, strict=True):
            if row.product_id != payload.product_id or row.warehouse_id != payload.warehouse_id:
                invalid("Reservation belongs to a different product or warehouse")
            matches = payload.batch_id is None or row.batch_id == payload.batch_id
            take = min(remaining, held) if matches and eligible(self.batch(row.batch_id, row.product_id), self.today) else ZERO
            if take:
                allocations.append((row, take))
                row.reserved -= take
                remaining -= take
            updated.append({**entry, "remaining": str(held - take)})
        if remaining:
            raise BusinessError("insufficient_stock", "The reservation has insufficient eligible stock")
        reservation.allocations = updated
        if all(Decimal(entry["remaining"]) == ZERO for entry in updated):
            reservation.status = "consumed"
        return allocations

    def transfer(self, payload):
        if payload.source_warehouse_id == payload.destination_warehouse_id:
            invalid("Choose different source and destination warehouses")
        self.warehouse(payload.source_warehouse_id)
        self.warehouse(payload.destination_warehouse_id)
        for line in payload.lines:
            self.quantity(line)
        data = payload.model_dump(exclude={"lines"})
        row = m.StockTransfer(
            business_id=self.business_id, **data,
            lines=[m.StockTransferLine(business_id=self.business_id, position=index, **line.model_dump())
                   for index, line in enumerate(payload.lines)],
        )
        self.db.add(row)
        return row

    def post_transfer(self, record_id, accounting_date):
        from app.modules.inventory.schemas import Document, Item

        transfer = self.record(m.StockTransfer, record_id)
        if transfer.transaction_id:
            return transfer
        self.warehouse(transfer.destination_warehouse_id)
        event = self.start("transfer", Document(
            reference=transfer.reference, reason=transfer.reason,
            accounting_date=accounting_date or transfer.accounting_date,
        ))
        lines = []
        for line in transfer.lines:
            item = Item(product_id=line.product_id, unit_id=line.unit_id, quantity=line.quantity, batch_id=line.batch_id)
            outgoing = self.issue(event, item, transfer.source_warehouse_id, self.quantity(item))
            for line in outgoing:
                destination = self.balance(line.product_id, transfer.destination_warehouse_id, line.batch_id, create=True)
                lines.extend([line, self.movement(
                    event, destination, line.unit_id, -line.original_quantity, -line.quantity, -line.value,
                )])
            self.db.flush()
        transfer.transaction_id = self.finish(event, lines).id
        return transfer

    def count(self, payload):
        self.warehouse(payload.warehouse_id)
        seen = set()
        lines = []
        for index, line in enumerate(payload.lines):
            key = (line.product_id, line.batch_id)
            if key in seen:
                invalid("Count lines must identify distinct stock records")
            seen.add(key)
            product = self.product(line.product_id)
            base = self.record(master.Unit, product.base_unit_id)
            self.batch(line.batch_id, product.id)
            if line.counted != rounded(line.counted, base.precision):
                invalid("Counted quantity does not fit the product base unit")
            balance = self.balance(product.id, payload.warehouse_id, line.batch_id)
            expected = balance.on_hand if balance else ZERO
            if not expected and line.counted and line.unit_cost is None:
                invalid("A surplus in a previously empty location requires an explicit cost per base unit")
            if expected and line.unit_cost is not None:
                invalid("A count with existing stock uses the cutoff carrying cost for surplus")
            lines.append(m.StockCountLine(
                business_id=self.business_id, position=index, **line.model_dump(),
                expected_at_cutoff=expected, expected_value=balance.value if balance else ZERO,
            ))
        if payload.accounting_date > self.today:
            invalid("Count posting date cannot be in the future")
        row = m.StockCount(business_id=self.business_id, **payload.model_dump(exclude={"lines"}), lines=lines)
        self.db.add(row)
        return row

    def finalize_count(self, record_id, accounting_date):
        from app.modules.inventory.schemas import Document

        count = self.record(m.StockCount, record_id)
        if count.transaction_id:
            return count
        self.warehouse(count.warehouse_id)
        event = self.start("count", Document(
            reference=count.reference, reason=count.reason,
            accounting_date=accounting_date or count.accounting_date,
        ))
        lines = []
        for line in count.lines:
            difference = line.counted - line.expected_at_cutoff
            if not difference:
                continue
            product = self.product(line.product_id)
            row = self.balance(product.id, count.warehouse_id, line.batch_id, create=True)
            if difference > 0:
                cost = line.expected_value / line.expected_at_cutoff if line.expected_at_cutoff else line.unit_cost
                value = money(cost * difference)
            else:
                value = -self.issue_cost(row, -difference) if row.on_hand >= -difference else ZERO
            lines.append(self.movement(event, row, product.base_unit_id, difference, difference, value))
        count.transaction_id = self.finish(event, lines).id
        return count

    def reverse(self, record_id, payload):
        original = self.record(m.InventoryTransaction, record_id)
        if original.kind in {"purchase_receipt", "purchase_return", "sale_issue", "sale_return", "production_consume", "production_finish"}:
            invalid("Reverse this movement through its source document workflow")
        if original.reverses_id:
            invalid("A reversal cannot itself be reversed")
        reversal = aliased(m.InventoryTransaction)
        returned = self.db.scalar(
            select(m.InventoryTransaction.id).join(
                m.InventoryMovement, m.InventoryTransaction.original_movement_id == m.InventoryMovement.id,
            ).where(m.InventoryMovement.transaction_id == original.id,
                    ~select(reversal.id).where(reversal.reverses_id == m.InventoryTransaction.id)
                    .correlate(m.InventoryTransaction).exists()).limit(1)
        )
        if returned:
            invalid("Reverse related returns before reversing the original")
        event = self.start("reversal", payload, reverses_id=original.id)
        lines = []
        for line in self.db.scalars(select(m.InventoryMovement).filter_by(
            business_id=self.business_id, transaction_id=record_id,
        ).order_by(m.InventoryMovement.created_at, m.InventoryMovement.id)):
            row = self.balance(line.product_id, line.warehouse_id, line.batch_id)
            lines.append(self.movement(event, row, line.unit_id, -line.original_quantity, -line.quantity, -line.value))
        return self.finish(event, lines)

    def available(self, product_id, warehouse_id):
        rows = self.db.execute(select(m.StockBalance, m.Batch)
                               .outerjoin(m.Batch, m.StockBalance.batch_id == m.Batch.id)
                               .where(m.StockBalance.business_id == self.business_id,
                                      m.StockBalance.product_id == product_id,
                                      m.StockBalance.warehouse_id == warehouse_id))
        today = self.today
        return sum((row.on_hand - row.reserved for row, batch in rows if eligible(batch, today)), ZERO)

    def refresh_alert(self, product_id, warehouse_id):
        product = self.record(master.Product, product_id)
        rule = self.db.scalar(select(m.AlertRule).filter_by(
            business_id=self.business_id, product_id=product_id, warehouse_id=warehouse_id,
        ))
        threshold = rule.threshold if rule else product.minimum_stock
        available = self.available(product_id, warehouse_id)
        current = self.db.scalar(select(m.AlertEvent).filter_by(
            business_id=self.business_id, product_id=product_id, warehouse_id=warehouse_id, active=True,
        ))
        warehouse = self.record(master.Warehouse, warehouse_id)
        low = product.active and warehouse.active and threshold > 0 and available <= threshold
        if low and current is None:
            self.db.add(m.AlertEvent(
                business_id=self.business_id, product_id=product_id, warehouse_id=warehouse_id,
                available=available, threshold=threshold, active=True,
            ))
        elif current is not None and not low:
            current.active = False
        self.db.flush()

    def configure(self, payload):
        lock_business(self.db, self.business_id)
        from app.modules.accounting.service import control_accounts

        policy = self.policy
        # Preserve optional category mappings for older clients that omit the new fields.
        values = payload.model_dump(exclude_unset=True)
        if policy:
            values = {**{key: getattr(policy, key) for key in payload.__class__.model_fields}, **values}
        updated = payload.__class__.model_validate(values)
        assets = inventory_assets(updated)
        offsets = {updated.opening_account_id, updated.adjustment_account_id}
        accounts = {key: self.record(Account, key) for key in assets | offsets}
        if (not all(account.active for account in accounts.values())
                or any(accounts[key].kind != "asset" or accounts[key].liquid_kind for key in assets) or assets & offsets):
            invalid("Use active noncash inventory asset accounts and distinct active offsets")
        prior_assets = inventory_assets(policy) if policy else set()
        if (assets - prior_assets) & control_accounts(self):
            invalid("An operational control account is already in use")
        if policy is None:
            policy = m.InventoryPolicy(business_id=self.business_id, **updated.model_dump())
            self.db.add(policy)
        else:
            if policy.asset_account_id != updated.asset_account_id and self.db.scalar(
                select(m.InventoryTransaction.id).filter_by(business_id=self.business_id).limit(1)
            ):
                invalid("The inventory asset account cannot change after the first stock event")
            for kind in ASSET_FIELDS:
                if inventory_asset(policy, kind) == inventory_asset(updated, kind):
                    continue
                activity = self.db.scalar(select(m.InventoryMovement.id).join(
                    master.Product, master.Product.id == m.InventoryMovement.product_id,
                ).where(m.InventoryMovement.business_id == self.business_id, master.Product.kind == kind).limit(1))
                if activity:
                    invalid("Configure category stock accounts before posting stock movements in that category")
            for key, value in updated.model_dump().items():
                setattr(policy, key, value)
        self.audit("configure", self.business_id)
        return policy
