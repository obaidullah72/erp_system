"""Start the API after checking its PostgreSQL migration revision."""
import argparse
from pathlib import Path
import sys


BACKEND_DIR = Path(__file__).resolve().parent


def port_number(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def check_migrations(engine, *, migrate: bool = False) -> bool:
    from alembic import command
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    scripts = ScriptDirectory.from_config(config)
    # This project has one migration chain; fail if it needs a merge revision.
    head = scripts.get_current_head()
    if head is None:
        raise RuntimeError("No Alembic migration head found.")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        current = context.get_current_heads()
        # Reject unknown database revisions before suggesting an upgrade.
        scripts.get_revisions(current)
        print(f"Database revision: {', '.join(current) or 'uninitialized'}", flush=True)
        print(f"Latest migration: {head}", flush=True)
        if set(current) != {head}:
            if not migrate:
                print("Migrations required. Run again with --migrate to apply them.", flush=True)
                return False
            print("Applying pending migrations...", flush=True)
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            if set(context.get_current_heads()) != {head}:
                raise RuntimeError("Database did not reach the latest migration.")
    print("Database migrations are up to date.", flush=True)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=port_number, default=8000, help="bind port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="reload when backend Python files change")
    parser.add_argument("--migrate", action="store_true", help="apply pending migrations before starting")
    parser.add_argument("--check-migrations", action="store_true", help="check migrations and exit without starting the API")
    args = parser.parse_args(argv)

    try:
        import uvicorn
        from alembic.util.exc import CommandError
        from pydantic import ValidationError
        from sqlalchemy.exc import SQLAlchemyError
        from app.core.config import get_settings
    except ModuleNotFoundError:
        print("Missing backend dependencies. Use the backend virtual environment and install "
              "backend/requirements.lock.", file=sys.stderr)
        return 1

    try:
        settings = get_settings()
    except ValidationError as exc:
        fields = sorted({".".join(map(str, error["loc"])) or "settings"
                         for error in exc.errors(include_input=False)})
        print(f"Invalid backend configuration ({', '.join(fields)}). "
              "Configure backend/.env using backend/.env.example: set DATABASE_URL and a "
              "generated JWT_SECRET_KEY of at least 32 characters (no placeholders).",
              file=sys.stderr)
        return 1

    if args.reload and settings.environment == "production":
        parser.error("--reload is only available outside production")

    from app.db.session import engine
    try:
        if not check_migrations(engine, migrate=args.migrate):
            return 1
    except SQLAlchemyError:
        print("Database check or migration failed. Make sure PostgreSQL is running, "
              "DATABASE_URL points to an existing database, and the configured role has "
              "the required access. Check PostgreSQL logs for details.", file=sys.stderr)
        return 1
    except (CommandError, RuntimeError):
        print("Cannot verify the migration chain. Check backend/migrations and the database's "
              "Alembic revision before starting the server.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    if args.check_migrations:
        return 0
    uvicorn.run(
        "app.main:app", host=args.host, port=args.port, reload=args.reload,
        reload_dirs=[str(BACKEND_DIR)] if args.reload else None,
        log_level=settings.log_level.lower(), access_log=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
