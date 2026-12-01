from io import BytesIO
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from app.auth.dependencies import require, current_identity
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.master_data import models as m, schemas as s, service
from app.modules.master_data.repository import get_record, lock_business
from app.modules.master_data.storage import STORES, validate_image
from app.shared.errors import BusinessError

router = APIRouter(tags=["Master data"])


def build_router(name):
    spec = service.RESOURCES[name]
    create_schema = spec.payload
    update_schema = s.update_schema(spec.model.__name__ + name, create_schema)
    read_schema = s.read_schema(spec.model.__name__ + name, create_schema)
    page_schema = s.page_schema(spec.model.__name__ + name, read_schema)
    module = APIRouter(prefix="/" + name, tags=[name.replace("-", " ").title()])

    @module.get("", response_model=page_schema)
    def listing(
        query: Annotated[s.ListQuery, Query()],
        identity=Depends(require(spec.permission + ":read")),
        db=Depends(get_db, scope="function"),
    ):
        return service.listing(db, name, identity.user.business_id, query)

    @module.post("", response_model=read_schema, status_code=201)
    def create(
        payload: create_schema,
        request: Request,
        identity=Depends(require(spec.permission + ":create")),
        db=Depends(get_db, scope="function"),
    ):
        return service.save(db, name, identity, payload, request.state.request_id)

    @module.get("/{record_id}", response_model=read_schema)
    def detail(
        record_id: UUID,
        identity=Depends(require(spec.permission + ":read")),
        db=Depends(get_db, scope="function"),
    ):
        return service.detail(db, name, identity.user.business_id, record_id)

    @module.patch("/{record_id}", response_model=read_schema)
    def update(
        record_id: UUID,
        payload: update_schema,
        request: Request,
        identity=Depends(require(spec.permission + ":update")),
        db=Depends(get_db, scope="function"),
    ):
        return service.save(
            db, name, identity, payload, request.state.request_id, record_id
        )

    @module.post("/{record_id}/archive", response_model=read_schema)
    def archive(
        record_id: UUID,
        payload: s.Version,
        request: Request,
        identity=Depends(require(spec.permission + ":update")),
        db=Depends(get_db, scope="function"),
    ):
        return service.archive(
            db, name, identity, record_id, payload.version, request.state.request_id
        )

    return module


class HistoryPage(BaseModel):
    items: list[dict]
    total: int
    page: int
    page_size: int
    transactions_available: bool = False


