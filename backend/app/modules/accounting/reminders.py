"""Dated reminder queue with explicit recipient approval and durable send claims."""
from datetime import timedelta
from string import Template

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.model_registry import Business
from app.modules.accounting.ledger import open_items
from app.modules.accounting.models import ReminderDelivery, ReminderRule
from app.modules.accounting.service import invalid
from app.modules.inventory.service import InventoryService
from app.modules.master_data.models import CustomerProfile, Party
from app.modules.master_data.repository import lock_business
from app.modules.sales.models import SalesInvoice
from app.modules.sales.service import SalesService

VARIABLES = {"customer", "invoice", "amount", "currency", "due_date"}


def active_customer(inv, customer_id):
    profile = inv.db.get(CustomerProfile, (inv.business_id, customer_id))
    party = inv.db.get(Party, customer_id)
    return bool(party and party.business_id == inv.business_id and party.active and not party.archived
                and profile and profile.active and not profile.archived)


def save_rule(inv, customer_id, payload):
    if not active_customer(inv, customer_id):
        invalid("Select an active customer")
    for value in (payload.subject, payload.body):
        template = Template(value)
        if not template.is_valid() or set(template.get_identifiers()) - VARIABLES:
            invalid("Reminder template variables are customer, invoice, amount, currency and due_date")
    if "\n" in payload.subject or "\r" in payload.subject:
        invalid("The email subject must be one line")
    settings = get_settings()
    if payload.enabled and not (settings.payment_reminders_enabled and settings.reminder_transport_ready):
        invalid("Configure and enable the reminder email transport before approving delivery")
    rule = inv.db.scalar(select(ReminderRule).filter_by(business_id=inv.business_id, customer_id=customer_id))
    if rule is None:
        rule = ReminderRule(business_id=inv.business_id, customer_id=customer_id)
        inv.db.add(rule)
    for key, value in payload.model_dump().items():
        setattr(rule, key, value)
    return rule


def queue_due(inv):
    lock_business(inv.db, inv.business_id)
    rules = {rule.customer_id: rule for rule in inv.db.scalars(select(ReminderRule).filter_by(
        business_id=inv.business_id, enabled=True,
    )) if active_customer(inv, rule.customer_id)}
    if not rules:
        return
    for entry in open_items(inv, inv.today, sales=True)["items"]:
        if entry["outstanding"] <= 0:
            continue
        invoice = inv.record(SalesInvoice, entry["id"])
        rule = rules.get(invoice.customer_id)
        if not rule or invoice.due_date + timedelta(days=rule.grace_days) >= inv.today:
            continue
        last = inv.db.scalar(select(func.max(ReminderDelivery.scheduled_on)).where(
            ReminderDelivery.business_id == inv.business_id, ReminderDelivery.invoice_id == invoice.id,
        ))
        if last is not None and (inv.today - last).days < rule.repeat_days:
            continue
        subject, body = render(rule, invoice, entry["outstanding"])
        inv.db.add(ReminderDelivery(
            business_id=inv.business_id, rule_id=rule.id, invoice_id=invoice.id, scheduled_on=inv.today,
            recipient=rule.recipient, subject=subject, body=body,
        ))


def render(rule, invoice, outstanding):
    values = {"customer": invoice.customer_name or "", "invoice": invoice.reference,
              "amount": f"{outstanding:.2f}", "currency": invoice.currency, "due_date": str(invoice.due_date)}
    subject = " ".join(Template(rule.subject).substitute(values).split())[:200]
    return subject, Template(rule.body).substitute(values)[:5000]


def deliver_pending(session_factory, send, settings):
    if not (settings.payment_reminders_enabled and settings.reminder_transport_ready):
        return
    for _ in range(100):
        with session_factory.begin() as db:
            item = db.scalar(select(ReminderDelivery).filter_by(status="pending").order_by(
                ReminderDelivery.scheduled_on, ReminderDelivery.id,
            ).with_for_update(skip_locked=True).limit(1))
            if item is None:
                break
            inv = InventoryService(db, item.business_id)
            rule = inv.record(ReminderRule, item.rule_id)
            invoice = inv.record(SalesInvoice, item.invoice_id)
            business = db.get(Business, item.business_id)
            outstanding = SalesService(inv).outstanding(invoice)
            if (not business or not business.active or not rule.enabled or rule.recipient != item.recipient
                    or not active_customer(inv, rule.customer_id) or invoice.status != "posted" or outstanding <= 0
                    or invoice.due_date + timedelta(days=rule.grace_days) >= inv.today):
                item.status = "skipped"
                continue
            item.subject, item.body = render(rule, invoice, outstanding)
            item.status = "sending"
            delivery_id, recipient, subject, body = item.id, item.recipient, item.subject, item.body
        try:
            send(settings, recipient, subject, body, delivery_id)
        except (OSError, ValueError):
            status = "failed"
        else:
            status = "sent"
        with session_factory.begin() as db:
            db.get(ReminderDelivery, delivery_id).status = status
