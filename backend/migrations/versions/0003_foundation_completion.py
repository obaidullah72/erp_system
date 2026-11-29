"""Complete configuration and enforce posting integrity for every database entry point."""
from alembic import op
import sqlalchemy as sa

revision = '0003_foundation_completion'
down_revision = '0002_foundation_tables'
branch_labels = depends_on = None


def upgrade():
    for name in ('fiscal_year_start_month', 'fiscal_year_start_day'):
        op.add_column('business_settings', sa.Column(name, sa.Integer(), nullable=False, server_default='1'))
    for name, length in [('address', 1000), ('phone', 50), ('email', 254), ('tax_id', 100)]:
        op.add_column('business_settings', sa.Column(name, sa.String(length), nullable=False, server_default=''))
    op.create_check_constraint('fiscal_start', 'business_settings', 'fiscal_year_start_month BETWEEN 1 AND 12 AND fiscal_year_start_day BETWEEN 1 AND 31')
    op.execute('''CREATE FUNCTION erp_settings_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      PERFORM make_date(2001, NEW.fiscal_year_start_month, NEW.fiscal_year_start_day);
      IF NEW.currency <> OLD.currency AND EXISTS (SELECT 1 FROM journal_entries WHERE business_id=NEW.business_id) THEN
        RAISE EXCEPTION 'Base currency is locked after posting' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER settings_guard BEFORE INSERT OR UPDATE ON business_settings FOR EACH ROW EXECUTE FUNCTION erp_settings_guard()')
    # These checks apply to new entries only. Existing finalized history is never rewritten.
    op.execute('''CREATE FUNCTION erp_posting_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
        WHERE ur.user_id=NEW.actor_id AND ur.business_id=NEW.business_id AND rp.permission_code='accounting:post'
      ) THEN RAISE EXCEPTION 'Posting actor is not authorized' USING ERRCODE='23514'; END IF;
      NEW.transaction_id := txid_current();
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER posting_guard BEFORE INSERT ON journal_entries FOR EACH ROW EXECUTE FUNCTION erp_posting_guard()')
    op.execute('''CREATE FUNCTION erp_account_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE allowed boolean;
    BEGIN
      SELECT active INTO allowed FROM accounts WHERE id=NEW.account_id AND business_id=NEW.business_id FOR SHARE;
      IF allowed IS DISTINCT FROM TRUE THEN RAISE EXCEPTION 'Posting requires active account' USING ERRCODE='23514'; END IF;
      IF NEW.debit <> round(NEW.debit,2) OR NEW.credit <> round(NEW.credit,2) THEN
        RAISE EXCEPTION 'Posting requires exact two decimal amounts' USING ERRCODE='23514';
      END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER account_guard BEFORE INSERT ON journal_entry_lines FOR EACH ROW EXECUTE FUNCTION erp_account_guard()')
    op.execute('''CREATE FUNCTION erp_posting_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM audit_logs WHERE business_id=NEW.business_id AND actor_id=NEW.actor_id
         AND action='journal.post' AND resource_id=NEW.id::text) OR NOT EXISTS (
         SELECT 1 FROM idempotency_records WHERE business_id=NEW.business_id AND operation='journal.post'
         AND result_id=NEW.id AND length(request_hash)=64 AND length(key)>0) THEN
        RAISE EXCEPTION 'Posting audit and idempotency evidence required' USING ERRCODE='23514';
      END IF;
      RETURN NULL;
    END $$''')
    op.execute('CREATE CONSTRAINT TRIGGER posting_evidence AFTER INSERT ON journal_entries DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION erp_posting_evidence()')
    op.execute('''CREATE FUNCTION erp_idempotency_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF OLD.operation='journal.post' THEN RAISE EXCEPTION 'Posting evidence is immutable' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$''')
    op.execute('CREATE TRIGGER idempotency_guard BEFORE UPDATE OR DELETE ON idempotency_records FOR EACH ROW EXECUTE FUNCTION erp_idempotency_guard()')


def downgrade():
    for table, trigger, function in [('idempotency_records','idempotency_guard','erp_idempotency_guard'),
        ('journal_entries','posting_evidence','erp_posting_evidence'), ('journal_entry_lines','account_guard','erp_account_guard'),
        ('journal_entries','posting_guard','erp_posting_guard'), ('business_settings','settings_guard','erp_settings_guard')]:
        op.execute(f'DROP TRIGGER {trigger} ON {table}')
        op.execute(f'DROP FUNCTION {function}()')
    op.drop_constraint(op.f('ck_business_settings_fiscal_start'), 'business_settings', type_='check')
    for name in ('fiscal_year_start_month','fiscal_year_start_day','address','phone','email','tax_id'):
        op.drop_column('business_settings', name)
