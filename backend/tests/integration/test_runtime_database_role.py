from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.db.model_registry import Account, JournalEntry
from app.modules.accounting.posting import post_event
from app.modules.accounting.schemas import PostingEvent
from scripts.provision_runtime import provision


def test_runtime_role_can_post_but_cannot_disable_database_guards(database, seeded):
    sessions, uid, bid = seeded
    role = 'runtime_' + uuid4().hex
    password = uuid4().hex + uuid4().hex
    with database.connect() as conn:
        schema = conn.scalar(text('SELECT current_schema()'))
        provision(conn.connection.driver_connection, role, password, schema)
        conn.commit()
    engine = create_engine(database.url.set(username=role, password=password), connect_args={'options': f'-csearch_path={schema}'}, hide_parameters=True)
    runtime = sessionmaker(engine, expire_on_commit=False)
    try:
        with sessions.begin() as db:
            a = Account(business_id=bid, code='RT1', name='Asset', kind='asset')
            b = Account(business_id=bid, code='RT2', name='Equity', kind='equity')
            db.add_all([a, b])
            db.flush()
            mappings = {'asset': a.id, 'equity': b.id}
        event = PostingEvent(business_id=bid, actor_id=uid, source_type='test', source_id='runtime', event='posted', accounting_date=date.today(), currency='PKR', lines=[{'mapping':'asset','debit':'10','credit':'0'},{'mapping':'equity','debit':'0','credit':'10'}])
        with runtime.begin() as db:
            entry_id = post_event(db, event, mappings, 'runtime-post')
        with runtime.begin() as db:
            assert post_event(db, event, mappings, 'runtime-post') == entry_id
        for statement in ('ALTER TABLE journal_entries DISABLE TRIGGER ALL', 'TRUNCATE journal_entries CASCADE', 'DELETE FROM journal_entries', 'UPDATE journal_entries SET currency=\'USD\'', 'CREATE TABLE bypass (id int)'):
            with pytest.raises(DBAPIError):
                with engine.begin() as conn:
                    conn.execute(text(statement))
        with pytest.raises(DBAPIError):
            with runtime.begin() as db:
                db.add(JournalEntry(business_id=bid,actor_id=uid,source_type='bypass',source_id='wrong-currency',event='posted',accounting_date=date.today(),currency='USD'))
    finally:
        engine.dispose()
        with database.begin() as conn:
            conn.execute(text(f'DROP OWNED BY {role}'))
            conn.execute(text(f'DROP ROLE {role}'))
