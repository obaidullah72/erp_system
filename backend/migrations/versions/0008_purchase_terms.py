"""Purchase terms, landed cost, and supplier returns."""
from alembic import op

revision = "0008_purchase_terms"
down_revision = "0007_sales"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE purchase_policies
            ADD COLUMN tax_account_id UUID,
            ADD COLUMN variance_account_id UUID,
            ADD COLUMN tax_rate NUMERIC(20,6) NOT NULL DEFAULT 0,
            ADD COLUMN over_receipt_percent NUMERIC(20,6) NOT NULL DEFAULT 0,
            ADD FOREIGN KEY (tax_account_id, business_id) REFERENCES accounts (id, business_id),
            ADD FOREIGN KEY (variance_account_id, business_id) REFERENCES accounts (id, business_id);
        ALTER TABLE goods_receipts ADD COLUMN landed_charge NUMERIC(20,2) NOT NULL DEFAULT 0;
        ALTER TABLE supplier_invoices
            ADD COLUMN discount NUMERIC(20,2) NOT NULL DEFAULT 0,
            ADD COLUMN tax_rate NUMERIC(20,6) NOT NULL DEFAULT 0,
            ADD COLUMN tax NUMERIC(20,2) NOT NULL DEFAULT 0,
            ADD COLUMN tax_account_id UUID,
            ADD COLUMN variance_account_id UUID,
            ADD COLUMN payable_account_id UUID,
            ADD FOREIGN KEY (tax_account_id, business_id) REFERENCES accounts (id, business_id),
            ADD FOREIGN KEY (variance_account_id, business_id) REFERENCES accounts (id, business_id),
            ADD FOREIGN KEY (payable_account_id, business_id) REFERENCES accounts (id, business_id);
        UPDATE supplier_invoices AS invoices
           SET payable_account_id = lines.account_id
          FROM journal_entry_lines AS lines
         WHERE invoices.business_id = lines.business_id AND invoices.journal_id = lines.entry_id AND lines.credit > 0;
    """)
    op.execute("""
        CREATE TABLE purchase_returns (
            invoice_id UUID,
            receipt_id UUID,
            reference VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            reason VARCHAR(500) NOT NULL,
            total NUMERIC(20, 2) NOT NULL,
            journal_id UUID,
            reimbursement_payment_id UUID,
            reimbursement_journal_id UUID,
            reimbursed NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_purchase_returns PRIMARY KEY (id),
            CONSTRAINT uq_purchase_returns_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_purchase_returns_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT fk_purchase_returns_invoice_id_supplier_invoices FOREIGN KEY(invoice_id, business_id) REFERENCES supplier_invoices (id, business_id),
            CONSTRAINT fk_purchase_returns_receipt_id_goods_receipts FOREIGN KEY(receipt_id, business_id) REFERENCES goods_receipts (id, business_id),
            CONSTRAINT ck_purchase_returns_one_source CHECK ((invoice_id IS NULL) <> (receipt_id IS NULL)),
            CONSTRAINT fk_purchase_returns_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_purchase_returns_reimbursement_payment_id_payments FOREIGN KEY(reimbursement_payment_id, business_id) REFERENCES payments (id, business_id),
            CONSTRAINT fk_purchase_returns_reimbursement_journal_id_journal_entries FOREIGN KEY(reimbursement_journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_purchase_returns_reimbursement CHECK (reimbursed >= 0 AND (reimbursed = 0 OR reimbursement_payment_id IS NOT NULL)),
            CONSTRAINT fk_purchase_returns_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE purchase_return_lines (
            return_id UUID NOT NULL,
            invoice_line_id UUID,
            receipt_line_id UUID NOT NULL,
            transaction_id UUID NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            stock_value NUMERIC(20, 2) NOT NULL,
            discount NUMERIC(20, 2) NOT NULL,
            tax NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_purchase_return_lines PRIMARY KEY (id),
            CONSTRAINT uq_purchase_return_lines_business_id_return_id_invoice_line_id UNIQUE (business_id, return_id, invoice_line_id),
            CONSTRAINT fk_purchase_return_lines_return_id_purchase_returns FOREIGN KEY(return_id, business_id) REFERENCES purchase_returns (id, business_id),
            CONSTRAINT fk_purchase_return_lines_invoice_line_id_supplier_invoice_lines FOREIGN KEY(invoice_line_id, business_id) REFERENCES supplier_invoice_lines (id, business_id),
            CONSTRAINT fk_purchase_return_lines_receipt_line_id_goods_receipt_lines FOREIGN KEY(receipt_line_id, business_id) REFERENCES goods_receipt_lines (id, business_id),
            CONSTRAINT uq_purchase_return_lines_business_id_return_id_receipt_line_id UNIQUE (business_id, return_id, receipt_line_id),
            CONSTRAINT fk_purchase_return_lines_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT ck_purchase_return_lines_amounts CHECK (quantity > 0 AND stock_value >= 0 AND discount >= 0 AND tax >= 0),
            CONSTRAINT fk_purchase_return_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)


def downgrade():
    op.drop_table("purchase_return_lines")
    op.drop_table("purchase_returns")
    op.execute("""
        ALTER TABLE supplier_invoices DROP COLUMN payable_account_id, DROP COLUMN variance_account_id,
            DROP COLUMN tax_account_id, DROP COLUMN tax, DROP COLUMN tax_rate, DROP COLUMN discount;
        ALTER TABLE goods_receipts DROP COLUMN landed_charge;
        ALTER TABLE purchase_policies DROP COLUMN tax_account_id, DROP COLUMN variance_account_id,
            DROP COLUMN tax_rate, DROP COLUMN over_receipt_percent;
    """)
