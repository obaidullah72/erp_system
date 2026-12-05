"""Party opening postings, supplier expenses, corrections, match groups and reminders."""
from alembic import op

revision = "0011_accounting_completion"
down_revision = "0010_accounting"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE opening_balance_drafts DROP CONSTRAINT ck_opening_balance_drafts_draft_only
    """)
    op.execute("""
        ALTER TABLE sales_invoices ALTER COLUMN warehouse_id DROP NOT NULL
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD COLUMN journal_id UUID
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD COLUMN sale_id UUID
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD COLUMN supplier_invoice_id UUID
    """)
    op.execute("""
        ALTER TABLE supplier_invoices ADD COLUMN source_kind VARCHAR(12) DEFAULT 'purchase' NOT NULL
    """)
    op.execute("""
        ALTER TABLE accounting_documents ADD COLUMN supplier_id UUID
    """)
    op.execute("""
        ALTER TABLE accounting_documents ADD COLUMN supplier_invoice_id UUID
    """)
    op.execute("""
        ALTER TABLE accounting_documents ADD COLUMN due_date DATE
    """)
    op.execute("""
        ALTER TABLE party_advances ADD COLUMN reversed_on DATE
    """)
    op.execute("""
        ALTER TABLE party_advances ADD COLUMN reversal_journal_id UUID
    """)
    op.execute("""
        ALTER TABLE party_advances ADD COLUMN reversal_reason VARCHAR(500)
    """)
    op.execute("""
        ALTER TABLE advance_allocations ADD COLUMN reversed_on DATE
    """)
    op.execute("""
        ALTER TABLE advance_allocations ADD COLUMN reversal_journal_id UUID
    """)
    op.execute("""
        ALTER TABLE advance_allocations ADD COLUMN reversal_reason VARCHAR(500)
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD CONSTRAINT ck_opening_balance_drafts_posting_state CHECK ((status='draft' AND journal_id IS NULL AND sale_id IS NULL AND supplier_invoice_id IS NULL) OR (status='posted' AND journal_id IS NOT NULL AND ((role='customer' AND sale_id IS NOT NULL AND supplier_invoice_id IS NULL) OR (role IN ('supplier','vendor') AND supplier_invoice_id IS NOT NULL AND sale_id IS NULL))))
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD CONSTRAINT fk_opening_balance_drafts_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id)
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD CONSTRAINT fk_opening_balance_drafts_sale_id_sales_invoices FOREIGN KEY(sale_id, business_id) REFERENCES sales_invoices (id, business_id)
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD CONSTRAINT fk_opening_balance_drafts_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id, business_id) REFERENCES supplier_invoices (id, business_id)
    """)
    op.execute("""
        ALTER TABLE supplier_invoices ADD CONSTRAINT ck_supplier_invoices_source_kind CHECK (source_kind IN ('purchase','expense','opening'))
    """)
    op.execute("""
        ALTER TABLE sales_invoices ADD CONSTRAINT ck_sales_invoices_source_location CHECK ((price_type = 'opening' AND warehouse_id IS NULL AND customer_id IS NOT NULL) OR (price_type IN ('retail','wholesale') AND warehouse_id IS NOT NULL))
    """)
    op.execute("""
        ALTER TABLE accounting_documents ADD CONSTRAINT fk_accounting_documents_supplier_id_parties FOREIGN KEY(supplier_id, business_id) REFERENCES parties (id, business_id)
    """)
    op.execute("""
        ALTER TABLE accounting_documents ADD CONSTRAINT fk_accounting_documents_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id, business_id) REFERENCES supplier_invoices (id, business_id)
    """)
    op.execute("""
        ALTER TABLE party_advances ADD CONSTRAINT ck_party_advances_reversal CHECK ((reversed_on IS NULL) = (reversal_journal_id IS NULL) AND (reversed_on IS NULL OR reversed_on >= accounting_date))
    """)
    op.execute("""
        ALTER TABLE party_advances ADD CONSTRAINT fk_party_advances_reversal_journal_id_journal_entries FOREIGN KEY(reversal_journal_id, business_id) REFERENCES journal_entries (id, business_id)
    """)
    op.execute("""
        ALTER TABLE advance_allocations ADD CONSTRAINT ck_advance_allocations_reversal CHECK ((reversed_on IS NULL) = (reversal_journal_id IS NULL) AND (reversed_on IS NULL OR reversed_on >= accounting_date))
    """)
    op.execute("""
        ALTER TABLE advance_allocations ADD CONSTRAINT fk_advance_allocations_reversal_journal_id_journal_entries FOREIGN KEY(reversal_journal_id, business_id) REFERENCES journal_entries (id, business_id)
    """)
    op.execute("""
        CREATE TABLE bank_match_groups (
            reconciliation_id UUID NOT NULL,
            amount NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bank_match_groups PRIMARY KEY (id),
            CONSTRAINT uq_bank_match_groups_business_id_id UNIQUE (business_id, id),
            CONSTRAINT fk_bank_match_groups_reconciliation_id_reconciliation_sessions FOREIGN KEY(reconciliation_id, business_id) REFERENCES reconciliation_sessions (id, business_id),
            CONSTRAINT fk_bank_match_groups_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bank_match_group_statement_lines (
            group_id UUID NOT NULL,
            line_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bank_match_group_statement_lines PRIMARY KEY (id),
            CONSTRAINT uq_bank_match_group_statement_lines_business_id_line_id UNIQUE (business_id, line_id),
            CONSTRAINT fk_bank_match_group_statement_lines_group_id_bank_match_groups FOREIGN KEY(group_id, business_id) REFERENCES bank_match_groups (id, business_id),
            CONSTRAINT fk_bank_match_group_statement_lines_line_id_bank_statem_3a06 FOREIGN KEY(line_id, business_id) REFERENCES bank_statement_lines (id, business_id),
            CONSTRAINT fk_bank_match_group_statement_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bank_match_group_ledger_lines (
            group_id UUID NOT NULL,
            line_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bank_match_group_ledger_lines PRIMARY KEY (id),
            CONSTRAINT uq_bank_match_group_ledger_lines_business_id_line_id UNIQUE (business_id, line_id),
            CONSTRAINT fk_bank_match_group_ledger_lines_group_id_bank_match_groups FOREIGN KEY(group_id, business_id) REFERENCES bank_match_groups (id, business_id),
            CONSTRAINT fk_bank_match_group_ledger_lines_line_id_journal_entry_lines FOREIGN KEY(line_id, business_id) REFERENCES journal_entry_lines (id, business_id),
            CONSTRAINT fk_bank_match_group_ledger_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE reminder_rules (
            customer_id UUID NOT NULL,
            recipient VARCHAR(254) NOT NULL,
            subject VARCHAR(200) NOT NULL,
            body VARCHAR(4000) NOT NULL,
            grace_days INTEGER NOT NULL,
            repeat_days INTEGER NOT NULL,
            enabled BOOLEAN NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_reminder_rules PRIMARY KEY (id),
            CONSTRAINT uq_reminder_rules_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_reminder_rules_business_id_customer_id UNIQUE (business_id, customer_id),
            CONSTRAINT fk_reminder_rules_customer_id_parties FOREIGN KEY(customer_id, business_id) REFERENCES parties (id, business_id),
            CONSTRAINT ck_reminder_rules_schedule CHECK (grace_days BETWEEN 0 AND 90 AND repeat_days BETWEEN 1 AND 90),
            CONSTRAINT fk_reminder_rules_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE reminder_deliveries (
            rule_id UUID NOT NULL,
            invoice_id UUID NOT NULL,
            scheduled_on DATE NOT NULL,
            recipient VARCHAR(254) NOT NULL,
            subject VARCHAR(200) NOT NULL,
            body VARCHAR(5000) NOT NULL,
            status VARCHAR(12) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_reminder_deliveries PRIMARY KEY (id),
            CONSTRAINT uq_reminder_deliveries_business_id_invoice_id_scheduled_on UNIQUE (business_id, invoice_id, scheduled_on),
            CONSTRAINT fk_reminder_deliveries_rule_id_reminder_rules FOREIGN KEY(rule_id, business_id) REFERENCES reminder_rules (id, business_id),
            CONSTRAINT fk_reminder_deliveries_invoice_id_sales_invoices FOREIGN KEY(invoice_id, business_id) REFERENCES sales_invoices (id, business_id),
            CONSTRAINT ck_reminder_deliveries_status CHECK (status IN ('pending','sending','sent','failed','skipped')),
            CONSTRAINT fk_reminder_deliveries_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE FUNCTION erp_posted_opening_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF OLD.status = 'posted' THEN
                RAISE EXCEPTION 'Posted opening balances are immutable' USING ERRCODE = '23514';
              END IF;
              IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
              RETURN NEW;
            END $$
    """)
    op.execute("""
        CREATE TRIGGER posted_opening_immutable BEFORE UPDATE OR DELETE ON opening_balance_drafts
            FOR EACH ROW EXECUTE FUNCTION erp_posted_opening_immutable()
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM opening_balance_drafts WHERE status='posted')
                 OR EXISTS (SELECT 1 FROM supplier_invoices WHERE source_kind<>'purchase')
                 OR EXISTS (SELECT 1 FROM party_advances WHERE reversed_on IS NOT NULL)
                 OR EXISTS (SELECT 1 FROM advance_allocations WHERE reversed_on IS NOT NULL)
                 OR EXISTS (SELECT 1 FROM bank_match_groups)
                 OR EXISTS (SELECT 1 FROM reminder_deliveries)
                 OR EXISTS (SELECT 1 FROM reminder_rules)
                 OR EXISTS (SELECT 1 FROM accounting_documents WHERE supplier_id IS NOT NULL)
              THEN RAISE EXCEPTION 'Finish or export Phase 5 accounting activity before downgrading'; END IF;
            END $$
    """)
    op.execute("""
        DROP TABLE reminder_deliveries
    """)
    op.execute("""
        DROP TABLE reminder_rules
    """)
    op.execute("""
        DROP TABLE bank_match_group_ledger_lines
    """)
    op.execute("""
        DROP TABLE bank_match_group_statement_lines
    """)
    op.execute("""
        DROP TABLE bank_match_groups
    """)
    op.execute("""
        DROP TRIGGER posted_opening_immutable ON opening_balance_drafts
    """)
    op.execute("""
        DROP FUNCTION erp_posted_opening_immutable()
    """)
    op.execute("""
        ALTER TABLE sales_invoices DROP CONSTRAINT ck_sales_invoices_source_location
    """)
    op.execute("""
        ALTER TABLE sales_invoices ALTER COLUMN warehouse_id SET NOT NULL
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts DROP CONSTRAINT ck_opening_balance_drafts_posting_state
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts ADD CONSTRAINT ck_opening_balance_drafts_draft_only CHECK (status = 'draft')
    """)
    op.execute("""
        ALTER TABLE advance_allocations DROP COLUMN reversed_on
    """)
    op.execute("""
        ALTER TABLE advance_allocations DROP COLUMN reversal_journal_id
    """)
    op.execute("""
        ALTER TABLE advance_allocations DROP COLUMN reversal_reason
    """)
    op.execute("""
        ALTER TABLE party_advances DROP COLUMN reversed_on
    """)
    op.execute("""
        ALTER TABLE party_advances DROP COLUMN reversal_journal_id
    """)
    op.execute("""
        ALTER TABLE party_advances DROP COLUMN reversal_reason
    """)
    op.execute("""
        ALTER TABLE accounting_documents DROP COLUMN supplier_id
    """)
    op.execute("""
        ALTER TABLE accounting_documents DROP COLUMN supplier_invoice_id
    """)
    op.execute("""
        ALTER TABLE accounting_documents DROP COLUMN due_date
    """)
    op.execute("""
        ALTER TABLE supplier_invoices DROP COLUMN source_kind
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts DROP COLUMN journal_id
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts DROP COLUMN sale_id
    """)
    op.execute("""
        ALTER TABLE opening_balance_drafts DROP COLUMN supplier_invoice_id
    """)
