from datetime import date
from typing import Protocol
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.accounting.models import FiscalPeriod
from app.shared.errors import BusinessError


class PeriodPolicy(Protocol):
    def assert_open(self, db: Session, business_id: UUID, accounting_date: date) -> None:
        """Raise BusinessError for a closed period; caller transaction owns any locks."""
        ...


class OpenPeriodPolicy:
    """Stage 1 only: fiscal-period records and closing workflows are not implemented."""
    def assert_open(self, db, business_id, accounting_date):
        return None


class FiscalPeriodPolicy:
    def assert_open(self, db, business_id, accounting_date):
        closed = db.scalar(select(FiscalPeriod.id).where(
            FiscalPeriod.business_id == business_id, FiscalPeriod.closed.is_(True),
            FiscalPeriod.starts_on <= accounting_date, FiscalPeriod.ends_on >= accounting_date,
        ).limit(1))
        if closed is not None:
            raise BusinessError("period_closed", "The accounting period is closed")
