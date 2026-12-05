"""Manufacturing recipes, scheduling, controlled output and WIP postings."""
from alembic import op

revision = "0013_manufacturing"
down_revision = "0012_commercial_notes_freight"
branch_labels = None
depends_on = None


COMMERCE = """
      rp.permission_code = 'accounting:post'
      OR (NEW.source_type = 'inventory' AND NEW.event = 'sale_issue'
          AND rp.permission_code IN ('sales:post', 'pos:post'))
      OR (NEW.source_type = 'inventory' AND NEW.event = 'sale_return'
          AND rp.permission_code IN ('sales:reverse', 'returns_adjustments:post'))
      OR (NEW.source_type = 'inventory' AND NEW.event = 'purchase_return'
          AND rp.permission_code = 'returns_adjustments:post')
      OR (NEW.event = 'post' AND (
          (NEW.source_type = 'sales_invoice' AND rp.permission_code IN ('sales:post', 'pos:post'))
          OR (NEW.source_type = 'sale_payment' AND rp.permission_code IN ('sales:post', 'pos:post', 'cash_bank:post'))
          OR (NEW.source_type = 'supplier_payment' AND rp.permission_code IN ('purchases:post', 'cash_bank:post'))
          OR (NEW.source_type = 'sales_return'
              AND rp.permission_code IN ('sales:reverse', 'returns_adjustments:post'))
          OR (NEW.source_type = 'purchase_return' AND rp.permission_code = 'returns_adjustments:post')
          OR (NEW.source_type IN ('sales_refund', 'supplier_reimbursement')
              AND rp.permission_code = 'returns_adjustments:reverse')
      ))
"""
PRODUCTION = """
      OR (NEW.source_type = 'inventory' AND NEW.event IN ('production_consume','production_finish')
          AND rp.permission_code = 'manufacturing:post')
      OR (NEW.event = 'post' AND NEW.source_type IN ('production_reject','production_close')
          AND rp.permission_code = 'manufacturing:post')
      OR (NEW.event = 'post' AND NEW.source_type = 'production_absorption'
          AND rp.permission_code = 'production_costing:post')
"""


def replace_guard(permission_condition):
    op.execute(f"""CREATE OR REPLACE FUNCTION erp_posting_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE base_currency text; actor_active boolean;
    BEGIN
      SELECT currency INTO base_currency FROM business_settings WHERE business_id=NEW.business_id FOR UPDATE;
      IF base_currency IS NULL OR base_currency <> NEW.currency THEN
        RAISE EXCEPTION 'Invalid posting currency' USING ERRCODE='23514';
      END IF;
      SELECT u.active AND b.active INTO actor_active FROM users u JOIN businesses b ON b.id=u.business_id
        WHERE u.id=NEW.actor_id AND u.business_id=NEW.business_id FOR SHARE OF u,b;
      IF actor_active IS DISTINCT FROM TRUE OR NOT EXISTS (
        SELECT 1 FROM user_roles ur JOIN role_permissions rp ON rp.role_id=ur.role_id
        WHERE ur.user_id=NEW.actor_id AND ur.business_id=NEW.business_id AND ({permission_condition})
      ) THEN RAISE EXCEPTION 'Posting actor is not authorized' USING ERRCODE='23514'; END IF;
      NEW.transaction_id := txid_current();
      RETURN NEW;
    END $$""")


