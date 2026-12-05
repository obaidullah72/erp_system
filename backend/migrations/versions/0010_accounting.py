"""Accounting documents, fiscal locks and cash and bank reconciliation."""
from alembic import op

revision = "0010_accounting"
down_revision = "0009_commerce_posting"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE accounts
          ADD COLUMN parent_id UUID,
          ADD COLUMN liquid_kind VARCHAR(4),
          ADD COLUMN cash_flow_category VARCHAR(12),
          ADD CONSTRAINT fk_accounts_parent_id_accounts FOREIGN KEY (parent_id, business_id) REFERENCES accounts (id, business_id),
          ADD CONSTRAINT ck_accounts_liquid_kind CHECK (liquid_kind IN ('cash','bank') AND kind = 'asset' OR liquid_kind IS NULL),
          ADD CONSTRAINT ck_accounts_cash_flow_category CHECK (cash_flow_category IN ('operating','investing','financing'));
        ALTER TABLE journal_entry_lines ADD CONSTRAINT uq_journal_entry_lines_business_id_id UNIQUE (business_id, id);
    """)
    op.execute("""
        CREATE TABLE fiscal_periods (
            name VARCHAR(100) NOT NULL,
            starts_on DATE NOT NULL,
            ends_on DATE NOT NULL,
            closed BOOLEAN NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_fiscal_periods PRIMARY KEY (id),
            CONSTRAINT uq_fiscal_periods_business_id_name UNIQUE (business_id, name),
            CONSTRAINT ck_fiscal_periods_dates CHECK (ends_on >= starts_on),
            CONSTRAINT fk_fiscal_periods_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE accounting_documents (
            kind VARCHAR(20) NOT NULL,
            reference VARCHAR(100) NOT NULL,
            memo VARCHAR(500) NOT NULL,
            accounting_date DATE NOT NULL,
            lines JSON NOT NULL,
            journal_id UUID,
            reversal_id UUID,
            reversal_reason VARCHAR(500),
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_accounting_documents PRIMARY KEY (id),
            CONSTRAINT uq_accounting_documents_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_accounting_documents_business_id_kind_reference UNIQUE (business_id, kind, reference),
            CONSTRAINT fk_accounting_documents_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_accounting_documents_reversal_id_journal_entries FOREIGN KEY(reversal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_accounting_documents_kind CHECK (kind IN ('manual','opening','expense','transfer','cash_adjustment')),
            CONSTRAINT fk_accounting_documents_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bank_statement_imports (
            account_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            starts_on DATE NOT NULL,
            ends_on DATE NOT NULL,
            opening_balance NUMERIC(20, 2) NOT NULL,
            closing_balance NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bank_statement_imports PRIMARY KEY (id),
            CONSTRAINT uq_bank_statement_imports_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_bank_statement_imports_business_id_account_id_reference UNIQUE (business_id, account_id, reference),
            CONSTRAINT fk_bank_statement_imports_account_id_accounts FOREIGN KEY(account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT ck_bank_statement_imports_dates CHECK (ends_on >= starts_on),
            CONSTRAINT fk_bank_statement_imports_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bank_statement_lines (
            import_id UUID NOT NULL,
            account_id UUID NOT NULL,
            external_id VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            amount NUMERIC(20, 2) NOT NULL,
            description VARCHAR(500) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bank_statement_lines PRIMARY KEY (id),
            CONSTRAINT uq_bank_statement_lines_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_bank_statement_lines_business_id_account_id_external_id UNIQUE (business_id, account_id, external_id),
            CONSTRAINT fk_bank_statement_lines_import_id_bank_statement_imports FOREIGN KEY(import_id, business_id) REFERENCES bank_statement_imports (id, business_id),
            CONSTRAINT fk_bank_statement_lines_account_id_accounts FOREIGN KEY(account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT ck_bank_statement_lines_amount CHECK (amount <> 0),
            CONSTRAINT fk_bank_statement_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE reconciliation_sessions (
            account_id UUID NOT NULL,
            bank_import_id UUID,
            adjustment_journal_id UUID,
            as_of DATE NOT NULL,
            statement_balance NUMERIC(20, 2) NOT NULL,
            expected_balance NUMERIC(20, 2),
            finalized BOOLEAN NOT NULL,
            memo VARCHAR(500) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_reconciliation_sessions PRIMARY KEY (id),
            CONSTRAINT uq_reconciliation_sessions_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_reconciliation_sessions_business_id_account_id_as_of UNIQUE (business_id, account_id, as_of),
            CONSTRAINT uq_reconciliation_sessions_business_id_bank_import_id UNIQUE (business_id, bank_import_id),
            CONSTRAINT fk_reconciliation_sessions_bank_import_id_bank_statemen_0557 FOREIGN KEY(bank_import_id, business_id) REFERENCES bank_statement_imports (id, business_id),
            CONSTRAINT fk_reconciliation_sessions_adjustment_journal_id_journa_53ce FOREIGN KEY(adjustment_journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_reconciliation_sessions_account_id_accounts FOREIGN KEY(account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_reconciliation_sessions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE reconciliation_matches (
            reconciliation_id UUID NOT NULL,
            statement_line_id UUID NOT NULL,
            journal_line_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_reconciliation_matches PRIMARY KEY (id),
            CONSTRAINT uq_reconciliation_matches_business_id_statement_line_id UNIQUE (business_id, statement_line_id),
            CONSTRAINT uq_reconciliation_matches_business_id_journal_line_id UNIQUE (business_id, journal_line_id),
            CONSTRAINT fk_reconciliation_matches_statement_line_id_bank_statem_1413 FOREIGN KEY(statement_line_id, business_id) REFERENCES bank_statement_lines (id, business_id),
            CONSTRAINT fk_reconciliation_matches_reconciliation_id_reconciliat_a15a FOREIGN KEY(reconciliation_id, business_id) REFERENCES reconciliation_sessions (id, business_id),
            CONSTRAINT fk_reconciliation_matches_journal_line_id_journal_entry_lines FOREIGN KEY(journal_line_id, business_id) REFERENCES journal_entry_lines (id, business_id),
            CONSTRAINT fk_reconciliation_matches_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)

    op.execute("""
        CREATE TABLE party_advances (
            direction VARCHAR(8) NOT NULL,
            party_id UUID NOT NULL,
            liquid_account_id UUID NOT NULL,
            advance_account_id UUID NOT NULL,
            journal_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            amount NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_party_advances PRIMARY KEY (id),
            CONSTRAINT uq_party_advances_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_party_advances_business_id_direction_reference UNIQUE (business_id, direction, reference),
            CONSTRAINT fk_party_advances_party_id_parties FOREIGN KEY(party_id, business_id) REFERENCES parties (id, business_id),
            CONSTRAINT fk_party_advances_liquid_account_id_accounts FOREIGN KEY(liquid_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_party_advances_advance_account_id_accounts FOREIGN KEY(advance_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_party_advances_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_party_advances_direction_amount CHECK (direction IN ('customer','supplier') AND amount > 0),
            CONSTRAINT fk_party_advances_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE advance_allocations (
            advance_id UUID NOT NULL,
            sale_id UUID,
            supplier_invoice_id UUID,
            journal_id UUID NOT NULL,
            accounting_date DATE NOT NULL,
            amount NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_advance_allocations PRIMARY KEY (id),
            CONSTRAINT fk_advance_allocations_advance_id_party_advances FOREIGN KEY(advance_id, business_id) REFERENCES party_advances (id, business_id),
            CONSTRAINT fk_advance_allocations_sale_id_sales_invoices FOREIGN KEY(sale_id, business_id) REFERENCES sales_invoices (id, business_id),
            CONSTRAINT fk_advance_allocations_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id, business_id) REFERENCES supplier_invoices (id, business_id),
            CONSTRAINT fk_advance_allocations_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_advance_allocations_allocation CHECK ((sale_id IS NULL) <> (supplier_invoice_id IS NULL) AND amount > 0),
            CONSTRAINT fk_advance_allocations_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE expense_attachments (
            expense_id UUID NOT NULL,
            filename VARCHAR(160) NOT NULL,
            media_type VARCHAR(32) NOT NULL,
            digest VARCHAR(64) NOT NULL,
            content BYTEA NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_expense_attachments PRIMARY KEY (id),
            CONSTRAINT fk_expense_attachments_expense_id_accounting_documents FOREIGN KEY(expense_id, business_id) REFERENCES accounting_documents (id, business_id),
            CONSTRAINT uq_expense_attachments_business_id_expense_id_digest UNIQUE (business_id, expense_id, digest),
            CONSTRAINT fk_expense_attachments_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE FUNCTION erp_fiscal_period_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          PERFORM 1 FROM business_settings WHERE business_id = NEW.business_id FOR UPDATE;
          IF EXISTS (
            SELECT 1 FROM fiscal_periods
             WHERE business_id = NEW.business_id AND closed
               AND NEW.accounting_date BETWEEN starts_on AND ends_on
          ) THEN RAISE EXCEPTION 'The accounting period is closed' USING ERRCODE = '23514'; END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fiscal_period_guard BEFORE INSERT ON journal_entries
            FOR EACH ROW EXECUTE FUNCTION erp_fiscal_period_guard();
    """)


def downgrade():
    op.execute("DROP TRIGGER fiscal_period_guard ON journal_entries")
    op.execute("DROP FUNCTION erp_fiscal_period_guard()")
    op.drop_table("expense_attachments")
    op.drop_table("advance_allocations")
    op.drop_table("party_advances")
    op.drop_table("reconciliation_matches")
    op.drop_table("reconciliation_sessions")
    op.drop_table("bank_statement_lines")
    op.drop_table("bank_statement_imports")
    op.drop_table("accounting_documents")
    op.drop_table("fiscal_periods")
    op.execute("""
        ALTER TABLE journal_entry_lines DROP CONSTRAINT uq_journal_entry_lines_business_id_id;
        ALTER TABLE accounts DROP COLUMN parent_id, DROP COLUMN liquid_kind, DROP COLUMN cash_flow_category;
    """)
