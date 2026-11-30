from datetime import date
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.db.model_registry import Account, JournalEntry, JournalEntryLine


def test_settings_profile_fiscal_and_details(logged_in):
    me = logged_in.get("/api/v1/auth/me").json()
    assert logged_in.get("/api/v1/users/" + me["id"]).status_code == 200
    assert logged_in.get("/api/v1/users/" + str(uuid4())).status_code == 404
    settings = logged_in.get("/api/v1/settings/business").json()
    assert (
        logged_in.patch(
            "/api/v1/business-settings",
            json={
                **{k: settings[k] for k in ("version", "currency", "timezone")},
                "name": "Updated business",
                "fiscal_year_start_month": 7,
                "fiscal_year_start_day": 1,
            },
        ).status_code
        == 200
    )
    saved = logged_in.get("/api/v1/settings/business").json()
    assert saved["name"] == "Updated business" and saved["fiscal_year_start_month"] == 7
    assert (
        logged_in.patch(
            "/api/v1/business-settings",
            json={
                "version": 2,
                "currency": "PKR",
                "timezone": "UTC",
                "fiscal_year_start_month": 2,
                "fiscal_year_start_day": 30,
            },
        ).status_code
        == 422
    )
    summary = logged_in.get("/api/v1/dashboard/summary")
    assert summary.status_code == 200 and summary.json()["counts"]["users"] == 1


@pytest.mark.parametrize("violation", ["currency", "inactive", "evidence", "precision"])
def test_direct_posting_cannot_bypass_kernel(seeded, violation):
    sessions, uid, bid = seeded
    with sessions.begin() as db:
        a = Account(
            business_id=bid,
            code="A",
            name="A",
            kind="asset",
            active=violation != "inactive",
        )
        b = Account(business_id=bid, code="B", name="B", kind="equity")
        db.add_all([a, b])
        db.flush()
        aid, bid2 = a.id, b.id
    with pytest.raises(IntegrityError):
        with sessions.begin() as db:
            entry = JournalEntry(
                business_id=bid,
                actor_id=uid,
                source_type="direct",
                source_id="probe",
                event="posted",
                accounting_date=date.today(),
                currency="USD" if violation == "currency" else "PKR",
            )
            db.add(entry)
            db.flush()
            amount = Decimal("1.001" if violation == "precision" else "1")
            db.add_all(
                [
                    JournalEntryLine(
                        business_id=bid,
                        entry_id=entry.id,
                        account_id=aid,
                        debit=amount,
                        credit=0,
                    ),
                    JournalEntryLine(
                        business_id=bid,
                        entry_id=entry.id,
                        account_id=bid2,
                        debit=0,
                        credit=amount,
                    ),
                ]
            )
    with sessions() as db:
        assert db.scalar(select(JournalEntry.id)) is None