@router.get("/products/{product_id}/history", response_model=HistoryPage)
def history(
    product_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    identity=Depends(require("products:read")),
    db=Depends(get_db, scope="function"),
):
    from sqlalchemy import func

    get_record(db, m.Product, identity.user.business_id, product_id)
    where = (
        m.MasterChange.business_id == identity.user.business_id,
        m.MasterChange.resource == "products",
        m.MasterChange.resource_id == product_id,
    )
    rows = db.scalars(
        select(m.MasterChange)
        .where(*where)
        .order_by(m.MasterChange.created_at.desc(), m.MasterChange.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return dict(
        items=[service.record_dict(row) for row in rows],
        total=db.scalar(select(func.count()).select_from(m.MasterChange).where(*where)),
        page=page,
        page_size=page_size,
        transactions_available="inventory:read" in identity.permissions,
    )


@router.get(
    "/products/{product_id}/barcode",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def barcode(
    product_id: UUID,
    format: str = Query("barcode", pattern="^(barcode|qr)$"),
    identity=Depends(require("products:read")),
    db=Depends(get_db, scope="function"),
):
    product = get_record(db, m.Product, identity.user.business_id, product_id)
    output = BytesIO()
    if format == "qr":
        import qrcode
        from qrcode.image.svg import SvgPathImage

        qrcode.make(
            product.qr_code or product.barcode or product.sku,
            image_factory=SvgPathImage,
        ).save(output)
    else:
        from barcode import Code128
        from barcode.writer import SVGWriter

        Code128(product.barcode or product.sku, writer=SVGWriter()).write(
            output, options={"write_text": True}
        )
    return Response(
        output.getvalue(),
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def image_view(row):
    return {
        k: getattr(row, k)
        for k in ("id", "product_id", "version", "media_type", "size", "created_at")
    }


@router.get("/products/{product_id}/images", response_model=list[dict])
def images(
    product_id: UUID,
    identity=Depends(require("products:read")),
    db=Depends(get_db, scope="function"),
):
    get_record(db, m.Product, identity.user.business_id, product_id)
    return [
        image_view(row)
        for row in db.scalars(
            select(m.ProductImage)
            .where(
                m.ProductImage.product_id == product_id,
                m.ProductImage.archived.is_(False),
            )
            .order_by(m.ProductImage.created_at)
        )
    ]


@router.post("/products/{product_id}/images", status_code=201, response_model=dict)
async def upload_image(
    product_id: UUID,
    request: Request,
    identity=Depends(require("products:update")),
    db=Depends(get_db, scope="function"),
):
    limit = get_settings().image_max_bytes
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            raise BusinessError(
                "invalid_image_size", "Image exceeds the configured size limit", 413
            )
    content, media_type = validate_image(bytes(raw))
    bid = identity.user.business_id
    lock_business(db, bid)
    product = service.active_ref(db, m.Product, bid, product_id)
    from sqlalchemy import func

    if (
        db.scalar(
            select(func.count())
            .select_from(m.ProductImage)
            .where(
                m.ProductImage.product_id == product_id,
                m.ProductImage.archived.is_(False),
            )
        )
        >= 10
    ):
        raise BusinessError(
            "image_limit", "A product can have up to ten active images", 422
        )
    store = STORES[get_settings().image_storage_backend]
    key, blob = store.put(db, content)
    row = m.ProductImage(
        business_id=bid,
        product_id=product_id,
        created_by=identity.user.id,
        updated_by=identity.user.id,
        storage_key=key,
        backend=store.name,
        content=blob,
        media_type=media_type,
        size=len(content),
    )
    db.add(row)
    db.flush()
    service.track(
        db,
        "products",
        product,
        identity,
        "image_add",
        {},
        {"image_id": str(row.id)},
        request.state.request_id,
    )
    db.flush()
    return image_view(row)


@router.get("/products/{product_id}/images/{image_id}", response_class=Response)
def image_content(
    product_id: UUID,
    image_id: UUID,
    identity=Depends(require("products:read")),
    db=Depends(get_db, scope="function"),
):
    get_record(db, m.Product, identity.user.business_id, product_id)
    row = get_record(db, m.ProductImage, identity.user.business_id, image_id)
    if row.product_id != product_id or row.archived:
        raise HTTPException(404, "Image not found")
    return Response(
        STORES[row.backend].read(row),
        media_type=row.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/products/{product_id}/images/{image_id}", status_code=204)
def remove_image(
    product_id: UUID,
    image_id: UUID,
    request: Request,
    identity=Depends(require("products:update")),
    db=Depends(get_db, scope="function"),
):
    bid = identity.user.business_id
    lock_business(db, bid)
    product = service.active_ref(db, m.Product, bid, product_id)
    row = get_record(db, m.ProductImage, bid, image_id)
    if row.product_id != product_id or row.archived:
        raise HTTPException(404, "Image not found")
    STORES[row.backend].remove(db, row)
    row.archived = True
    row.active = False
    row.version += 1
    row.updated_by = identity.user.id
    service.track(
        db,
        "products",
        product,
        identity,
        "image_remove",
        {"image_id": str(row.id)},
        {"image_id": None},
        request.state.request_id,
    )


@router.get("/parties", response_model=dict)
def parties(
    query: Annotated[s.ListQuery, Query()],
    identity=Depends(current_identity),
    db=Depends(get_db, scope="function"),
):
    from sqlalchemy import func

    visible = [
        spec.role
        for spec in service.RESOURCES.values()
        if spec.role
        and (
            "accounting:read" in identity.permissions
            or spec.permission + ":read" in identity.permissions
        )
    ]
    if not visible:
        raise HTTPException(403, "Party access required")
    from sqlalchemy import or_

    eligible = []
    for role in visible:
        profile = service.PROFILES[role]
        filters = [profile.business_id == identity.user.business_id]
        for field in ("active", "archived"):
            if getattr(query, field) is not None:
                filters.append(getattr(profile, field) == getattr(query, field))
        eligible.append(m.Party.id.in_(select(profile.party_id).where(*filters)))
    clause = [m.Party.business_id == identity.user.business_id, or_(*eligible)]
    if query.q:
        clause.append(
            or_(
                m.Party.name.icontains(query.q, autoescape=True),
                m.Party.code.icontains(query.q, autoescape=True),
            )
        )
    field = query.sort.lstrip("-")
    if field not in {"name", "code", "created_at", "updated_at"}:
        raise BusinessError("invalid_sort", "Unsupported party sort field", 422)
    column = getattr(m.Party, field)
    rows = db.scalars(
        select(m.Party)
        .where(*clause)
        .order_by(column.desc() if query.sort.startswith("-") else column, m.Party.id)
        .offset((query.page - 1) * query.page_size)
        .limit(query.page_size)
    )
    return dict(
        items=[{"id": r.id, "name": r.name, "code": r.code} for r in rows],
        total=db.scalar(select(func.count()).select_from(m.Party).where(*clause)),
        page=query.page,
        page_size=query.page_size,
    )


@router.get("/parties/{party_id}/summary", response_model=dict)
def summary(
    party_id: UUID,
    identity=Depends(current_identity),
    db=Depends(get_db, scope="function"),
):
    return service.party_summary(db, identity, party_id)


@router.post(
    "/parties/{party_id}/opening-balance-drafts",
    status_code=201,
    response_model=s.read_schema("PartyOpening", s.OpeningInput),
)
def prepare_opening(
    party_id: UUID,
    payload: s.OpeningInput,
    request: Request,
    identity=Depends(require("accounting:create")),
    db=Depends(get_db, scope="function"),
):
    if party_id != payload.party_id:
        raise BusinessError("party_mismatch", "Party reference must match the URL", 422)
    return service.save(
        db, "opening-balance-drafts", identity, payload, request.state.request_id
    )


@router.get("/account-options", response_model=dict)
def account_options(
    q: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    identity=Depends(require("accounting:read")),
    db=Depends(get_db, scope="function"),
):
    from sqlalchemy import func
    from app.db.model_registry import Account

    clauses = [
        Account.business_id == identity.user.business_id,
        Account.active.is_(True),
    ]
    if q:
        clauses.append(Account.name.contains(q, autoescape=True))
    rows = db.scalars(
        select(Account)
        .where(*clauses)
        .order_by(Account.code, Account.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return dict(
        items=[dict(id=r.id, code=r.code, name=r.name, kind=r.kind) for r in rows],
        total=db.scalar(select(func.count()).select_from(Account).where(*clauses)),
        page=page,
        page_size=page_size,
    )
