"""Provision a non-owner application login using migration-owner credentials.

Run after migrations. DATABASE_URL is the owner connection; ERP_RUNTIME_PASSWORD
is required. This never drops tables, resets records, or grants schema ownership.
"""

import os
import re

from psycopg import sql
from sqlalchemy import create_engine


def provision(connection, role, password, schema="public"):
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,62}", role):
        raise ValueError("Runtime role must be a lowercase PostgreSQL identifier")
    if len(password) < 32 or "replace-with" in password.lower():
        raise ValueError(
            "ERP_RUNTIME_PASSWORD must be a generated secret of at least 32 characters"
        )
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, current_database()")
        owner, database = cursor.fetchone()
        if role == owner:
            raise ValueError("Runtime role must differ from the migration owner")
        cursor.execute(
            "SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls FROM pg_roles WHERE rolname=%s",
            (role,),
        )
        existing = cursor.fetchone()
        if existing and any(existing):
            raise ValueError("Refusing to repurpose an existing privileged role")
        cursor.execute(
            "SELECT 1 FROM pg_namespace n JOIN pg_roles r ON n.nspowner=r.oid WHERE n.nspname=%s AND r.rolname=%s",
            (schema, role),
        )
        if cursor.fetchone():
            raise ValueError("Runtime role must not own the application schema")
        role_sql, schema_sql = sql.Identifier(role), sql.Identifier(schema)
        if existing is None:
            cursor.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(role_sql))
        cursor.execute(
            sql.SQL(
                "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(role_sql, sql.Literal(password))
        )
        cursor.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(database), role_sql
            )
        )
        cursor.execute(
            sql.SQL("REVOKE CREATE ON SCHEMA {} FROM PUBLIC, {}").format(
                schema_sql, role_sql
            )
        )
        cursor.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema_sql, role_sql)
        )
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {} TO {}"
            ).format(schema_sql, role_sql)
        )
        cursor.execute(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(
                schema_sql, role_sql
            )
        )
        for table in (
            "journal_entries",
            "journal_entry_lines",
            "audit_logs",
            "master_changes",
            "inventory_transactions",
            "inventory_movements",
            "idempotency_records",
        ):
            cursor.execute(
                sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON {}.{} FROM {}").format(
                    schema_sql, sql.Identifier(table), role_sql
                )
            )
        cursor.execute(
            sql.SQL(
                "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON {}.alembic_version FROM {}"
            ).format(schema_sql, role_sql)
        )


def main():
    from app.core.config import get_settings

    engine = create_engine(
        get_settings().database_url.get_secret_value(), hide_parameters=True
    )
    try:
        with engine.connect() as connection:
            provision(
                connection.connection.driver_connection,
                os.environ.get("ERP_RUNTIME_ROLE", "erp_runtime"),
                os.environ.get("ERP_RUNTIME_PASSWORD", ""),
            )
            connection.commit()
    finally:
        engine.dispose()
    print(
        "Application database role provisioned; use its credentials for API and workers."
    )


if __name__ == "__main__":
    main()
