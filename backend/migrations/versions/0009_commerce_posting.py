"""Authorize commerce-specific journals without granting general accounting access."""
from alembic import op

revision = "0009_commerce_posting"
down_revision = "0008_purchase_terms"
branch_labels = None
depends_on = None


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
    replace_guard("""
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
    """)


def downgrade():
    replace_guard("rp.permission_code = 'accounting:post'")