def upgrade():
    op.execute("""
        ALTER TABLE inventory_policies
          ADD COLUMN raw_material_account_id UUID,
          ADD COLUMN finished_goods_account_id UUID,
          ADD CONSTRAINT fk_inventory_policies_raw_material_account_id_accounts
            FOREIGN KEY (raw_material_account_id, business_id) REFERENCES accounts (id, business_id),
          ADD CONSTRAINT fk_inventory_policies_finished_goods_account_id_accounts
            FOREIGN KEY (finished_goods_account_id, business_id) REFERENCES accounts (id, business_id)
    """)
    op.execute("ALTER TABLE stock_reservations ADD CONSTRAINT uq_stock_reservations_business_id_id UNIQUE (business_id, id)")
    op.execute("""
        CREATE TABLE manufacturing_policies (
            business_id UUID NOT NULL,
            wip_account_id UUID NOT NULL,
            loss_account_id UUID NOT NULL,
            scrap_account_id UUID,
            CONSTRAINT pk_manufacturing_policies PRIMARY KEY (business_id),
            CONSTRAINT fk_manufacturing_policies_wip_account_id_accounts FOREIGN KEY(wip_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_manufacturing_policies_loss_account_id_accounts FOREIGN KEY(loss_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_manufacturing_policies_scrap_account_id_accounts FOREIGN KEY(scrap_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_manufacturing_policies_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bills_of_materials (
            code VARCHAR(60) NOT NULL,
            name VARCHAR(160) NOT NULL,
            product_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bills_of_materials PRIMARY KEY (id),
            CONSTRAINT uq_bills_of_materials_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_bills_of_materials_business_id_code UNIQUE (business_id, code),
            CONSTRAINT fk_bills_of_materials_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_bills_of_materials_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bom_versions (
            bom_id UUID NOT NULL,
            version INTEGER NOT NULL,
            yield_quantity NUMERIC(20, 6) NOT NULL,
            approved BOOLEAN NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bom_versions PRIMARY KEY (id),
            CONSTRAINT uq_bom_versions_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_bom_versions_business_id_bom_id_version UNIQUE (business_id, bom_id, version),
            CONSTRAINT fk_bom_versions_bom_id_bills_of_materials FOREIGN KEY(bom_id, business_id) REFERENCES bills_of_materials (id, business_id),
            CONSTRAINT ck_bom_versions_yield_and_version CHECK (yield_quantity > 0 AND version > 0),
            CONSTRAINT fk_bom_versions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE bom_lines (
            version_id UUID NOT NULL,
            position INTEGER NOT NULL,
            product_id UUID NOT NULL,
            unit_id UUID NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            base_quantity NUMERIC(20, 6) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_bom_lines PRIMARY KEY (id),
            CONSTRAINT uq_bom_lines_business_id_version_id_product_id UNIQUE (business_id, version_id, product_id),
            CONSTRAINT fk_bom_lines_version_id_bom_versions FOREIGN KEY(version_id, business_id) REFERENCES bom_versions (id, business_id),
            CONSTRAINT fk_bom_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_bom_lines_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id),
            CONSTRAINT ck_bom_lines_quantity CHECK (quantity > 0 AND base_quantity > 0),
            CONSTRAINT fk_bom_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE production_schedules (
            code VARCHAR(60) NOT NULL,
            name VARCHAR(160) NOT NULL,
            bom_version_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            timezone VARCHAR(80) NOT NULL,
            starts_on DATE NOT NULL,
            ends_on DATE NOT NULL,
            weekdays JSON NOT NULL,
            enabled BOOLEAN NOT NULL,
            actor_id UUID NOT NULL,
            generated_through DATE,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_production_schedules PRIMARY KEY (id),
            CONSTRAINT uq_production_schedules_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_production_schedules_business_id_code UNIQUE (business_id, code),
            CONSTRAINT fk_production_schedules_bom_version_id_bom_versions FOREIGN KEY(bom_version_id, business_id) REFERENCES bom_versions (id, business_id),
            CONSTRAINT fk_production_schedules_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT fk_production_schedules_actor_id_users FOREIGN KEY(actor_id, business_id) REFERENCES users (id, business_id),
            CONSTRAINT ck_production_schedules_range CHECK (ends_on >= starts_on AND quantity > 0),
            CONSTRAINT fk_production_schedules_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE production_schedule_exceptions (
            schedule_id UUID NOT NULL,
            day DATE NOT NULL,
            action VARCHAR(8) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_production_schedule_exceptions PRIMARY KEY (id),
            CONSTRAINT uq_production_schedule_exceptions_business_id_schedule_id_day UNIQUE (business_id, schedule_id, day),
            CONSTRAINT fk_production_schedule_exceptions_schedule_id_productio_2022 FOREIGN KEY(schedule_id, business_id) REFERENCES production_schedules (id, business_id),
            CONSTRAINT ck_production_schedule_exceptions_action CHECK (action IN ('skip','run')),
            CONSTRAINT fk_production_schedule_exceptions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE manufacturing_orders (
            reference VARCHAR(100) NOT NULL,
            bom_version_id UUID NOT NULL,
            product_id UUID NOT NULL,
            warehouse_id UUID NOT NULL,
            planned_date DATE NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            status VARCHAR(12) NOT NULL,
            schedule_id UUID,
            occurrence_date DATE,
            wip_account_id UUID,
            loss_account_id UUID,
            scrap_account_id UUID,
            closed_on DATE,
            closing_loss NUMERIC(20, 2) NOT NULL,
            closing_journal_id UUID,
            closing_reason VARCHAR(500),
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_manufacturing_orders PRIMARY KEY (id),
            CONSTRAINT uq_manufacturing_orders_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_manufacturing_orders_business_id_reference UNIQUE (business_id, reference),
            CONSTRAINT uq_manufacturing_orders_business_id_schedule_id_occurrence_date UNIQUE (business_id, schedule_id, occurrence_date),
            CONSTRAINT fk_manufacturing_orders_bom_version_id_bom_versions FOREIGN KEY(bom_version_id, business_id) REFERENCES bom_versions (id, business_id),
            CONSTRAINT fk_manufacturing_orders_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_manufacturing_orders_warehouse_id_warehouses FOREIGN KEY(warehouse_id, business_id) REFERENCES warehouses (id, business_id),
            CONSTRAINT fk_manufacturing_orders_schedule_id_production_schedules FOREIGN KEY(schedule_id, business_id) REFERENCES production_schedules (id, business_id),
            CONSTRAINT fk_manufacturing_orders_wip_account_id_accounts FOREIGN KEY(wip_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_manufacturing_orders_loss_account_id_accounts FOREIGN KEY(loss_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_manufacturing_orders_scrap_account_id_accounts FOREIGN KEY(scrap_account_id, business_id) REFERENCES accounts (id, business_id),
            CONSTRAINT fk_manufacturing_orders_closing_journal_id_journal_entries FOREIGN KEY(closing_journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_manufacturing_orders_state CHECK (quantity > 0 AND closing_loss >= 0 AND status IN ('draft','released','completed','cancelled')),
            CONSTRAINT fk_manufacturing_orders_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE manufacturing_order_lines (
            order_id UUID NOT NULL,
            position INTEGER NOT NULL,
            product_id UUID NOT NULL,
            unit_id UUID NOT NULL,
            planned_quantity NUMERIC(20, 6) NOT NULL,
            reservation_id UUID NOT NULL,
            planned_cost NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_manufacturing_order_lines PRIMARY KEY (id),
            CONSTRAINT uq_manufacturing_order_lines_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_manufacturing_order_lines_business_id_order_id_product_id UNIQUE (business_id, order_id, product_id),
            CONSTRAINT fk_manufacturing_order_lines_order_id_manufacturing_orders FOREIGN KEY(order_id, business_id) REFERENCES manufacturing_orders (id, business_id),
            CONSTRAINT fk_manufacturing_order_lines_product_id_products FOREIGN KEY(product_id, business_id) REFERENCES products (id, business_id),
            CONSTRAINT fk_manufacturing_order_lines_unit_id_units FOREIGN KEY(unit_id, business_id) REFERENCES units (id, business_id),
            CONSTRAINT fk_manufacturing_order_lines_reservation_id_stock_reservations FOREIGN KEY(reservation_id, business_id) REFERENCES stock_reservations (id, business_id),
            CONSTRAINT ck_manufacturing_order_lines_amounts CHECK (planned_quantity > 0 AND planned_cost >= 0),
            CONSTRAINT fk_manufacturing_order_lines_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE material_consumptions (
            order_id UUID NOT NULL,
            material_id UUID NOT NULL,
            transaction_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            accounting_date DATE NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            cost NUMERIC(20, 2) NOT NULL,
            use VARCHAR(12) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_material_consumptions PRIMARY KEY (id),
            CONSTRAINT uq_material_consumptions_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_material_consumptions_business_id_order_id_reference UNIQUE (business_id, order_id, reference),
            CONSTRAINT fk_material_consumptions_order_id_manufacturing_orders FOREIGN KEY(order_id, business_id) REFERENCES manufacturing_orders (id, business_id),
            CONSTRAINT fk_material_consumptions_material_id_manufacturing_order_lines FOREIGN KEY(material_id, business_id) REFERENCES manufacturing_order_lines (id, business_id),
            CONSTRAINT fk_material_consumptions_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT ck_material_consumptions_consumption CHECK (quantity > 0 AND cost >= 0 AND use IN ('production','normal_waste','abnormal_loss')),
            CONSTRAINT fk_material_consumptions_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE production_outputs (
            order_id UUID NOT NULL,
            product_id UUID NOT NULL,
            batch_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            produced_on DATE NOT NULL,
            quantity NUMERIC(20, 6) NOT NULL,
            initial_kind VARCHAR(12) NOT NULL,
            disposition VARCHAR(12),
            finalized_on DATE,
            cost NUMERIC(20, 2) NOT NULL,
            transaction_id UUID,
            journal_id UUID,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_production_outputs PRIMARY KEY (id),
            CONSTRAINT uq_production_outputs_business_id_id UNIQUE (business_id, id),
            CONSTRAINT uq_production_outputs_business_id_order_id_reference UNIQUE (business_id, order_id, reference),
            CONSTRAINT uq_production_outputs_business_id_batch_id UNIQUE (business_id, batch_id),
            CONSTRAINT fk_production_outputs_order_id_manufacturing_orders FOREIGN KEY(order_id, business_id) REFERENCES manufacturing_orders (id, business_id),
            CONSTRAINT fk_production_outputs_transaction_id_inventory_transactions FOREIGN KEY(transaction_id, business_id) REFERENCES inventory_transactions (id, business_id),
            CONSTRAINT fk_production_outputs_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT fk_production_outputs_business_id_batches FOREIGN KEY(business_id, product_id, batch_id) REFERENCES batches (business_id, product_id, id),
            CONSTRAINT ck_production_outputs_output CHECK (quantity > 0 AND cost >= 0 AND initial_kind IN ('finished','rejected','rework','scrap')),
            CONSTRAINT ck_production_outputs_disposition CHECK (disposition IN ('pass','quarantine','reject','rework','scrap')),
            CONSTRAINT fk_production_outputs_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE quality_checks (
            output_id UUID NOT NULL,
            accounting_date DATE NOT NULL,
            disposition VARCHAR(12) NOT NULL,
            inspector_id UUID NOT NULL,
            checks JSON NOT NULL,
            notes VARCHAR(500) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_quality_checks PRIMARY KEY (id),
            CONSTRAINT fk_quality_checks_output_id_production_outputs FOREIGN KEY(output_id, business_id) REFERENCES production_outputs (id, business_id),
            CONSTRAINT fk_quality_checks_inspector_id_users FOREIGN KEY(inspector_id, business_id) REFERENCES users (id, business_id),
            CONSTRAINT ck_quality_checks_disposition CHECK (disposition IN ('pass','quarantine','reject','rework','scrap')),
            CONSTRAINT fk_quality_checks_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE production_costs (
            order_id UUID NOT NULL,
            source_line_id UUID NOT NULL,
            journal_id UUID NOT NULL,
            reference VARCHAR(100) NOT NULL,
            kind VARCHAR(10) NOT NULL,
            accounting_date DATE NOT NULL,
            amount NUMERIC(20, 2) NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_production_costs PRIMARY KEY (id),
            CONSTRAINT uq_production_costs_business_id_order_id_reference UNIQUE (business_id, order_id, reference),
            CONSTRAINT fk_production_costs_order_id_manufacturing_orders FOREIGN KEY(order_id, business_id) REFERENCES manufacturing_orders (id, business_id),
            CONSTRAINT fk_production_costs_source_line_id_journal_entry_lines FOREIGN KEY(source_line_id, business_id) REFERENCES journal_entry_lines (id, business_id),
            CONSTRAINT fk_production_costs_journal_id_journal_entries FOREIGN KEY(journal_id, business_id) REFERENCES journal_entries (id, business_id),
            CONSTRAINT ck_production_costs_amounts CHECK (amount > 0 AND kind IN ('labor','overhead')),
            CONSTRAINT fk_production_costs_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    op.execute("""
        CREATE TABLE batch_genealogy (
            output_id UUID NOT NULL,
            movement_id UUID NOT NULL,
            business_id UUID NOT NULL,
            id UUID NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT pk_batch_genealogy PRIMARY KEY (id),
            CONSTRAINT uq_batch_genealogy_business_id_output_id_movement_id UNIQUE (business_id, output_id, movement_id),
            CONSTRAINT fk_batch_genealogy_output_id_production_outputs FOREIGN KEY(output_id, business_id) REFERENCES production_outputs (id, business_id),
            CONSTRAINT fk_batch_genealogy_movement_id_inventory_movements FOREIGN KEY(movement_id, business_id) REFERENCES inventory_movements (id, business_id),
            CONSTRAINT fk_batch_genealogy_business_id_businesses FOREIGN KEY(business_id) REFERENCES businesses (id)
        )
    """)
    replace_guard(COMMERCE + PRODUCTION)


def downgrade():
    op.execute("""
      DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM manufacturing_orders WHERE status <> 'draft')
           OR EXISTS (SELECT 1 FROM production_schedules)
           OR EXISTS (SELECT 1 FROM inventory_policies WHERE raw_material_account_id IS NOT NULL OR finished_goods_account_id IS NOT NULL)
        THEN RAISE EXCEPTION 'Manufacturing activity must be retained'; END IF;
      END $$;
    """)
    replace_guard(COMMERCE)
    op.drop_table("batch_genealogy")
    op.drop_table("production_costs")
    op.drop_table("quality_checks")
    op.drop_table("production_outputs")
    op.drop_table("material_consumptions")
    op.drop_table("manufacturing_order_lines")
    op.drop_table("manufacturing_orders")
    op.drop_table("production_schedule_exceptions")
    op.drop_table("production_schedules")
    op.drop_table("bom_lines")
    op.drop_table("bom_versions")
    op.drop_table("bills_of_materials")
    op.drop_table("manufacturing_policies")
    op.execute("ALTER TABLE stock_reservations DROP CONSTRAINT uq_stock_reservations_business_id_id")
    op.execute("ALTER TABLE inventory_policies DROP COLUMN raw_material_account_id, DROP COLUMN finished_goods_account_id")
