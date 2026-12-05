"""Sales and settlements share the inventory business lock and request transaction."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select

from app.db.model_registry import Account, JournalEntryLine
from app.modules.accounting.models import AdvanceAllocation
from app.modules.accounting.posting import post_event
from app.modules.accounting.schemas import PostingEvent, PostingLine
from app.modules.inventory import models as stock
from app.modules.inventory.schemas import Document, Item
from app.modules.inventory.service import eligible, rounded
from app.modules.inventory.service import ZERO, money
from app.modules.master_data.models import CustomerProfile, Party, Product, Unit
from app.modules.master_data.service import active_ref
from app.modules.purchases.models import PurchaseReturn
from app.modules.sales import models as m
from app.shared.errors import BusinessError


def invalid(message):
    raise BusinessError("invalid_transaction", message, 422)


class SalesService:
    def __init__(self, inventory):
        self.inv = inventory
        self.db = inventory.db
        self.business_id = inventory.business_id

    def validate_account(self, account_id, kind):
        account = self.inv.record(Account, account_id)
        if not account.active or account.kind != kind:
            invalid(f"Select an active {kind} account")
        return account

    def configure(self, payload):
        values = payload.model_dump()
        self.validate_account(payload.receivable_account_id, "asset")
        self.validate_account(payload.revenue_account_id, "income")
        self.validate_account(payload.cost_account_id, "expense")
        if payload.tax_account_id:
            self.validate_account(payload.tax_account_id, "liability")
        elif payload.tax_rate:
            invalid("A tax liability account is required for a positive tax rate")
        policy = self.db.get(m.SalesPolicy, self.business_id)
        if policy is None:
            policy = m.SalesPolicy(business_id=self.business_id)
            self.db.add(policy)
        for field, value in values.items():
            setattr(policy, field, value)
        return policy

    def customer(self, customer_id):
        party = active_ref(self.db, Party, self.business_id, customer_id)
        profile = self.db.get(CustomerProfile, (self.business_id, customer_id))
        if profile is None or not profile.active or profile.archived:
            invalid("Select an active customer")
        return party, profile

    def draft(self, payload, *, allow_discount):
        policy = self.db.get(m.SalesPolicy, self.business_id)
        if policy is None:
            invalid("Configure sales account mappings before creating an invoice")
        if payload.accounting_date > self.inv.today:
            invalid("Accounting date cannot be in the future")
        self.inv.warehouse(payload.warehouse_id)
        party, profile = self.customer(payload.customer_id) if payload.customer_id else (None, None)
        if self.db.scalar(select(m.SalesInvoice.id).filter_by(
            business_id=self.business_id, reference=payload.reference,
        )):
            raise BusinessError("duplicate_invoice", "Invoice reference is already in use")
        invoice = m.SalesInvoice(
            business_id=self.business_id, reference=payload.reference, customer_id=payload.customer_id,
            warehouse_id=payload.warehouse_id, accounting_date=payload.accounting_date,
            due_date=payload.accounting_date + timedelta(days=profile.payment_terms_days if profile else 0),
            price_type=payload.price_type, currency=self.inv.settings.currency,
            customer_name=party.name if party else None,
        )
        for position, item in enumerate(payload.lines):
            product = self.inv.product(item.product_id)
            quantity = self.inv.quantity(item)
            price = product.wholesale_price if payload.price_type == "wholesale" else product.retail_price
            if item.discount and not allow_discount:
                raise BusinessError("discount_forbidden", "Discount approval permission is required", 403)
            subtotal = money(money(price * quantity) - item.discount)
            if subtotal < money(product.minimum_selling_price * quantity) or subtotal < ZERO:
                invalid(f"{product.name} is below the minimum selling price")
            invoice.lines.append(m.SalesInvoiceLine(
                business_id=self.business_id, position=position, product_id=product.id, product_name=product.name,
                unit_id=item.unit_id, batch_id=item.batch_id, quantity=item.quantity, base_quantity=quantity,
                unit_price=price, discount=item.discount, subtotal=subtotal, tax_rate=policy.tax_rate,
                tax=money(subtotal * policy.tax_rate / 100),
            ))
        invoice.subtotal = money(sum((line.subtotal for line in invoice.lines), ZERO))
        invoice.tax = money(sum((line.tax for line in invoice.lines), ZERO))
        invoice.total = money(invoice.subtotal + invoice.tax)
        self.db.add(invoice)
        self.db.flush()
        return invoice

    def journal(self, source_type, source_id, day, entries, permission):
        entries = [(account, amount) for account, amount in entries if amount]
        if not entries:
            return None
        mappings = {str(index): account for index, (account, _) in enumerate(entries)}
        lines = tuple(
            PostingLine(mapping=str(index), debit=max(amount, ZERO), credit=max(-amount, ZERO))
            for index, (_, amount) in enumerate(entries)
        )
        return post_event(self.db, PostingEvent(
            business_id=self.business_id, actor_id=self.inv.actor_id, source_type=source_type,
            source_id=str(source_id), event="post", accounting_date=day,
            currency=self.inv.settings.currency, lines=lines,
        ), mappings, f"{source_type}:{source_id}", request_id=self.inv.request_id, permission=permission)

    def cash_paid(self, invoice):
        column = m.PaymentAllocation.sale_id if isinstance(invoice, m.SalesInvoice) else m.PaymentAllocation.supplier_invoice_id
        return self.db.scalar(select(func.coalesce(func.sum(m.PaymentAllocation.amount), ZERO)).where(
            m.PaymentAllocation.business_id == self.business_id, column == invoice.id,
        ))

    def advance_applied(self, invoice):
        column = AdvanceAllocation.sale_id if isinstance(invoice, m.SalesInvoice) else AdvanceAllocation.supplier_invoice_id
        return self.db.scalar(select(func.coalesce(func.sum(AdvanceAllocation.amount), ZERO)).where(
            AdvanceAllocation.business_id == self.business_id, column == invoice.id, AdvanceAllocation.reversed_on.is_(None),
        ))

    def paid(self, invoice):
        return self.cash_paid(invoice) + self.advance_applied(invoice)

    def return_totals(self, invoice):
        if isinstance(invoice, m.SalesInvoice):
            model = m.SalesReturn
            credited, refunded = model.subtotal + model.tax, model.refunded
        else:
            model = PurchaseReturn
            credited, refunded = model.total, model.reimbursed
        return self.db.execute(select(
            func.coalesce(func.sum(credited), ZERO), func.coalesce(func.sum(refunded), ZERO),
        ).where(model.business_id == self.business_id, model.invoice_id == invoice.id)).one()

    def note_adjustment(self, invoice):
        from app.modules.credit_debit.models import CommercialNote

        column = CommercialNote.sale_id if isinstance(invoice, m.SalesInvoice) else CommercialNote.supplier_invoice_id
        return self.db.scalar(select(func.coalesce(func.sum(CommercialNote.balance_change), ZERO)).where(
            CommercialNote.business_id == self.business_id, column == invoice.id,
        ))

    def outstanding(self, invoice):
        credited, refunded = self.return_totals(invoice)
        return money(invoice.total - self.paid(invoice) - credited + refunded + self.note_adjustment(invoice))

    def outstanding_as_of(self, invoice, day):
        from app.modules.accounting.ledger import open_items

        return open_items(self.inv, day, sales=isinstance(invoice, m.SalesInvoice),
                          invoice_id=invoice.id)["outstanding"]

    def credit_available(self, customer_id):
        from app.modules.accounting.ledger import note_balance

        _, profile = self.customer(customer_id)
        paid = select(func.coalesce(func.sum(m.PaymentAllocation.amount), ZERO)).where(
            m.PaymentAllocation.business_id == self.business_id,
            m.PaymentAllocation.sale_id == m.SalesInvoice.id,
        ).correlate(m.SalesInvoice).scalar_subquery()
        allocated = select(func.coalesce(func.sum(AdvanceAllocation.amount), ZERO)).where(
            AdvanceAllocation.business_id == self.business_id, AdvanceAllocation.sale_id == m.SalesInvoice.id,
            AdvanceAllocation.reversed_on.is_(None),
        ).correlate(m.SalesInvoice).scalar_subquery()
        credited = select(func.coalesce(func.sum(m.SalesReturn.subtotal + m.SalesReturn.tax - m.SalesReturn.refunded), ZERO)).where(
            m.SalesReturn.business_id == self.business_id, m.SalesReturn.invoice_id == m.SalesInvoice.id,
        ).correlate(m.SalesInvoice).scalar_subquery()
        existing = self.db.scalar(select(func.coalesce(func.sum(m.SalesInvoice.total - paid - allocated - credited + note_balance(self.inv, m.SalesInvoice, sales=True)), ZERO)).where(
            m.SalesInvoice.business_id == self.business_id, m.SalesInvoice.customer_id == customer_id,
            m.SalesInvoice.status == "posted",
        ))
        return max(ZERO, profile.credit_limit - existing)

    def credit_check(self, invoice, payment):
        outstanding = invoice.total - payment
        if outstanding < ZERO:
            invalid("Payment exceeds the invoice total")
        if not invoice.customer_id:
            if outstanding:
                invalid("Select a customer for any unpaid balance")
            return
        available = self.credit_available(invoice.customer_id)
        if outstanding > available:
            raise BusinessError("credit_limit", "The invoice would exceed the customer credit limit")

    def post(self, invoice, permission, payment=None):
        if invoice.status == "posted":
            return invoice
        if invoice.status != "draft":
            invalid("Only draft sales invoices can be posted")
        if invoice.currency != self.inv.settings.currency:
            invalid("Invoice currency no longer matches the business currency")
        self.credit_check(invoice, payment.amount if payment else ZERO)
        policy = self.db.get(m.SalesPolicy, self.business_id)
        if policy is None or (invoice.tax and not policy.tax_account_id):
            invalid("Configure sales and tax account mappings before posting")
        event = self.inv.start("sale_issue", Document(
            reference=invoice.reference, reason="Sales invoice", accounting_date=invoice.accounting_date,
        ))
        movements = []
        for line in invoice.lines:
            item = Item(product_id=line.product_id, unit_id=line.unit_id, batch_id=line.batch_id, quantity=line.quantity)
            if self.inv.quantity(item) != line.base_quantity:
                invalid("The unit conversion changed since this invoice was prepared")
            issued = self.inv.issue(event, item, invoice.warehouse_id, line.base_quantity)
            self.db.flush()
            movements.extend(issued)
            line.cost = money(-sum((movement.value for movement in issued), ZERO))
            self.db.add_all(m.SalesAllocation(
                business_id=self.business_id, invoice_line_id=line.id, movement_id=movement.id,
            ) for movement in issued)
        self.inv.finish(event, movements, offset_account_id=policy.cost_account_id, permission=permission)
        invoice.cost = money(sum((line.cost for line in invoice.lines), ZERO))
        invoice.transaction_id = event.id
        invoice.receivable_account_id = policy.receivable_account_id
        invoice.journal_id = self.journal("sales_invoice", invoice.id, invoice.accounting_date, [
            (policy.receivable_account_id, invoice.total), (policy.revenue_account_id, -invoice.subtotal),
            (policy.tax_account_id, -invoice.tax),
        ], permission)
        invoice.status = "posted"
        self.db.flush()
        if payment:
            self.settle(invoice, payment, invoice.accounting_date, permission)
        return invoice

    def settle(self, invoice, payload, day, permission):
        sale = isinstance(invoice, m.SalesInvoice)
        posted = invoice.status == "posted" if sale else invoice.posted
        if not posted or not invoice.accounting_date <= day <= self.inv.today:
            invalid("Payment requires a posted invoice and a valid accounting date")
        method = self.inv.record(m.PaymentMethod, payload.method_id)
        if not method.active:
            invalid("Payment method is inactive")
        self.validate_account(method.account_id, "asset")
        if payload.amount > min(self.outstanding(invoice), self.outstanding_as_of(invoice, day)):
            invalid("Payment exceeds the outstanding invoice balance")
        account = invoice.receivable_account_id if sale else invoice.payable_account_id
        if not account or method.account_id == account:
            invalid("Settlement requires distinct payment and control accounts")
        payment = m.Payment(
            id=uuid4(), business_id=self.business_id, method_id=method.id, amount=money(payload.amount),
            accounting_date=day, reference=payload.reference,
        )
        debit, credit = (method.account_id, account) if sale else (account, method.account_id)
        payment.journal_id = self.journal("sale_payment" if sale else "supplier_payment", payment.id, day, [
            (debit, payload.amount), (credit, -payload.amount),
        ], permission)
        self.db.add(payment)
        self.db.flush()
        self.db.add(m.PaymentAllocation(
            business_id=self.business_id, payment_id=payment.id, amount=payment.amount,
            sale_id=invoice.id if sale else None, supplier_invoice_id=invoice.id if not sale else None,
        ))
        return payment

    def return_sale(self, invoice, document, requested, *, cancellation=False, refund_payment_id=None):
        if invoice.price_type == "opening":
            invalid("An opening balance has no stock to return")
        permission = "sales:reverse" if cancellation else "returns_adjustments:post"
        if invoice.status != "posted" or not invoice.accounting_date <= document.accounting_date <= self.inv.today:
            invalid("Return requires a posted invoice and a valid accounting date")
        if cancellation and (self.paid(invoice) or self.db.scalar(select(m.SalesReturn.id).filter_by(
            business_id=self.business_id, invoice_id=invoice.id,
        ).limit(1))):
            invalid("An invoice with payments or returns requires a corrective document")
        if self.db.scalar(select(m.SalesReturn.id).filter_by(
            business_id=self.business_id, reference=document.reference,
        )):
            raise BusinessError("duplicate_return", "Return reference is already in use")
        allocations = self.db.execute(select(m.SalesAllocation, m.SalesInvoiceLine, stock.InventoryMovement).join(
            m.SalesInvoiceLine, m.SalesAllocation.invoice_line_id == m.SalesInvoiceLine.id,
        ).join(stock.InventoryMovement, m.SalesAllocation.movement_id == stock.InventoryMovement.id).where(
            m.SalesAllocation.business_id == self.business_id, m.SalesInvoiceLine.invoice_id == invoice.id,
        )).all()
        sources = {allocation.id: (line, movement) for allocation, line, movement in allocations}
        requests = [(item.allocation_id, item.quantity, item.disposition) for item in requested]
        if cancellation:
            if self.note_adjustment(invoice):
                invalid("Reverse the financial notes before cancelling this invoice")
            requests = [(allocation.id, -movement.quantity, "resalable") for allocation, _, movement in allocations]
        if len({allocation_id for allocation_id, _, _ in requests}) != len(requests):
            invalid("Each stock allocation may appear only once in a return")

        from app.modules.credit_debit.service import remaining_creditable_amount
        capacity, tax_capacity = remaining_creditable_amount(self.inv, invoice, True)
        remaining = min(self.outstanding(invoice), self.outstanding_as_of(invoice, document.accounting_date))
        returned = m.SalesReturn(
            business_id=self.business_id, invoice_id=invoice.id, reference=document.reference,
            accounting_date=document.accounting_date, reason=document.reason, cancellation=cancellation,
            subtotal=ZERO, tax=ZERO,
        )
        self.db.add(returned)
        for allocation_id, quantity, disposition in requests:
            if allocation_id not in sources:
                invalid("Return stock must belong to the original invoice")
            line, movement = sources[allocation_id]
            product = self.inv.record(Product, line.product_id)
            unit = self.inv.record(Unit, product.base_unit_id)
            if quantity != rounded(quantity, unit.precision):
                invalid("Return quantity exceeds the base unit precision")

            prior = self.db.execute(select(
                func.coalesce(func.sum(m.SalesReturnLine.quantity), ZERO),
                func.coalesce(func.sum(m.SalesReturnLine.cost), ZERO),
            ).where(m.SalesReturnLine.business_id == self.business_id, m.SalesReturnLine.allocation_id == allocation_id)).one()
            if quantity + prior[0] > -movement.quantity:
                invalid("Return exceeds the original stock quantity")

            line_prior = self.db.execute(select(
                func.coalesce(func.sum(m.SalesReturnLine.quantity), ZERO),
                func.coalesce(func.sum(m.SalesReturnLine.subtotal), ZERO),
                func.coalesce(func.sum(m.SalesReturnLine.tax), ZERO),
            ).join(m.SalesAllocation, m.SalesAllocation.id == m.SalesReturnLine.allocation_id).where(
                m.SalesReturnLine.business_id == self.business_id, m.SalesAllocation.invoice_line_id == line.id,
            )).one()
            cumulative = (line_prior[0] + quantity) / line.base_quantity
            subtotal = money(line.subtotal * cumulative) - line_prior[1]
            tax = money(line.tax * cumulative) - line_prior[2]
            cost = money(movement.value * (prior[0] + quantity) / movement.quantity) - prior[1]
            returned.subtotal += subtotal
            returned.tax += tax
            transaction = None
            if disposition != "damaged":
                transaction = self.restore(invoice, document, movement, unit.id, quantity, cost, disposition, permission)
            returned.lines.append(m.SalesReturnLine(
                business_id=self.business_id, allocation_id=allocation_id, quantity=quantity, subtotal=subtotal,
                tax=tax, cost=cost, transaction_id=transaction.id if transaction else None, disposition=disposition,
            ))
            self.db.flush()

        if returned.subtotal + returned.tax > capacity or returned.tax > tax_capacity:
            invalid("The return exceeds remaining invoice value or tax after posted notes")
        refund_amount = max(ZERO, returned.subtotal + returned.tax - remaining)
        if refund_amount and not refund_payment_id:
            invalid("Select an original payment to refund the amount above the unpaid balance")
        if refund_payment_id:
            if not refund_amount:
                invalid("The return is fully covered by the unpaid balance")
            self.refund_return(invoice, returned, refund_payment_id, refund_amount)
        if invoice.journal_id:
            original = self.db.scalars(select(JournalEntryLine).where(
                JournalEntryLine.business_id == self.business_id, JournalEntryLine.entry_id == invoice.journal_id,
            )).all()
            credits = {line.account_id: line.credit for line in original if line.credit}
            entries = [(invoice.receivable_account_id, -(returned.subtotal + returned.tax))]
            if returned.tax:
                # Revenue and tax accounts have distinct account kinds.
                tax_account = next(account for account in credits if self.inv.record(Account, account).kind == "liability")
                entries.append((tax_account, returned.tax))
            if returned.subtotal:
                revenue_account = next(account for account in credits if self.inv.record(Account, account).kind == "income")
                entries.append((revenue_account, returned.subtotal))
            returned.journal_id = self.journal("sales_return", returned.id, document.accounting_date, entries, permission)
        if cancellation:
            invoice.status = "reversed"
        return returned

    def refund_return(self, invoice, returned, payment_id, amount):
        payment = self.inv.record(m.Payment, payment_id)
        allocation = self.db.scalar(select(m.PaymentAllocation).filter_by(
            business_id=self.business_id, payment_id=payment.id, sale_id=invoice.id,
        ))
        if allocation is None or payment.accounting_date > returned.accounting_date:
            invalid("Refund must reference a payment allocated to this sale and dated on or before the return")
        refunded = self.db.scalar(select(func.coalesce(func.sum(m.SalesReturn.refunded), ZERO)).where(
            m.SalesReturn.business_id == self.business_id, m.SalesReturn.refund_payment_id == payment.id,
        ))
        if amount > allocation.amount - refunded:
            invalid("Refund exceeds the unrefunded original payment amount")
        source_account = self.db.scalar(select(JournalEntryLine.account_id).where(
            JournalEntryLine.business_id == self.business_id, JournalEntryLine.entry_id == payment.journal_id,
            JournalEntryLine.debit > ZERO,
        ))
        if not source_account:
            invalid("Original payment account is unavailable")
        returned.refund_journal_id = self.journal(
            "sales_refund", returned.id, returned.accounting_date,
            [(invoice.receivable_account_id, amount), (source_account, -amount)], "returns_adjustments:reverse",
        )
        returned.refund_payment_id = payment.id
        returned.refunded = amount

    def restore(self, invoice, document, original, unit_id, quantity, cost, disposition, permission):
        batch = self.inv.batch(original.batch_id, original.product_id)
        if disposition == "resalable" and not eligible(batch, self.inv.today):
            invalid("Expired or restricted stock can only be quarantined or marked damaged")
        if disposition == "quarantined":
            batch = stock.Batch(
                business_id=self.business_id, product_id=original.product_id, code=f"RET-{uuid4()}",
                received_date=batch.received_date if batch else document.accounting_date,
                expiry_date=batch.expiry_date if batch else None, status="quarantined",
            )
            self.db.add(batch)
            self.db.flush()
        event = self.inv.start("sale_return", Document(
            reference=f"SALE-RETURN-{uuid4()}", accounting_date=document.accounting_date, reason=document.reason,
        ))
        event.original_movement_id = original.id
        balance = self.inv.balance(original.product_id, original.warehouse_id, batch.id if batch else None, create=True)
        line = self.inv.movement(event, balance, unit_id, quantity, quantity, cost)
        cost_account = None
        if cost:
            issue = self.inv.record(stock.InventoryTransaction, invoice.transaction_id)
            cost_account = self.db.scalar(select(JournalEntryLine.account_id).where(
                JournalEntryLine.business_id == self.business_id, JournalEntryLine.entry_id == issue.journal_id,
                JournalEntryLine.debit > ZERO,
            ))
            if not cost_account:
                invalid("The original cost posting is missing")
        return self.inv.finish(event, [line], offset_account_id=cost_account, permission=permission)
