"""Purchase orders, receipts, matched supplier invoices, and account mappings."""
from alembic import op

revision = "0006_purchasing"
down_revision = "0005_inventory"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE purchase_orders (
            reference VARCHAR(100) NOT NULL,
            supplier_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            status VARCHAR(12) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_purchase_orders PRIMARY KEY (id),
            CONSTRAINT uq_purchase_orders_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_purchase_orders_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT fk_purchase_orders_supplier_id_parties FOREIGN KEY(supplier_id, business_id) REFERENCES parties (id, business_id),
            CONSTRAINT fk_purchase_orders_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT ck_purchase_orders_status CHECK (status IN ('draft', 'approved')),
            CONSTRAINT fk_purchase_orders_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE purchase_order_lines (
            order_id UUID NOT NULL,
            position INTEGER NOT NULL,
            product_id UUID NOT NULL,
            unit_id UUID NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            base_quantity NUMERIC(20, 6) NOT NULL,
            unit_cost NUMERIC(20, 6) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_purchase_order_lines PRIMARY KEY (id),
            CONSTRAINT uq_purchase_order_lines_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_purchase_order_lines_business_id_order_id_position UNIQUE (business_id, order_id, position),
            CONSTRAINT fk_purchase_order_lines_order_id_purchase_orders FOREIGN KEY(order_id, business_id) REFERENCES purchase_orders (id, business_id),
            CONSTRAINT fk_purchase_order_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_purchase_order_lines_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id),
            CONSTRAINT ck_purchase_order_lines_valid_amounts CHECK (quantity > 0 AND base_quantity > 0 AND unit_cost >= 0),
            CONSTRAINT fk_purchase_order_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE goods_receipts (
            order_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            transaction_id UUID NOT NULL,
            clearing_account_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_goods_receipts PRIMARY KEY (id),
            CONSTRAINT uq_goods_receipts_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_goods_receipts_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT uq_goods_receipts_business_id_transaction_id UNIQUE (business_id, transaction_id),
            CONSTRAINT fk_goods_receipts_order_id_purchase_orders FOREIGN KEY(order_id, business_id) REFERENCES purchase_orders (id, business_id),
            CONSTRAINT fk_goods_receipts_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT fk_goods_receipts_clearing_account_id_accounts FOREIGN KEY(clearing_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_goods_receipts_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE goods_receipt_lines (
            receipt_id UUID NOT NULL,
            order_line_id UUID NOT NULL,
            movement_id UUID NOT NULL,
            position INTEGER NOT NULL,
            product_id UUID NOT NULL,
            batch_id UUID,
            base_quantity NUMERIC(20, 6) NOT NULL,
            value NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_goods_receipt_lines PRIMARY KEY (id),
            CONSTRAINT uq_goods_receipt_lines_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_goods_receipt_lines_business_id_movement_id UNIQUE (business_id, movement_id),
            CONSTRAINT uq_goods_receipt_lines_business_id_receipt_id_position UNIQUE (business_id, receipt_id, position),
            CONSTRAINT fk_goods_receipt_lines_receipt_id_goods_receipts FOREIGN KEY(receipt_id, business_id) REFERENCES goods_receipts (id, business_id),
            CONSTRAINT fk_goods_receipt_lines_order_line_id_purchase_order_lines FOREIGN KEY(order_line_id, business_id) REFERENCES purchase_order_lines (id, business_id),
            CONSTRAINT fk_goods_receipt_lines_movement_id_inventory_movements FOREIGN KEY(movement_id, business_id) REFERENCES inventory_movements (id, business_id),
            CONSTRAINT fk_goods_receipt_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_goods_receipt_lines_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
            CONSTRAINT ck_goods_receipt_lines_valid_amounts CHECK (base_quantity > 0 AND value >= 0),
            CONSTRAINT fk_goods_receipt_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE supplier_invoices (
            supplier_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            due_date DATE NOT NULL,
            total NUMERIC(20, 2) NOT NULL,
            posted BOOLEAN NOT NULL,
            journal_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_supplier_invoices PRIMARY KEY (id),
            CONSTRAINT uq_supplier_invoices_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_supplier_invoices_business_id_supplier_id_reference UNIQUE (business_id, supplier_id, reference),
            CONSTRAINT fk_supplier_invoices_supplier_id_parties FOREIGN KEY(supplier_id, business_id) REFERENCES parties (id, business_id),
            CONSTRAINT fk_supplier_invoices_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_supplier_invoices_valid_amounts CHECK (total >= 0 AND due_date >= accounting_date),
            CONSTRAINT fk_supplier_invoices_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE supplier_invoice_lines (
            invoice_id UUID NOT NULL,
            position INTEGER NOT NULL,
            receipt_line_id UUID NOT NULL,
            base_quantity NUMERIC(20, 6) NOT NULL,
            value NUMERIC(20, 2),
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_supplier_invoice_lines PRIMARY KEY (id),
            CONSTRAINT uq_supplier_invoice_lines_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_supplier_invoice_lines_business_id_invoice_id_receip_c83f UNIQUE (business_id, invoice_id, receipt_line_id),
            CONSTRAINT fk_supplier_invoice_lines_invoice_id_supplier_invoices FOREIGN KEY(invoice_id, business_id) REFERENCES supplier_invoices (id, business_id),
            CONSTRAINT fk_supplier_invoice_lines_receipt_line_id_goods_receipt_lines FOREIGN KEY(receipt_line_id, business_id) REFERENCES goods_receipt_lines (id, business_id),
            CONSTRAINT ck_supplier_invoice_lines_valid_amounts CHECK (base_quantity > 0 AND (value IS NULL OR value >= 0)),
            CONSTRAINT fk_supplier_invoice_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE receipt_invoice_matches (
            invoice_line_id UUID NOT NULL,
            receipt_line_id UUID NOT NULL,
            base_quantity NUMERIC(20, 6) NOT NULL,
            value NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_receipt_invoice_matches PRIMARY KEY (id),
            CONSTRAINT uq_receipt_invoice_matches_business_id_invoice_line_id UNIQUE (business_id, invoice_line_id),
            CONSTRAINT fk_receipt_invoice_matches_invoice_line_id_supplier_inv_a2eb FOREIGN KEY(invoice_line_id, business_id) REFERENCES supplier_invoice_lines (id, business_id),
            CONSTRAINT fk_receipt_invoice_matches_receipt_line_id_goods_receipt_lines FOREIGN KEY(receipt_line_id, business_id) REFERENCES goods_receipt_lines (id, business_id),
            CONSTRAINT ck_receipt_invoice_matches_valid_amounts CHECK (base_quantity > 0 AND value >= 0),
            CONSTRAINT fk_receipt_invoice_matches_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE purchase_policies (
            business_id UUID NOT NULL,
            clearing_account_id UUID NOT NULL,
            payable_account_id UUID NOT NULL,
            CONSTRAINT pk_purchase_policies PRIMARY KEY (business_id),
            CONSTRAINT fk_purchase_policies_clearing_account_id_accounts FOREIGN KEY(clearing_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_purchase_policies_payable_account_id_accounts FOREIGN KEY(payable_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT ck_purchase_policies_distinct_accounts CHECK (clearing_account_id <> payable_account_id),
            CONSTRAINT fk_purchase_policies_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)


def downgrade():
    op.drop_table("purchase_policies")
    op.drop_table("receipt_invoice_matches")
    op.drop_table("supplier_invoice_lines")
    op.drop_table("supplier_invoices")
    op.drop_table("goods_receipt_lines")
    op.drop_table("goods_receipts")
    op.drop_table("purchase_order_lines")
    op.drop_table("purchase_orders")
