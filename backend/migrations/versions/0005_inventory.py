"""Inventory ledger, balances, purchasing batches and workflows."""
from alembic import op

revision = "0005_inventory"
down_revision = "0004_master_data"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE inventory_policies (
            business_id UUID NOT NULL,
            asset_account_id UUID NOT NULL,
            opening_account_id UUID NOT NULL,
            adjustment_account_id UUID NOT NULL,
            allocation VARCHAR(4) NOT NULL,
            CONSTRAINT pk_inventory_policies PRIMARY KEY (business_id),
            CONSTRAINT fk_inventory_policies_asset_account_id_accounts FOREIGN KEY(asset_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_inventory_policies_opening_account_id_accounts FOREIGN KEY(opening_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_inventory_policies_adjustment_account_id_accounts FOREIGN KEY(adjustment_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT ck_inventory_policies_allocation CHECK (allocation IN ('FIFO', 'FEFO')),
            CONSTRAINT ck_inventory_policies_distinct_asset CHECK (asset_account_id <> opening_account_id AND asset_account_id <> adjustment_account_id),
            CONSTRAINT fk_inventory_policies_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE batches (
            product_id UUID NOT NULL,
            code VARCHAR(80) NOT NULL,
            received_date DATE NOT NULL,
            expiry_date DATE,
            status VARCHAR(12) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_batches PRIMARY KEY (id),
            CONSTRAINT fk_batches_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT uq_batches_business_id_product_id_id UNIQUE (business_id, product_id, id),
            CONSTRAINT uq_batches_business_id_product_id_code UNIQUE (business_id, product_id, code),
            CONSTRAINT ck_batches_status CHECK (status IN ('eligible','quarantined','rejected')),
            CONSTRAINT ck_batches_expiry CHECK (expiry_date >= received_date),
            CONSTRAINT fk_batches_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE stock_balances (
            on_hand NUMERIC(20, 6) NOT NULL,
            reserved NUMERIC(20, 6) NOT NULL,
            value NUMERIC(20, 2) NOT NULL,
            product_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            batch_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_stock_balances PRIMARY KEY (id),
            CONSTRAINT fk_stock_balances_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_stock_balances_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT fk_stock_balances_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
            CONSTRAINT uq_stock_balances_business_id_product_id_warehouse_id_batch_id UNIQUE NULLS NOT DISTINCT (business_id, product_id, warehouse_id, batch_id),
            CONSTRAINT ck_stock_balances_nonnegative CHECK (on_hand >= reserved AND reserved >= 0 AND value >= 0),
            CONSTRAINT ck_stock_balances_depleted_value CHECK (on_hand > 0 OR value = 0),
            CONSTRAINT fk_stock_balances_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE inventory_transactions (
            kind VARCHAR(24) NOT NULL,
            reference VARCHAR(100) NOT NULL,
            reason VARCHAR(500) NOT NULL,
            accounting_date DATE NOT NULL,
            actor_id UUID NOT NULL,
            journal_id UUID,
            original_movement_id UUID,
            reverses_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_inventory_transactions PRIMARY KEY (id),
            CONSTRAINT uq_inventory_transactions_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_inventory_transactions_business_id_kind_reference UNIQUE (business_id, kind, reference),
            CONSTRAINT uq_inventory_transactions_business_id_reverses_id UNIQUE (business_id, reverses_id),
            CONSTRAINT fk_inventory_transactions_actor_id_users FOREIGN KEY(actor_id, business_id) REFERENCES users (id, business_id),
            CONSTRAINT fk_inventory_transactions_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_inventory_transactions_reverses_id_inventory_transactions FOREIGN KEY(reverses_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT fk_inventory_transactions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_inventory_transaction_date ON inventory_transactions (business_id, accounting_date)
    """)
    op.execute("""
        CREATE TABLE inventory_movements (
            transaction_id UUID NOT NULL,
            unit_id UUID NOT NULL,
            original_quantity NUMERIC(20, 6) NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            value NUMERIC(20, 2) NOT NULL,
            product_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            batch_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_inventory_movements PRIMARY KEY (id),
            CONSTRAINT fk_inventory_movements_business_id_inventory_transactions FOREIGN KEY(business_id, transaction_id) REFERENCES inventory_transactions (business_id, id) DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT uq_inventory_movements_business_id_id UNIQUE (business_id, id),
            CONSTRAINT fk_inventory_movements_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_inventory_movements_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT fk_inventory_movements_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id),
            CONSTRAINT fk_inventory_movements_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
            CONSTRAINT ck_inventory_movements_signed_amounts CHECK (quantity <> 0 AND quantity * original_quantity > 0 AND quantity * value >= 0),
            CONSTRAINT fk_inventory_movements_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_inventory_movement_stock ON inventory_movements (business_id, product_id, warehouse_id, batch_id)
    """)
    op.execute("""
        CREATE INDEX ix_inventory_movement_transaction ON inventory_movements (transaction_id)
    """)
    op.execute("""
        CREATE TABLE stock_reservations (
            reference VARCHAR(100) NOT NULL,
            allocations JSON NOT NULL,
            status VARCHAR(12) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_stock_reservations PRIMARY KEY (id),
            CONSTRAINT uq_stock_reservations_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT ck_stock_reservations_status CHECK (status IN ('active','released','consumed')),
            CONSTRAINT fk_stock_reservations_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE stock_transfers (
        	source_warehouse_id UUID NOT NULL,
        	destination_warehouse_id UUID NOT NULL,
        	reference VARCHAR(100) NOT NULL,
        	reason VARCHAR(500) NOT NULL,
        	accounting_date DATE NOT NULL,
        	transaction_id UUID,
        	business_id UUID NOT NULL,
        	id UUID NOT NULL,
        	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        	CONSTRAINT pk_stock_transfers PRIMARY KEY (id),
        	CONSTRAINT uq_stock_transfers_business_id_reference UNIQUE (business_id, reference),
        	CONSTRAINT uq_stock_transfers_business_id_id UNIQUE (business_id, id),
        	CONSTRAINT fk_stock_transfers_source_warehouse_id_warehouses FOREIGN KEY(source_warehouse_id, business_id) REFERENCES warehouses (id, business_id),
        	CONSTRAINT fk_stock_transfers_destination_warehouse_id_warehouses FOREIGN KEY(destination_warehouse_id, business_id) REFERENCES warehouses (id, business_id),
        	CONSTRAINT fk_stock_transfers_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
        	CONSTRAINT ck_stock_transfers_distinct_warehouses CHECK (source_warehouse_id <> destination_warehouse_id),
        	CONSTRAINT fk_stock_transfers_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE stock_counts (
        	warehouse_id UUID NOT NULL,
        	reference VARCHAR(100) NOT NULL,
        	reason VARCHAR(500) NOT NULL,
        	accounting_date DATE NOT NULL,
        	transaction_id UUID,
        	business_id UUID NOT NULL,
        	id UUID NOT NULL,
        	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        	CONSTRAINT pk_stock_counts PRIMARY KEY (id),
        	CONSTRAINT uq_stock_counts_business_id_reference UNIQUE (business_id, reference),
        	CONSTRAINT uq_stock_counts_business_id_id UNIQUE (business_id, id),
        	CONSTRAINT fk_stock_counts_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
        	CONSTRAINT fk_stock_counts_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
        	CONSTRAINT fk_stock_counts_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE stock_transfer_lines (
        	transfer_id UUID NOT NULL,
        	unit_id UUID NOT NULL,
        	quantity NUMERIC(20, 6) NOT NULL,
        	position INTEGER NOT NULL,
        	product_id UUID NOT NULL,
        	batch_id UUID,
        	business_id UUID NOT NULL,
        	id UUID NOT NULL,
        	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        	CONSTRAINT pk_stock_transfer_lines PRIMARY KEY (id),
        	CONSTRAINT fk_stock_transfer_lines_transfer_id_stock_transfers FOREIGN KEY(transfer_id, business_id) REFERENCES stock_transfers (id, business_id),
        	CONSTRAINT fk_stock_transfer_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
        	CONSTRAINT fk_stock_transfer_lines_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id),
        	CONSTRAINT fk_stock_transfer_lines_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
        	CONSTRAINT uq_stock_transfer_lines_transfer_id_position UNIQUE (transfer_id, position),
        	CONSTRAINT ck_stock_transfer_lines_positive_quantity CHECK (quantity > 0),
        	CONSTRAINT fk_stock_transfer_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE stock_count_lines (
        	count_id UUID NOT NULL,
        	counted NUMERIC(20, 6) NOT NULL,
        	expected_at_cutoff NUMERIC(20, 6) NOT NULL,
        	expected_value NUMERIC(20, 2) NOT NULL,
        	unit_cost NUMERIC(20, 6),
        	position INTEGER NOT NULL,
        	product_id UUID NOT NULL,
        	batch_id UUID,
        	business_id UUID NOT NULL,
        	id UUID NOT NULL,
        	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        	CONSTRAINT pk_stock_count_lines PRIMARY KEY (id),
        	CONSTRAINT fk_stock_count_lines_count_id_stock_counts FOREIGN KEY(count_id, business_id) REFERENCES stock_counts (id, business_id),
        	CONSTRAINT fk_stock_count_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
        	CONSTRAINT fk_stock_count_lines_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
        	CONSTRAINT uq_stock_count_lines_count_id_position UNIQUE (count_id, position),
        	CONSTRAINT uq_stock_count_lines_count_id_product_id_batch_id UNIQUE NULLS NOT DISTINCT (count_id, product_id, batch_id),
        	CONSTRAINT ck_stock_count_lines_amounts CHECK (counted >= 0 AND expected_at_cutoff >= 0 AND expected_value >= 0 AND (unit_cost IS NULL OR unit_cost >= 0)),
        	CONSTRAINT fk_stock_count_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE alert_rules (
            threshold NUMERIC(20, 6) NOT NULL,
            product_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            batch_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_alert_rules PRIMARY KEY (id),
            CONSTRAINT uq_alert_rules_business_id_product_id_warehouse_id UNIQUE (business_id, product_id, warehouse_id),
            CONSTRAINT fk_alert_rules_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_alert_rules_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT ck_alert_rules_threshold CHECK (batch_id IS NULL AND threshold >= 0),
            CONSTRAINT fk_alert_rules_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE alert_events (
            product_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            available NUMERIC(20, 6) NOT NULL,
            threshold NUMERIC(20, 6) NOT NULL,
            active BOOLEAN NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_alert_events PRIMARY KEY (id),
            CONSTRAINT fk_alert_events_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_alert_events_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT fk_alert_events_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_active_inventory_alert ON alert_events (business_id, product_id, warehouse_id) WHERE active
    """)
    op.execute("""
        ALTER TABLE inventory_transactions ADD CONSTRAINT fk_inventory_original_movement FOREIGN KEY(business_id, original_movement_id) REFERENCES inventory_movements (business_id, id)
    """)
    op.execute("CREATE VIEW batch_stock_balances AS SELECT * FROM stock_balances WHERE batch_id IS NOT NULL")
    op.execute("""
        CREATE FUNCTION prevent_inventory_rewrite() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Inventory ledger is immutable' USING ERRCODE = '23514';
        END $$;
    """)
    for table in ("inventory_transactions", "inventory_movements"):
        op.execute(f"""
            CREATE TRIGGER immutable_inventory BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION prevent_inventory_rewrite()
        """)


def downgrade():
    op.execute("DROP VIEW batch_stock_balances")
    op.drop_constraint("fk_inventory_original_movement", "inventory_transactions", type_="foreignkey")
    for table in (
        "alert_events", "alert_rules", "stock_count_lines", "stock_transfer_lines",
        "stock_counts", "stock_transfers", "stock_reservations",
        "inventory_movements", "inventory_transactions", "stock_balances", "batches", "inventory_policies",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION prevent_inventory_rewrite()")
