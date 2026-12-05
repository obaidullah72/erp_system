"""Post previously imported party openings through the invoice subledgers."""
from app.db.model_registry import Account, now
from app.modules.accounting.service import control_accounts, invalid
from app.modules.master_data.models import CustomerProfile, Party, SupplierProfile, VendorProfile
from app.modules.master_data.service import active_ref
from app.modules.purchases.models import PurchasePolicy, SupplierInvoice
from app.modules.sales.models import SalesInvoice, SalesPolicy


def payable_account(inv):
    policy = inv.db.get(PurchasePolicy, inv.business_id)
    if not policy:
        invalid("Configure the supplier payable control account first")
    return policy.payable_account_id


def post_opening(inv, row):
    from app.modules.sales.service import SalesService

    if row.status == "posted":
        return row
    if row.archived or not row.active or row.currency != inv.settings.currency or row.accounting_date > inv.today:
        invalid("An active base-currency draft and a valid posting date are required")
    party = active_ref(inv.db, Party, inv.business_id, row.party_id)
    customer = row.role == "customer"
    profile_model = {"customer": CustomerProfile, "supplier": SupplierProfile, "vendor": VendorProfile}[row.role]
    profile = inv.db.get(profile_model, (inv.business_id, party.id))
    if not profile or not profile.active or profile.archived:
        invalid("The party role is inactive")
    policy = inv.db.get(SalesPolicy, inv.business_id) if customer else None
    if customer and policy is None:
        invalid("Configure the sales receivable control account first")
    control = policy.receivable_account_id if customer else payable_account(inv)
    if row.account_id and row.account_id != control:
        invalid("The opening account must match the configured party control account")
    if not row.offset_account_id:
        invalid("Select a separate opening equity account on the draft")
    offset = inv.record(Account, row.offset_account_id)
    if offset.kind != "equity" or offset.id in control_accounts(inv):
        invalid("Opening offsets must use an equity account outside the operational controls")
    amount = row.amount if customer else -row.amount
    journal_id = SalesService(inv).journal(
        "party_opening", row.id, row.accounting_date, [(control, amount), (offset.id, -amount)], "accounting:post",
    )
    common = dict(business_id=inv.business_id, reference=f"OPEN-{row.id}", accounting_date=row.accounting_date,
                  due_date=row.accounting_date, total=row.amount, journal_id=journal_id)
    if customer:
        invoice = SalesInvoice(**common, customer_id=party.id, customer_name=party.name, price_type="opening",
                               status="posted", subtotal=row.amount, tax=0, currency=row.currency,
                               receivable_account_id=control)
    else:
        invoice = SupplierInvoice(**common, supplier_id=party.id, posted=True, source_kind="opening",
                                  payable_account_id=control)
    inv.db.add(invoice)
    inv.db.flush()
    if customer:
        row.sale_id = invoice.id
    else:
        row.supplier_invoice_id = invoice.id
    row.account_id = control
    row.journal_id = journal_id
    row.status = "posted"
    row.version += 1
    row.updated_by = inv.actor_id
    row.updated_at = now()
    return row
