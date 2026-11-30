from fastapi import HTTPException
from sqlalchemy import select, func, or_
from app.db.model_registry import BusinessSettings
from app.modules.master_data.models import Party
from app.shared.errors import BusinessError


def lock_business(db, business_id):
    # All master mutations use the same first lock: serializes reference/status and tree changes.
    db.scalar(
        select(BusinessSettings)
        .where(BusinessSettings.business_id == business_id)
        .with_for_update()
    )


def get_record(db, model, business_id, record_id):
    row = db.scalar(
        select(model).where(model.business_id == business_id, model.id == record_id)
    )
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def list_records(db, model, bid, query, profile=None):
    clauses = [model.business_id == bid]
    status_model = profile or model
    for field in ("active", "archived"):
        value = getattr(query, field)
        if value is not None:
            clauses.append(getattr(status_model, field) == value)
    if query.q.strip():
        searchable = [
            getattr(model, key)
            for key in (
                "name",
                "code",
                "sku",
                "barcode",
                "qr_code",
                "reference",
                "tax_id",
            )
            if hasattr(model, key)
        ]
        if searchable:
            clauses.append(
                or_(
                    *(
                        col.ilike(
                            "%"
                            + query.q.strip()
                            .replace("\\", "\\\\")
                            .replace("%", "\\%")
                            .replace("_", "\\_")
                            + "%",
                            escape="\\",
                        )
                        for col in searchable
                    )
                )
            )
    for key in ("category_id", "brand_id", "product_id", "party_id"):
        value = getattr(query, key)
        if value is not None:
            if not hasattr(model, key):
                raise BusinessError(
                    "invalid_filter", f"{key} is not supported for this resource", 422
                )
            clauses.append(getattr(model, key) == value)
    field = query.sort.lstrip("-")
    allowed = {
        "name",
        "code",
        "sku",
        "reference",
        "created_at",
        "updated_at",
        "active",
        "version",
        "factor",
        "amount",
        "accounting_date",
    }
    if field == "name" and not hasattr(model, "name"):
        field = "created_at"
    if field not in allowed or not hasattr(model, field):
        raise BusinessError("invalid_sort", "Unsupported sort field", 422)
    statement = select(model)
    if profile:
        statement = statement.join(
            profile,
            (profile.party_id == Party.id) & (profile.business_id == Party.business_id),
        )
    statement = statement.where(*clauses)
    total = db.scalar(select(func.count()).select_from(statement.subquery()))
    column = getattr(status_model if field == "active" else model, field)
    rows = db.scalars(
        statement.order_by(
            column.desc() if query.sort.startswith("-") else column, model.id
        )
        .offset((query.page - 1) * query.page_size)
        .limit(query.page_size)
    ).all()
    return rows, total
