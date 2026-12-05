"""Standalone invoice notes, reusable noncash credits and third-party freight."""
from alembic import op

revision = "0012_commercial_notes_freight"
down_revision = "0011_accounting_completion"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE supplier_invoices DROP CONSTRAINT ck_supplier_invoices_source_kind
    """)
    op.execute("""
        ALTER TABLE party_advances ALTER COLUMN liquid_account_id DROP NOT NULL
    """)
    op.execute("""
        CREATE TABLE commercial_notes (
            sale_id UUID,
            supplier_invoice_id UUID,
            adjustment_account_id UUID NOT NULL,
            tax_account_id UUID,
            journal_id UUID NOT NULL,
            reverses_id UUID,
            number VARCHAR(100) NOT NULL,
            kind VARCHAR(6) NOT NULL,
            accounting_date DATE NOT NULL,
            reason VARCHAR(500) NOT NULL,
            net NUMERIC(20, 2) NOT NULL,
            tax NUMERIC(20, 2) NOT NULL,
            balance_change NUMERIC(20, 2) NOT NULL,
            unapplied NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_commercial_notes PRIMARY KEY (id),
            CONSTRAINT uq_commercial_notes_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_commercial_notes_business_id_number UNIQUE (business_id, number),
            CONSTRAINT uq_commercial_notes_business_id_reverses_id UNIQUE (business_id, reverses_id),
            CONSTRAINT fk_commercial_notes_sale_id_sales_invoices FOREIGN KEY(sale_id, business_id) REFERENCES sales_invoices (id, business_id),
            CONSTRAINT fk_commercial_notes_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id, business_id) REFERENCES supplier_invoices (id, business_id),
            CONSTRAINT fk_commercial_notes_adjustment_account_id_accounts FOREIGN KEY(adjustment_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_commercial_notes_tax_account_id_accounts FOREIGN KEY(tax_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_commercial_notes_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_commercial_notes_reverses_id_commercial_notes FOREIGN KEY(reverses_id, business_id) REFERENCES commercial_notes (id, business_id),
            CONSTRAINT ck_commercial_notes_invoice CHECK ((sale_id IS NULL) <> (supplier_invoice_id IS NULL)),
            CONSTRAINT ck_commercial_notes_amounts CHECK (kind IN ('credit','debit') AND net > 0 AND tax >= 0 AND unapplied >= 0 AND abs(balance_change) + unapplied = net + tax),
            CONSTRAINT fk_commercial_notes_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        ALTER TABLE goods_receipts ADD COLUMN freight_amount NUMERIC(20, 2) DEFAULT '0' NOT NULL
    """)
    op.execute("""
        ALTER TABLE goods_receipts ADD COLUMN freight_invoice_id UUID
    """)
    op.execute("""
        ALTER TABLE goods_receipts ADD COLUMN freight_return_account_id UUID
    """)
    op.execute("""
        ALTER TABLE goods_receipt_lines ADD COLUMN external_freight NUMERIC(20, 2) DEFAULT '0' NOT NULL
    """)
    op.execute("""
        ALTER TABLE purchase_return_lines ADD COLUMN freight_expensed NUMERIC(20, 2) DEFAULT '0' NOT NULL
    """)
    op.execute("""
        ALTER TABLE party_advances ADD COLUMN commercial_note_id UUID
    """)
    op.execute("""
        ALTER TABLE goods_receipts ADD CONSTRAINT ck_goods_receipts_freight_posting CHECK ((freight_amount = 0 AND freight_invoice_id IS NULL AND freight_return_account_id IS NULL) OR (freight_amount > 0 AND freight_invoice_id IS NOT NULL AND freight_return_account_id IS NOT NULL))
    """)
    op.execute("""
        ALTER TABLE goods_receipts ADD CONSTRAINT fk_goods_receipts_freight_invoice_id_supplier_invoices FOREIGN KEY(freight_invoice_id, business_id) REFERENCES supplier_invoices (id, business_id)
    """)
    op.execute("""
        ALTER TABLE goods_receipts ADD CONSTRAINT fk_goods_receipts_freight_return_account_id_accounts FOREIGN KEY(freight_return_account_id, business_id) REFERENCES accounts (id, business_id)
    """)
    op.execute("""
        ALTER TABLE party_advances ADD CONSTRAINT ck_party_advances_funding_source CHECK ((liquid_account_id IS NULL) <> (commercial_note_id IS NULL))
    """)
    op.execute("""
        ALTER TABLE party_advances ADD CONSTRAINT fk_party_advances_commercial_note_id_commercial_notes FOREIGN KEY(commercial_note_id, business_id) REFERENCES commercial_notes (id, business_id)
    """)
    op.execute("""
        ALTER TABLE party_advances ADD CONSTRAINT uq_party_advances_business_id_commercial_note_id UNIQUE (business_id, commercial_note_id)
    """)
    op.execute("""
        ALTER TABLE supplier_invoices ADD CONSTRAINT ck_supplier_invoices_source_kind CHECK (source_kind IN ('purchase','expense','opening','freight'))
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM commercial_notes)
                 OR EXISTS (SELECT 1 FROM supplier_invoices WHERE source_kind='freight')
              THEN RAISE EXCEPTION 'Commercial notes or freight are posted under this migration'; END IF;
            END $$
    """)
    op.execute("""
        ALTER TABLE party_advances DROP CONSTRAINT ck_party_advances_funding_source
    """)
    op.execute("""
        ALTER TABLE party_advances DROP COLUMN commercial_note_id
    """)
    op.execute("""
        ALTER TABLE purchase_return_lines DROP COLUMN freight_expensed
    """)
    op.execute("""
        ALTER TABLE goods_receipt_lines DROP COLUMN external_freight
    """)
    op.execute("""
        ALTER TABLE goods_receipts DROP COLUMN freight_amount
    """)
    op.execute("""
        ALTER TABLE goods_receipts DROP COLUMN freight_invoice_id
    """)
    op.execute("""
        ALTER TABLE goods_receipts DROP COLUMN freight_return_account_id
    """)
    op.execute("""
        ALTER TABLE party_advances ALTER COLUMN liquid_account_id SET NOT NULL
    """)
    op.execute("""
        ALTER TABLE supplier_invoices DROP CONSTRAINT ck_supplier_invoices_source_kind
    """)
    op.execute("""
        ALTER TABLE supplier_invoices ADD CONSTRAINT ck_supplier_invoices_source_kind CHECK (source_kind IN ('purchase','expense','opening'))
    """)
    op.execute("""
        DROP TABLE commercial_notes
    """)
