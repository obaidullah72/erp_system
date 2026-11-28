"""Seed one development administrator: python -m scripts.seed_admin."""
import argparse

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.model_registry import Business, BusinessSettings, Role, User, UserRole
from app.db.seed import seed_roles
from app.modules.audit_logs.service import audit


DEMO_BUSINESS = "zonex"
DEMO_EMAIL = "admin@gmail.com"
DEMO_PASSWORD = "1234567a-"


def seed_admin(db):
    """Return (admin, created); caller owns the transaction. Never reset existing users."""
    if get_settings().environment == "production":
        raise ValueError("Dummy admin seeding is disabled in production. Use scripts.bootstrap_admin.")

    # Share the bootstrap lock so concurrent seed/bootstrap runs cannot add a second admin.
    db.execute(text("SELECT pg_advisory_xact_lock(47001001)"))
    admins = list(db.scalars(
        select(User).join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.name.in_(("Super Admin", "Admin"))).distinct()
    ))
    if len(admins) > 1:
        raise ValueError("More than one administrator already exists. No data was changed.")
    if admins:
        return admins[0], False

    if db.scalar(select(User.id).limit(1)) or db.scalar(select(Business.id).limit(1)):
        raise ValueError("Seed refused: installation already initialized")

    # Explicit development fixture; normal bootstrap/API password rules remain separate.
    company = Business(slug=DEMO_BUSINESS, name=DEMO_BUSINESS)
    db.add(company)
    db.flush()
    db.add(BusinessSettings(business_id=company.id))
    roles = seed_roles(db, company.id)
    user = User(business_id=company.id, email=DEMO_EMAIL, name="Zonex Admin",
                password_hash=hash_password(DEMO_PASSWORD))
    db.add(user)
    db.flush()
    db.add(UserRole(business_id=company.id, user_id=user.id, role_id=roles["Super Admin"].id))
    audit(db, company.id, user.id, "installation.bootstrap", company.id)
    db.flush()
    return user, True


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        get_settings()
        from app.db.session import SessionLocal

        with SessionLocal.begin() as db:
            user, created = seed_admin(db)
            business = db.get(Business, user.business_id)
            business_slug, email, active = business.slug, user.email, user.active
    except ValidationError as exc:
        fields = sorted({".".join(map(str, error["loc"])) or "settings"
                         for error in exc.errors(include_input=False)})
        raise SystemExit(
            f"Invalid admin seed configuration ({', '.join(fields)}). "
            "Check backend/.env: DATABASE_URL must contain one postgresql+psycopg:// URL "
            "without a repeated DATABASE_URL= prefix, and JWT_SECRET_KEY must be valid."
        ) from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except SQLAlchemyError:
        raise SystemExit(
            "Admin seed failed. Check DATABASE_URL and PostgreSQL, then run "
            "python run.py --migrate --check-migrations first."
        ) from None

    if created:
        print("Created exactly one demo administrator (Super Admin).")
        print(f"Business: {business_slug}\nEmail: {email}\nPassword: {DEMO_PASSWORD}")
    else:
        print("Administrator already exists; skipped. No new user or password change.")
        print(f"Business: {business_slug}\nEmail: {email}\nActive: {active}")


if __name__ == "__main__":
    main()
