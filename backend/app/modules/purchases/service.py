from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.db.model_registry import Account
from app.modules.accounting.posting import post_event
from app.modules.accounting.schemas import PostingEvent, PostingLine
from app.modules.audit_logs.service import audit
from app.modules.inventory.schemas import Document, Item
from app.modules.inventory.service import InventoryService, invalid, money, rounded
from app.modules.master_data.models import SupplierProfile
from app.modules.purchases import models as m


class PurchaseService:
    def __init__(self, inventory: InventoryService):
        self.inventory = inventory
        self.db = inventory.db
        self.business_id = inventory.business_id

    def supplier(self, supplier_id):
        row = self.db.get(SupplierProfile, (self.business_id, supplier_id))
        if not row or row.archived or not row.active:
            invalid("Choose an active supplier")
        return row

    def policy(self):
        row = self.db.get(m.PurchasePolicy, self.business_id)
        if row is None:
            invalid("Configure the purchase clearing and payable accounts before posting")
        return row

    def configure(self, payload):
        ids = {payload.clearing_account_id, payload.payable_account_id}
        valid = self.db.scalars(select(Account.id).where(
            Account.business_id == self.business_id, Account.id.in_(ids),
            Account.kind == "liability", Account.active,
        )).all()
        if len(valid) != 2:
            invalid("Choose two distinct, active liability accounts")
        row = self.db.get(m.PurchasePolicy, self.business_id)
        if row is None:
            row = m.PurchasePolicy(business_id=self.business_id)
            self.db.add(row)
        row.clearing_account_id = payload.clearing_account_id
        row.payable_account_id = payload.payable_account_id
        audit(self.db, self.business_id, self.inventory.actor_id, "purchases.policy.update",
              self.business_id, self.inventory.request_id)
        return row

    def save_order(self, payload, order=None):
        self.supplier(payload.supplier_id)
        self.inventory.warehouse(payload.warehouse_id)
        if order is None:
            order = m.PurchaseOrder(business_id=self.business_id)
            self.db.add(order)
        else:
            if order.status != "draft":
                invalid("Only draft orders can be edited")
            order.lines.clear()
            self.db.flush()
        order.reference = payload.reference
        order.supplier_id = payload.supplier_id
        order.warehouse_id = payload.warehouse_id
        for position, line in enumerate(payload.lines):
            base = self.inventory.quantity(Item(
                product_id=line.product_id, unit_id=line.unit_id, quantity=line.quantity,
            ))
            order.lines.append(m.PurchaseOrderLine(
                business_id=self.business_id, position=position, base_quantity=base, **line.model_dump(),
            ))
        return order

    def approve(self, order):
        self.supplier(order.supplier_id)
        self.inventory.warehouse(order.warehouse_id)
        order.status = "approved"
        return order

    def received(self, order):
        return dict(self.db.execute(select(
            m.GoodsReceiptLine.order_line_id, func.sum(m.GoodsReceiptLine.base_quantity),
        ).join(m.PurchaseOrderLine, m.GoodsReceiptLine.order_line_id == m.PurchaseOrderLine.id).where(
            m.GoodsReceiptLine.business_id == self.business_id, m.PurchaseOrderLine.order_id == order.id,
        ).group_by(m.GoodsReceiptLine.order_line_id)).all())

    def receive(self, payload):
        inv = self.inventory
        order = inv.record(m.PurchaseOrder, payload.order_id)
        if order.status != "approved":
            invalid("Approve the purchase order before receiving")
        self.supplier(order.supplier_id)
        inv.warehouse(order.warehouse_id)
        clearing = self.policy().clearing_account_id
        event = inv.start("purchase_receipt", Document(
            reference=payload.reference, reason=f"Receipt against {order.reference}",
            accounting_date=payload.accounting_date,
        ))
        receipt = m.GoodsReceipt(
            business_id=self.business_id, order_id=order.id, reference=payload.reference,
            accounting_date=payload.accounting_date, clearing_account_id=clearing, transaction_id=event.id,
        )
        ordered = {line.id: line for line in order.lines}
        received = self.received(order)
        movements = []
        for position, incoming in enumerate(payload.lines):
            line = ordered.get(incoming.order_line_id)
            if line is None:
                invalid("Receipt line does not belong to this purchase order")
            quantity = inv.quantity(Item(
                product_id=line.product_id, unit_id=line.unit_id, quantity=incoming.quantity,
                batch_id=incoming.batch_id,
            ))
            cumulative = received.get(line.id, Decimal(0)) + quantity
            if cumulative > line.base_quantity:
                invalid("Receipt exceeds the outstanding ordered quantity")
            batch = inv.batch(incoming.batch_id, line.product_id)
            if batch and batch.received_date > payload.accounting_date:
                invalid("Stock receipt cannot precede the batch receipt date")
            received[line.id] = cumulative
            balance = inv.balance(line.product_id, order.warehouse_id, incoming.batch_id, create=True)
            value = money(quantity * line.unit_cost)
            movement = inv.movement(event, balance, line.unit_id, incoming.quantity, quantity, value)
            movements.append(movement)
            # Movement UUIDs are assigned by flush in InventoryService.finish.
            receipt.lines.append(m.GoodsReceiptLine(
                business_id=self.business_id, position=position, order_line_id=line.id,
                product_id=line.product_id, batch_id=incoming.batch_id, base_quantity=rounded(quantity, 6), value=value,
            ))
        inv.finish(event, movements, offset_account_id=clearing)
        for line, movement in zip(receipt.lines, movements, strict=True):
            line.movement_id = movement.id
        self.db.add(receipt)
        return receipt

    def receipt_line(self, line_id, supplier_id, accounting_date):
        line = self.inventory.record(m.GoodsReceiptLine, line_id)
        receipt = self.inventory.record(m.GoodsReceipt, line.receipt_id)
        order = self.inventory.record(m.PurchaseOrder, receipt.order_id)
        if order.supplier_id != supplier_id or receipt.accounting_date > accounting_date:
            invalid("Match a receipt for this supplier dated on or before the invoice")
        return line, receipt

    def create_invoice(self, payload):
        supplier = self.supplier(payload.supplier_id)
        if payload.accounting_date > self.inventory.today:
            invalid("Invoice date cannot be in the future")
        row = m.SupplierInvoice(
            business_id=self.business_id, supplier_id=payload.supplier_id,
            reference=payload.reference, accounting_date=payload.accounting_date,
            due_date=payload.accounting_date + timedelta(days=supplier.payment_terms_days),
        )
        seen = set()
        for position, line in enumerate(payload.lines):
            if line.receipt_line_id in seen:
                invalid("Match each receipt line only once per invoice")
            seen.add(line.receipt_line_id)
            self.receipt_line(line.receipt_line_id, row.supplier_id, row.accounting_date)
            row.lines.append(m.SupplierInvoiceLine(
                business_id=self.business_id, position=position, **line.model_dump(),
            ))
        self.db.add(row)
        return row

    def post_invoice(self, invoice):
        if invoice.posted:
            return invoice
        self.supplier(invoice.supplier_id)
        payable = self.policy().payable_account_id
        clearing_values = {}
        total = Decimal(0)
        for line in invoice.lines:
            received, receipt = self.receipt_line(line.receipt_line_id, invoice.supplier_id, invoice.accounting_date)
            matched_quantity, matched_value = self.db.execute(select(
                func.coalesce(func.sum(m.ReceiptInvoiceMatch.base_quantity), 0),
                func.coalesce(func.sum(m.ReceiptInvoiceMatch.value), 0),
            ).where(
                m.ReceiptInvoiceMatch.business_id == self.business_id,
                m.ReceiptInvoiceMatch.receipt_line_id == received.id,
            )).one()
            remaining = received.base_quantity - matched_quantity
            if line.base_quantity > remaining:
                invalid("Invoice exceeds the unmatched receipt quantity")
            remaining_value = received.value - matched_value
            value = remaining_value if line.base_quantity == remaining else min(
                remaining_value, money(received.value * line.base_quantity / received.base_quantity),
            )
            line.value = value
            self.db.add(m.ReceiptInvoiceMatch(
                business_id=self.business_id, invoice_line_id=line.id, receipt_line_id=received.id,
                base_quantity=line.base_quantity, value=value,
            ))
            account = receipt.clearing_account_id
            clearing_values[account] = clearing_values.get(account, Decimal(0)) + value
            total += value
        if total:
            if payable in clearing_values:
                invalid("Payables must use a different account from receipt clearing")
            mappings = {str(account): account for account, value in clearing_values.items() if value}
            mappings["payable"] = payable
            lines = tuple(PostingLine(mapping=str(account), debit=value)
                          for account, value in clearing_values.items() if value)
            inv = self.inventory
            invoice.journal_id = post_event(self.db, PostingEvent(
                business_id=self.business_id, actor_id=inv.actor_id, source_type="supplier_invoice",
                source_id=str(invoice.id), event="post", accounting_date=invoice.accounting_date,
                currency=inv.settings.currency, lines=(*lines, PostingLine(mapping="payable", credit=total)),
            ), mappings, f"supplier_invoice:{invoice.id}", request_id=inv.request_id)
        invoice.total = money(total)
        invoice.posted = True
        return invoice
