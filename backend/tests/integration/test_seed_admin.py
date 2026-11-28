from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.core.security import verify_password
from app.db.model_registry import Business, Role, User, UserRole
from scripts import seed_admin as seed


def test_seed_creates_one_admin_and_preserves_password_on_repeat(database):
    sessions = sessionmaker(database, expire_on_commit=False)
    with sessions.begin() as db:
        user, created = seed.seed_admin(db)
        assert created
        user_id, password_hash = user.id, user.password_hash
        assert verify_password(seed.DEMO_PASSWORD, password_hash)
        assert user.email == "admin@gmail.com"
        business = db.get(Business, user.business_id)
        assert business.slug == business.name == "zonex"
    with sessions.begin() as db:
        user, created = seed.seed_admin(db)
        assert not created and user.id == user_id
        assert user.password_hash == password_hash
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(Business)) == 1
        assert db.scalar(select(Role.name).join(UserRole, UserRole.role_id == Role.id)) == "Super Admin"


def test_concurrent_seeds_create_only_one_admin(database):
    sessions = sessionmaker(database, expire_on_commit=False)

    def run_seed(_):
        with sessions.begin() as db:
            user, created = seed.seed_admin(db)
            return user.id, created

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run_seed, range(2)))
    assert len({user_id for user_id, _ in results}) == 1
    assert sum(created for _, created in results) == 1
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1


def test_existing_admin_is_not_replaced_or_reactivated(seeded):
    sessions, user_id, _ = seeded
    with sessions.begin() as db:
        user = db.get(User, user_id)
        user.email = "existing@example.com"
        user.active = False
        password_hash = user.password_hash
    with sessions.begin() as db:
        user, created = seed.seed_admin(db)
        assert not created and user.id == user_id
        assert user.email == "existing@example.com" and not user.active
        assert user.password_hash == password_hash
        assert db.scalar(select(func.count()).select_from(User)) == 1


def test_seed_refuses_multiple_admins(seeded):
    sessions, _, business_id = seeded
    with sessions.begin() as db:
        second = User(business_id=business_id, email="second@example.com", name="Existing admin",
                      password_hash="unused-test-hash")
        db.add(second)
        db.flush()
        role_id = db.scalar(select(Role.id).where(Role.business_id == business_id, Role.name == "Admin"))
        db.add(UserRole(business_id=business_id, user_id=second.id, role_id=role_id))
    with sessions.begin() as db:
        with pytest.raises(ValueError, match="More than one administrator"):
            seed.seed_admin(db)
        assert db.scalar(select(func.count()).select_from(User)) == 2


def test_seed_refuses_partial_installation(database):
    sessions = sessionmaker(database)
    with sessions.begin() as db:
        db.add(Business(slug="existing", name="Existing business"))
    with sessions.begin() as db:
        with pytest.raises(ValueError, match="already initialized"):
            seed.seed_admin(db)
        assert db.scalar(select(func.count()).select_from(User)) == 0


def test_seed_disabled_in_production(monkeypatch):
    monkeypatch.setattr(seed, "get_settings", lambda: SimpleNamespace(environment="production"))
    with pytest.raises(ValueError, match="disabled in production"):
        seed.seed_admin(None)


def test_zonex_admin_can_log_in(database):
    from fastapi.testclient import TestClient
    from app.db.session import get_db
    from app.main import create_app

    sessions = sessionmaker(database, expire_on_commit=False)
    with sessions.begin() as db:
        seed.seed_admin(db)

    def override_db():
        with sessions.begin() as db:
            yield db

    app = create_app()
    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as client:
        response = client.post('/api/v1/auth/login', headers={'X-ERP-CSRF': '1'}, json={
            'business': 'zonex', 'email': 'admin@gmail.com', 'password': '1234567a-',
        })
        assert response.status_code == 200, response.text
        assert response.json()['user']['roles'] == ['Super Admin']
