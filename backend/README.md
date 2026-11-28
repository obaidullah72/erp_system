# Backend foundation

Python 3.11, FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic, Argon2id/JWT, Celery/Redis. Use the root README for installation, bootstrap, startup and verification. Runtime and development lockfiles are committed; direct requirements files are inputs to intentional lock regeneration.

After installing dependencies, configure `backend/.env` from `.env.example` with your PostgreSQL URL and a generated JWT secret, and start PostgreSQL. From the backend directory:

```sh
venv/bin/python run.py --check-migrations          # check only; exit 1 if pending or invalid
venv/bin/python run.py --migrate --check-migrations # apply pending migrations and exit
venv/bin/python run.py --migrate --reload          # apply pending migrations, then serve
venv/bin/python run.py                            # serve when migrations are current
```

The default address is `http://127.0.0.1:8000` (API docs at `/docs` in development). Use `--host` and `--port` to override it, and `--reload` for development. You can also run `backend/venv/bin/python backend/run.py --reload` or `make backend` from the repository root. The runner checks the database's applied Alembic revision before starting; pending migrations stop startup unless `--migrate` is supplied. It does not create the PostgreSQL role/database or generate new migration files. Settings always come from `backend/.env` and environment variables, regardless of the working directory.

With `ENVIRONMENT=development`, CORS and authentication origin checks accept HTTP(S) frontends on `localhost`, `127.0.0.1`, and `[::1]` at any port, including `3001`. Credentialed requests return the actual allowed origin. Production and non-local hosts use the explicit `CORS_ORIGINS` list. Restart the backend after configuration changes. For local login cookies, prefer the frontend's `/api/v1` proxy, or use the same hostname for both frontend and API.

`app.main:app` wraps the FastAPI factory with global CORS and request logging. `/api/v1` includes auth, users, roles, business settings and health only. `get_db` owns the request transaction; function-scoped dependencies commit before response delivery. Services flush without committing. The posting kernel is internal; inventory is a Protocol, not implemented stock behavior. Foundation models are registered in `app/db/model_registry.py` and migration 0002. Future module migrations remain incremental.

Tests never inherit the developer database URL. Set `ERP_TEST_DATABASE_URL` to a dedicated database ending in `_test` to enable real migration/auth/posting checks; each test creates and removes a random schema. `make test-local` from the root provisions its own temporary PostgreSQL cluster.

For a local demo, seed just one administrator after migrations (from `backend`, with the virtual environment active):

```sh
python run.py --migrate --check-migrations
python -m scripts.seed_admin
```

Sign in with business `zonex`, email `admin@gmail.com`, and password `1234567a-`. The business name is `zonex`. The script creates one **Super Admin** user plus the business, settings, role definitions and audit record required for login; it creates no other dummy users or business transactions. Repeated or concurrent seed runs skip an existing administrator (either Admin or Super Admin), preserving their password and active status. It refuses installations with multiple administrators or partially initialized data. This protects seed/bootstrap runs from creating duplicates; it does not change user-management API rules. The specified demo password is supported only by this development seed; regular bootstrap/API password rules still require 12–256 characters. Dummy seeding is disabled in production; use the interactive `scripts.bootstrap_admin` there.
