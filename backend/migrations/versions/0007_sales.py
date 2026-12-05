"""Sales, POS, settlements, and sales returns."""
from alembic import op

revision = "0007_sales"
down_revision = "0006_purchasing"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE sales_policies (
            business_id UUID NOT NULL,
            receivable_account_id UUID NOT NULL,
            revenue_account_id UUID NOT NULL,
            cost_account_id UUID NOT NULL,
            tax_account_id UUID,
            tax_rate NUMERIC(20, 6) NOT NULL,
            CONSTRAINT pk_sales_policies PRIMARY KEY (business_id),
            CONSTRAINT fk_sales_policies_receivable_account_id_accounts FOREIGN KEY(receivable_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_sales_policies_revenue_account_id_accounts FOREIGN KEY(revenue_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_sales_policies_cost_account_id_accounts FOREIGN KEY(cost_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_sales_policies_tax_account_id_accounts FOREIGN KEY(tax_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT ck_sales_policies_valid_tax_rate CHECK (tax_rate BETWEEN 0 AND 100),
            CONSTRAINT fk_sales_policies_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE sales_invoices (
            reference VARCHAR(100) NOT NULL,
            customer_id UUID,
            warehouse_id UUID NOT NULL,
            accounting_date DATE NOT NULL,
            due_date DATE NOT NULL,
            price_type VARCHAR(12) NOT NULL,
            status VARCHAR(12) NOT NULL,
            subtotal NUMERIC(20, 2) NOT NULL,
            tax NUMERIC(20, 2) NOT NULL,
            total NUMERIC(20, 2) NOT NULL,
            cost NUMERIC(20, 2) NOT NULL,
            currency VARCHAR(3) NOT NULL,
            customer_name VARCHAR(160),
            receivable_account_id UUID,
            transaction_id UUID,
            journal_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_sales_invoices PRIMARY KEY (id),
            CONSTRAINT uq_sales_invoices_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_sales_invoices_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT fk_sales_invoices_customer_id_parties FOREIGN KEY(customer_id, business_id) REFERENCES parties (id, business_id),
            CONSTRAINT fk_sales_invoices_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT fk_sales_invoices_receivable_account_id_accounts FOREIGN KEY(receivable_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_sales_invoices_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT fk_sales_invoices_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_sales_invoices_status CHECK (status IN ('draft','posted','reversed')),
            CONSTRAINT ck_sales_invoices_amounts CHECK (subtotal >= 0 AND tax >= 0 AND total = subtotal + tax AND cost >= 0),
            CONSTRAINT fk_sales_invoices_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("CREATE INDEX ix_sales_invoice_customer ON sales_invoices (business_id, customer_id, status)")
    op.execute("""
        CREATE TABLE sales_invoice_lines (
            invoice_id UUID NOT NULL,
            position INTEGER NOT NULL,
            product_id UUID NOT NULL,
            product_name VARCHAR(160) NOT NULL,
            unit_id UUID NOT NULL,
            batch_id UUID,
            quantity NUMERIC(20, 6) NOT NULL,
            base_quantity NUMERIC(20, 6) NOT NULL,
            unit_price NUMERIC(20, 6) NOT NULL,
            discount NUMERIC(20, 2) NOT NULL,
            subtotal NUMERIC(20, 2) NOT NULL,
            tax_rate NUMERIC(20, 6) NOT NULL,
            tax NUMERIC(20, 2) NOT NULL,
            cost NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_sales_invoice_lines PRIMARY KEY (id),
            CONSTRAINT uq_sales_invoice_lines_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_sales_invoice_lines_business_id_invoice_id_position UNIQUE (business_id, invoice_id, position),
            CONSTRAINT fk_sales_invoice_lines_invoice_id_sales_invoices FOREIGN KEY(invoice_id, business_id) REFERENCES sales_invoices (id, business_id),
            CONSTRAINT fk_sales_invoice_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_sales_invoice_lines_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id),
            CONSTRAINT fk_sales_invoice_lines_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
            CONSTRAINT ck_sales_invoice_lines_amounts CHECK (quantity > 0 AND base_quantity > 0 AND subtotal >= 0 AND tax >= 0 AND cost >= 0),
            CONSTRAINT fk_sales_invoice_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE sales_allocations (
            invoice_line_id UUID NOT NULL,
            movement_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_sales_allocations PRIMARY KEY (id),
            CONSTRAINT uq_sales_allocations_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_sales_allocations_business_id_movement_id UNIQUE (business_id, movement_id),
            CONSTRAINT fk_sales_allocations_invoice_line_id_sales_invoice_lines FOREIGN KEY(invoice_line_id, business_id) REFERENCES sales_invoice_lines (id, business_id),
            CONSTRAINT fk_sales_allocations_movement_id_inventory_movements FOREIGN KEY(movement_id, business_id) REFERENCES inventory_movements (id, business_id),
            CONSTRAINT fk_sales_allocations_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE payment_methods (
            name VARCHAR(80) NOT NULL,
            account_id UUID NOT NULL,
            active BOOLEAN NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_payment_methods PRIMARY KEY (id),
            CONSTRAINT uq_payment_methods_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_payment_methods_business_id_name UNIQUE (business_id, name),
            CONSTRAINT fk_payment_methods_account_id_accounts FOREIGN KEY(account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_payment_methods_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE payments (
            method_id UUID NOT NULL,
            journal_id UUID NOT NULL,
            accounting_date DATE NOT NULL,
            amount NUMERIC(20, 2) NOT NULL,
            reference VARCHAR(100) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_payments PRIMARY KEY (id),
            CONSTRAINT uq_payments_business_id_id UNIQUE (business_id, id),
            CONSTRAINT fk_payments_method_id_payment_methods FOREIGN KEY(method_id, business_id) REFERENCES payment_methods (id, business_id),
            CONSTRAINT fk_payments_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_payments_amount CHECK (amount > 0),
            CONSTRAINT fk_payments_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE payment_allocations (
            payment_id UUID NOT NULL,
            sale_id UUID,
            supplier_invoice_id UUID,
            amount NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_payment_allocations PRIMARY KEY (id),
            CONSTRAINT uq_payment_allocations_business_id_payment_id UNIQUE (business_id, payment_id),
            CONSTRAINT fk_payment_allocations_payment_id_payments FOREIGN KEY(payment_id, business_id) REFERENCES payments (id, business_id),
            CONSTRAINT fk_payment_allocations_sale_id_sales_invoices FOREIGN KEY(sale_id, business_id) REFERENCES sales_invoices (id, business_id),
            CONSTRAINT fk_payment_allocations_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id, business_id) REFERENCES supplier_invoices (id, business_id),
            CONSTRAINT ck_payment_allocations_one_invoice CHECK ((sale_id IS NULL) <> (supplier_invoice_id IS NULL)),
            CONSTRAINT ck_payment_allocations_amount CHECK (amount > 0),
            CONSTRAINT fk_payment_allocations_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("CREATE INDEX ix_payment_allocation_sale ON payment_allocations (business_id, sale_id)")
    op.execute("CREATE INDEX ix_payment_allocation_supplier ON payment_allocations (business_id, supplier_invoice_id)")
    op.execute("""
        CREATE TABLE sales_returns (
            invoice_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            reason VARCHAR(500) NOT NULL,
            cancellation BOOLEAN NOT NULL,
            journal_id UUID,
            refund_payment_id UUID,
            refund_journal_id UUID,
            refunded NUMERIC(20, 2) NOT NULL,
            subtotal NUMERIC(20, 2) NOT NULL,
            tax NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_sales_returns PRIMARY KEY (id),
            CONSTRAINT uq_sales_returns_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_sales_returns_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT fk_sales_returns_invoice_id_sales_invoices FOREIGN KEY(invoice_id, business_id) REFERENCES sales_invoices (id, business_id),
            CONSTRAINT fk_sales_returns_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_sales_returns_refund_payment_id_payments FOREIGN KEY(refund_payment_id, business_id) REFERENCES payments (id, business_id),
            CONSTRAINT fk_sales_returns_refund_journal_id_journal_entries FOREIGN KEY(refund_journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_sales_returns_refund CHECK (refunded >= 0 AND (refunded = 0 OR refund_payment_id IS NOT NULL)),
            CONSTRAINT fk_sales_returns_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("CREATE INDEX ix_sales_return_invoice ON sales_returns (business_id, invoice_id)")
    op.execute("""
        CREATE TABLE sales_return_lines (
            return_id UUID NOT NULL,
            allocation_id UUID NOT NULL,
            transaction_id UUID,
            disposition VARCHAR(12) NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            subtotal NUMERIC(20, 2) NOT NULL,
            tax NUMERIC(20, 2) NOT NULL,
            cost NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_sales_return_lines PRIMARY KEY (id),
            CONSTRAINT uq_sales_return_lines_business_id_return_id_allocation_id UNIQUE (business_id, return_id, allocation_id),
            CONSTRAINT fk_sales_return_lines_return_id_sales_returns FOREIGN KEY(return_id, business_id) REFERENCES sales_returns (id, business_id),
            CONSTRAINT fk_sales_return_lines_allocation_id_sales_allocations FOREIGN KEY(allocation_id, business_id) REFERENCES sales_allocations (id, business_id),
            CONSTRAINT fk_sales_return_lines_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT ck_sales_return_lines_amounts CHECK (quantity > 0 AND subtotal >= 0 AND tax >= 0 AND cost >= 0),
            CONSTRAINT ck_sales_return_lines_disposition CHECK (disposition IN ('resalable', 'damaged', 'quarantined')),
            CONSTRAINT fk_sales_return_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)


def downgrade():
    op.drop_table("sales_return_lines")
    op.drop_table("sales_returns")
    op.drop_table("payment_allocations")
    op.drop_table("payments")
    op.drop_table("payment_methods")
    op.drop_table("sales_allocations")
    op.drop_table("sales_invoice_lines")
    op.drop_table("sales_invoices")
    op.drop_table("sales_policies")
