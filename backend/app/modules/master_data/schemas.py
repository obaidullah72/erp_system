from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    BeforeValidator,
    field_validator,
    model_validator,
    create_model,
)


def decimal_string(value):
    if not isinstance(value, (str, Decimal)):
        raise ValueError("Use a decimal string")
    return value


Amount = Annotated[
    Decimal,
    BeforeValidator(decimal_string),
    Field(
        ge=0,
        lt=Decimal("100000000000000"),
        max_digits=20,
        decimal_places=6,
        allow_inf_nan=False,
    ),
]
Positive = Annotated[
    Decimal,
    BeforeValidator(decimal_string),
    Field(
        gt=0,
        lt=Decimal("100000000000000"),
        max_digits=20,
        decimal_places=6,
        allow_inf_nan=False,
    ),
]
Money = Annotated[
    Decimal,
    BeforeValidator(decimal_string),
    Field(
        gt=0,
        lt=Decimal("100000000000000"),
        max_digits=20,
        decimal_places=2,
        allow_inf_nan=False,
    ),
]
Name = Annotated[str, Field(min_length=1, max_length=160)]
Code = Annotated[
    str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
]


class Payload(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, validate_default=True
    )
    active: bool = True


class NamedInput(Payload):
    code: Code
    name: Name

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value):
        return value.upper()


class UnitInput(NamedInput):
    fractional: bool = False
    precision: int = Field(default=0, ge=0, le=6)

    @model_validator(mode="after")
    def quantity_scale(self):
        if not self.fractional and self.precision:
            raise ValueError("Whole-number units must have precision zero")
        return self


class CategoryInput(NamedInput):
    parent_id: UUID | None = None


class WarehouseInput(NamedInput):
    address: str = Field(default="", max_length=1000)


class ProductInput(Payload):
    sku: Code
    name: Name
    barcode: str | None = Field(
        default=None, min_length=1, max_length=120, pattern=r"^[\x20-\x7e]+$"
    )
    qr_code: str | None = Field(default=None, min_length=1, max_length=250)
    category_id: UUID | None = None
    brand_id: UUID | None = None
    manufacturer_id: UUID | None = None
    base_unit_id: UUID
    classification: str = Field(default="general_trading", min_length=1, max_length=80)
    kind: Literal["stock", "service", "raw_material", "finished_good"] = "stock"
    description: str = Field(default="", max_length=4000)
    purchase_price: Amount = Decimal("0")
    wholesale_price: Amount = Decimal("0")
    retail_price: Amount = Decimal("0")
    minimum_selling_price: Amount = Decimal("0")
    minimum_stock: Amount = Decimal("0")
    attributes: dict[
        Annotated[str, Field(min_length=1, max_length=80)],
        Annotated[str, Field(max_length=500)],
    ] = Field(default_factory=dict, max_length=40)
    supplier_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @field_validator("sku")
    @classmethod
    def normalized_sku(cls, value):
        return value.upper()


class ConversionInput(Payload):
    product_id: UUID
    unit_id: UUID
    factor: Positive


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=50)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        import re

        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Invalid email address")
        return value


class Address(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["billing", "shipping", "office"]
    address: str = Field(min_length=1, max_length=1000)


class PartyInput(Payload):
    party_id: UUID | None = None
    code: Code | None = None
    name: Name | None = None
    tax_id: str = Field(default="", max_length=100)
    credit_limit: Amount = Decimal("0")
    payment_terms_days: int = Field(default=0, ge=0, le=3650)
    contacts: list[Contact] = Field(default_factory=list, max_length=30)
    addresses: list[Address] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def new_identity(self):
        if self.party_id is None and (not self.code or not self.name):
            raise ValueError("Code and name are required for a new party")
        return self

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value):
        return value.upper() if value else value


class OpeningInput(Payload):
    party_id: UUID
    role: Literal["customer", "supplier", "vendor"]
    reference: Code
    accounting_date: date
    amount: Money
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    account_id: UUID | None = None
    offset_account_id: UUID | None = None


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class Record(BaseModel):
    model_config = ConfigDict(extra="allow", from_attributes=True)
    id: UUID
    business_id: UUID
    version: int
    active: bool
    archived: bool
    created_at: datetime
    updated_at: datetime
    created_by: UUID
    updated_by: UUID


class ListQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    q: str = Field(default="", max_length=100)
    active: bool | None = None
    archived: bool | None = False
    sort: str = "name"
    category_id: UUID | None = None
    brand_id: UUID | None = None
    product_id: UUID | None = None
    party_id: UUID | None = None


def update_schema(name, payload):
    # PATCH is merged with the stored payload and fully validated by the service.
    return create_model(
        name + "Update",
        __base__=Version,
        **{
            key: (field.annotation | None, None)
            for key, field in payload.model_fields.items()
        },
    )


def read_schema(name, payload):
    return create_model(
        name + "Read", __base__=(Record, payload), __config__=ConfigDict(extra="allow")
    )


def page_schema(name, read):
    return create_model(
        name + "Page",
        items=(list[read], ...),
        total=(int, ...),
        page=(int, ...),
        page_size=(int, ...),
    )
