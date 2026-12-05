from datetime import timedelta
from uuid import uuid4
from decimal import Decimal

from sqlalchemy import func, select

from app.db.model_registry import Account, JournalEntryLine
from app.modules.audit_logs.service import audit
from app.modules.inventory.models import InventoryMovement
from app.modules.inventory.schemas import Document, Item
from app.modules.inventory.service import InventoryService, invalid, money, rounded
from app.modules.master_data.models import Product, SupplierProfile, Unit
from app.modules.sales.models import Payment, PaymentAllocation
from app.modules.sales.service import SalesService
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
        assert_account = SalesService(self.inventory).validate_account
        if payload.tax_account_id:
            assert_account(payload.tax_account_id, "asset")
        elif payload.tax_rate:
            invalid("Choose a recoverable tax account for the purchase tax rate")
        if payload.variance_account_id:
            assert_account(payload.variance_account_id, "expense")
        for field, value in payload.model_dump().items():
            setattr(row, field, value)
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

    def receive(self, payload, *, approve_extras=False):
        inv = self.inventory
        order = inv.record(m.PurchaseOrder, payload.order_id)
        if order.status != "approved":
            invalid("Approve the purchase order before receiving")
        self.supplier(order.supplier_id)
        inv.warehouse(order.warehouse_id)
        policy = self.policy()
        clearing = policy.clearing_account_id
        if (payload.landed_charge or payload.external_freight) and not approve_extras:
            invalid("Purchase approval permission is required for landed charges")
        freight = payload.external_freight
        freight_bill = None
        if freight:
            carrier = self.supplier(freight.supplier_id)
            if freight.supplier_id == order.supplier_id:
                invalid("Use the same-supplier landed charge for the goods supplier")
            if not policy.variance_account_id:
                invalid("Configure a purchase variance expense account before capitalizing external freight")
            due = freight.due_date or payload.accounting_date + timedelta(days=carrier.payment_terms_days)
            if due < payload.accounting_date:
                invalid("Freight due date cannot precede the receipt")
            if self.db.scalar(select(m.SupplierInvoice.id).filter_by(
                business_id=self.business_id, supplier_id=freight.supplier_id, reference=freight.reference,
            )):
                invalid("This supplier invoice reference is already in use")
            freight_bill = m.SupplierInvoice(
                id=uuid4(), business_id=self.business_id, supplier_id=freight.supplier_id, reference=freight.reference,
                source_kind="freight", accounting_date=payload.accounting_date, due_date=due, posted=True,
                total=money(freight.amount), payable_account_id=policy.payable_account_id,
            )
        event = inv.start("purchase_receipt", Document(
            reference=payload.reference, reason=f"Receipt against {order.reference}",
            accounting_date=payload.accounting_date,
        ))
        receipt = m.GoodsReceipt(
            business_id=self.business_id, order_id=order.id, reference=payload.reference,
            accounting_date=payload.accounting_date, clearing_account_id=clearing, transaction_id=event.id,
            landed_charge=money(payload.landed_charge), freight_amount=money(Decimal(0)),
        )
        ordered = {line.id: line for line in order.lines}
        received = self.received(order)
        movements = []
        prepared = []
        for incoming in payload.lines:
            line = ordered.get(incoming.order_line_id)
            if line is None:
                invalid("Receipt line does not belong to this purchase order")
            quantity = inv.quantity(Item(
                product_id=line.product_id, unit_id=line.unit_id, quantity=incoming.quantity,
                batch_id=incoming.batch_id,
            ))
            cumulative = received.get(line.id, Decimal(0)) + quantity
            tolerance = policy.over_receipt_percent if approve_extras else Decimal(0)
            if cumulative > line.base_quantity * (1 + tolerance / 100):
                invalid("Receipt exceeds the authorized outstanding ordered quantity")
            batch = inv.batch(incoming.batch_id, line.product_id)
            if batch and batch.received_date > payload.accounting_date:
                invalid("Stock receipt cannot precede the batch receipt date")
            received[line.id] = cumulative
            prepared.append((incoming, line, quantity, money(quantity * line.unit_cost)))
        # Allocate the charge by goods value, or by base units for a zero-value receipt.
        goods = sum(amount for _, _, _, amount in prepared)
        weight = goods or sum(quantity for _, _, quantity, _ in prepared)
        cumulative_weight = allocated = freight_allocated = Decimal(0)
        for position, (incoming, line, quantity, amount) in enumerate(prepared):
            cumulative_weight += amount if goods else quantity
            target = money(receipt.landed_charge * cumulative_weight / weight)
            value = money(amount + target - allocated)
            allocated = target
            freight_target = money(freight_bill.total * cumulative_weight / weight) if freight_bill else money(Decimal(0))
            external = money(freight_target - freight_allocated)
            freight_allocated = freight_target
            balance = inv.balance(line.product_id, order.warehouse_id, incoming.batch_id, create=True)
            movement = inv.movement(event, balance, line.unit_id, incoming.quantity, quantity, money(value + external))
            movements.append(movement)
            # Movement UUIDs are assigned by flush in InventoryService.finish.
            receipt.lines.append(m.GoodsReceiptLine(
                business_id=self.business_id, position=position, order_line_id=line.id,
                product_id=line.product_id, batch_id=incoming.batch_id, base_quantity=rounded(quantity, 6), value=value, external_freight=external,
            ))
        extras = [(freight_bill.payable_account_id, -freight_bill.total)] if freight_bill else []
        inv.finish(event, movements, offset_account_id=clearing, extra_offsets=extras)
        if freight_bill:
            freight_bill.journal_id = event.journal_id
            self.db.add(freight_bill)
            self.db.flush()
            receipt.freight_invoice_id = freight_bill.id
            receipt.freight_amount = freight_bill.total
            receipt.freight_return_account_id = policy.variance_account_id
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

    def create_invoice(self, payload, *, allow_discount=False):
        supplier = self.supplier(payload.supplier_id)
        if payload.accounting_date > self.inventory.today:
            invalid("Invoice date cannot be in the future")
        policy = self.policy()
        if payload.discount and (not allow_discount or not policy.variance_account_id):
            invalid("Invoice discounts require purchase approval and a purchase variance account")
        row = m.SupplierInvoice(
            business_id=self.business_id, supplier_id=payload.supplier_id,
            reference=payload.reference, accounting_date=payload.accounting_date,
            due_date=payload.accounting_date + timedelta(days=supplier.payment_terms_days),
            discount=money(payload.discount), tax_rate=policy.tax_rate,
            tax_account_id=policy.tax_account_id, variance_account_id=policy.variance_account_id,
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
            returned_quantity, returned_value = self.unbilled_return_totals(received.id)
            remaining = received.base_quantity - matched_quantity - returned_quantity
            if line.base_quantity > remaining:
                invalid("Invoice exceeds the unmatched receipt quantity")
            remaining_value = received.value - matched_value - returned_value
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
        if invoice.discount > total:
            invalid("Invoice discount exceeds the matched receipt value")
        invoice.tax = money((total - invoice.discount) * invoice.tax_rate / 100)
        invoice.total = money(total - invoice.discount + invoice.tax)
        if total:
            if payable in clearing_values:
                invalid("Payables must use a different account from receipt clearing")
            invoice.journal_id = SalesService(self.inventory).journal(
                "supplier_invoice", invoice.id, invoice.accounting_date,
                [*clearing_values.items(), (invoice.tax_account_id, invoice.tax),
                 (invoice.variance_account_id, -invoice.discount), (payable, -invoice.total)],
                "accounting:post",
            )
        invoice.payable_account_id = payable
        invoice.posted = True
        return invoice

    def return_invoice(self, invoice, payload):
        if invoice.source_kind != "purchase":
            invalid("This payable has no goods receipt to return")
        inv = self.inventory
        settlement = SalesService(inv)
        if not invoice.posted or not invoice.accounting_date <= payload.accounting_date <= inv.today:
            invalid("Return requires a posted supplier invoice and a valid accounting date")
        if self.db.scalar(select(m.PurchaseReturn.id).filter_by(
            business_id=self.business_id, reference=payload.reference,
        )):
            invalid("Return reference is already in use")
        if len({line.invoice_line_id for line in payload.lines}) != len(payload.lines):
            invalid("Return each invoice line at most once per document")
        from app.modules.credit_debit.service import remaining_creditable_amount
        capacity, tax_capacity = remaining_creditable_amount(inv, invoice, False)
        remaining = min(settlement.outstanding(invoice), settlement.outstanding_as_of(invoice, payload.accounting_date))
        payable = invoice.payable_account_id
        lines = {line.id: line for line in invoice.lines}
        returned = m.PurchaseReturn(
            id=uuid4(), business_id=self.business_id, invoice_id=invoice.id, reference=payload.reference,
            accounting_date=payload.accounting_date, reason=payload.reason, total=Decimal(0),
        )
        self.db.add(returned)
        discount_total = tax_total = Decimal(0)
        gross = sum(line.value for line in invoice.lines)
        matched_weight = prior_discount = prior_tax = Decimal(0)
        for line in invoice.lines:
            stock_value, discount, tax = self.db.execute(select(
                func.coalesce(func.sum(m.PurchaseReturnLine.stock_value), 0),
                func.coalesce(func.sum(m.PurchaseReturnLine.discount), 0),
                func.coalesce(func.sum(m.PurchaseReturnLine.tax), 0),
            ).where(m.PurchaseReturnLine.business_id == self.business_id, m.PurchaseReturnLine.invoice_line_id == line.id)).one()
            matched_weight += stock_value
            prior_discount += discount
            prior_tax += tax

        for item in payload.lines:
            source = lines.get(item.invoice_line_id)
            if source is None:
                invalid("Return line must belong to the original supplier invoice")
            receipt_line = inv.record(m.GoodsReceiptLine, source.receipt_line_id)
            original = inv.record(InventoryMovement, receipt_line.movement_id)
            product = inv.record(Product, original.product_id)
            unit = inv.record(Unit, product.base_unit_id)
            if item.quantity != rounded(item.quantity, unit.precision):
                invalid("Return quantity exceeds the base unit precision")
            prior_quantity, prior_value = self.db.execute(select(
                func.coalesce(func.sum(m.PurchaseReturnLine.quantity), 0),
                func.coalesce(func.sum(m.PurchaseReturnLine.stock_value), 0),
            ).where(m.PurchaseReturnLine.business_id == self.business_id, m.PurchaseReturnLine.invoice_line_id == source.id)).one()
            if prior_quantity + item.quantity > source.base_quantity:
                invalid("Return exceeds the unreturned invoice quantity")
            value = money(source.value * (prior_quantity + item.quantity) / source.base_quantity) - prior_value
            matched_weight += value
            ratio = min(Decimal(1), matched_weight / gross) if gross else Decimal(0)
            discount = money(invoice.discount * ratio) - prior_discount - discount_total
            tax = money(invoice.tax * ratio) - prior_tax - tax_total
            discount_total += discount
            tax_total += tax
            returned.total += value - discount + tax
            freight = self.return_freight(receipt_line, item.quantity)
            receipt = inv.record(m.GoodsReceipt, receipt_line.receipt_id)
            event = self.remove_returned_stock(payload, original, unit.id, item.quantity, value, payable,
                                               freight, receipt.freight_return_account_id)
            returned.lines.append(m.PurchaseReturnLine(
                business_id=self.business_id, invoice_line_id=source.id, receipt_line_id=receipt_line.id,
                transaction_id=event.id, quantity=item.quantity, stock_value=value, discount=discount, tax=tax, freight_expensed=freight,
            ))
        if returned.total > capacity or tax_total > tax_capacity:
            invalid("The return exceeds remaining invoice value or tax after posted notes")
        reimbursement = max(Decimal(0), returned.total - remaining)
        if reimbursement and not payload.reimbursement_payment_id:
            invalid("Select the original payment if the supplier has reimbursed the amount above the unpaid balance")
        if payload.reimbursement_payment_id:
            if not reimbursement:
                invalid("The unpaid supplier balance fully covers this return")
            self.record_reimbursement(invoice, returned, payload.reimbursement_payment_id, reimbursement)
        returned.journal_id = settlement.journal(
            "purchase_return", returned.id, payload.accounting_date,
            [(payable, tax_total - discount_total), (invoice.tax_account_id, -tax_total),
             (invoice.variance_account_id, discount_total)], "returns_adjustments:post",
        )
        return returned


    def record_reimbursement(self, invoice, returned, payment_id, amount):
        payment = self.inventory.record(Payment, payment_id)
        allocation = self.db.scalar(select(PaymentAllocation).filter_by(
            business_id=self.business_id, payment_id=payment.id, supplier_invoice_id=invoice.id,
        ))
        if allocation is None or payment.accounting_date > returned.accounting_date:
            invalid("Reimbursement must reference a payment allocated to this invoice on or before the return")
        reimbursed = self.db.scalar(select(func.coalesce(func.sum(m.PurchaseReturn.reimbursed), 0)).where(
            m.PurchaseReturn.business_id == self.business_id, m.PurchaseReturn.reimbursement_payment_id == payment.id,
        ))
        if amount > allocation.amount - reimbursed:
            invalid("Reimbursement exceeds the remaining original payment amount")
        cash_account = self.db.scalar(select(JournalEntryLine.account_id).where(
            JournalEntryLine.business_id == self.business_id, JournalEntryLine.entry_id == payment.journal_id,
            JournalEntryLine.credit > 0,
        ))
        if not cash_account:
            invalid("Original supplier payment account is unavailable")
        returned.reimbursement_journal_id = SalesService(self.inventory).journal(
            "supplier_reimbursement", returned.id, returned.accounting_date,
            [(cash_account, amount), (invoice.payable_account_id, -amount)], "returns_adjustments:reverse",
        )
        returned.reimbursement_payment_id = payment.id
        returned.reimbursed = amount

    def unbilled_return_totals(self, receipt_line_id):
        return self.db.execute(select(
            func.coalesce(func.sum(m.PurchaseReturnLine.quantity), 0),
            func.coalesce(func.sum(m.PurchaseReturnLine.stock_value), 0),
        ).where(
            m.PurchaseReturnLine.business_id == self.business_id,
            m.PurchaseReturnLine.receipt_line_id == receipt_line_id,
            m.PurchaseReturnLine.invoice_line_id.is_(None),
        )).one()

    def return_receipt(self, payload):
        inv = self.inventory
        receipt = inv.record(m.GoodsReceipt, payload.receipt_id)
        if not receipt.accounting_date <= payload.accounting_date <= inv.today:
            invalid("Return requires a valid accounting date on or after the receipt")
        if self.db.scalar(select(m.PurchaseReturn.id).filter_by(
            business_id=self.business_id, reference=payload.reference,
        )):
            invalid("Return reference is already in use")
        if len({item.receipt_line_id for item in payload.lines}) != len(payload.lines):
            invalid("Return each receipt line at most once per document")
        lines = {line.id: line for line in receipt.lines}
        returned = m.PurchaseReturn(
            id=uuid4(), business_id=self.business_id, receipt_id=receipt.id, reference=payload.reference,
            accounting_date=payload.accounting_date, reason=payload.reason, total=Decimal(0),
        )
        self.db.add(returned)
        for item in payload.lines:
            line = lines.get(item.receipt_line_id)
            if line is None:
                invalid("Return line must belong to the receipt")
            matched_quantity, matched_value = self.db.execute(select(
                func.coalesce(func.sum(m.ReceiptInvoiceMatch.base_quantity), 0),
                func.coalesce(func.sum(m.ReceiptInvoiceMatch.value), 0),
            ).where(
                m.ReceiptInvoiceMatch.business_id == self.business_id,
                m.ReceiptInvoiceMatch.receipt_line_id == line.id,
            )).one()
            returned_quantity, returned_value = self.unbilled_return_totals(line.id)
            available = line.base_quantity - matched_quantity - returned_quantity
            if item.quantity > available:
                invalid("Receipt return exceeds unmatched quantity. Return invoiced goods through the supplier invoice.")
            original = inv.record(InventoryMovement, line.movement_id)
            product = inv.record(Product, line.product_id)
            unit = inv.record(Unit, product.base_unit_id)
            if item.quantity != rounded(item.quantity, unit.precision):
                invalid("Return quantity exceeds the base unit precision")
            residual = line.value - matched_value - returned_value
            value = residual if item.quantity == available else min(
                residual, money(line.value * (returned_quantity + item.quantity) / line.base_quantity) - returned_value,
            )
            freight = self.return_freight(line, item.quantity)
            event = self.remove_returned_stock(payload, original, unit.id, item.quantity, value, receipt.clearing_account_id,
                                               freight, receipt.freight_return_account_id)
            returned.total += value
            returned.lines.append(m.PurchaseReturnLine(
                business_id=self.business_id, receipt_line_id=line.id, transaction_id=event.id,
                quantity=item.quantity, stock_value=value, discount=Decimal(0), tax=Decimal(0), freight_expensed=freight,
            ))
        returned.total = money(returned.total)
        return returned

    def return_freight(self, receipt_line, quantity):
        if not receipt_line.external_freight:
            return money(Decimal(0))
        prior_quantity, prior_freight = self.db.execute(select(
            func.coalesce(func.sum(m.PurchaseReturnLine.quantity), 0),
            func.coalesce(func.sum(m.PurchaseReturnLine.freight_expensed), 0),
        ).where(m.PurchaseReturnLine.business_id == self.business_id,
                m.PurchaseReturnLine.receipt_line_id == receipt_line.id)).one()
        return money(receipt_line.external_freight * (prior_quantity + quantity) / receipt_line.base_quantity) - prior_freight

    def remove_returned_stock(self, document, original, unit_id, quantity, value, offset, freight, freight_account):
        inv = self.inventory
        balance = inv.balance(original.product_id, original.warehouse_id, original.batch_id)
        if balance is None:
            invalid("The original stock bucket is unavailable")
        event = inv.start("purchase_return", Document(
            reference=f"PURCHASE-RETURN-{uuid4()}", reason=document.reason,
            accounting_date=document.accounting_date,
        ))
        event.original_movement_id = original.id
        movement = inv.movement(event, balance, unit_id, -quantity, -quantity, -money(value + freight))
        extras = [(freight_account, freight)] if freight else []
        return inv.finish(event, [movement], offset_account_id=offset, extra_offsets=extras, permission="returns_adjustments:post")
