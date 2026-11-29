from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    timezone: str = Field(max_length=64)

    name: str | None = Field(default=None, min_length=1, max_length=160)
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    fiscal_year_start_day: int = Field(default=1, ge=1, le=31)
    address: str = Field(default='', max_length=1000)
    phone: str = Field(default='', max_length=50)
    email: str = Field(default='', max_length=254)
    tax_id: str = Field(default='', max_length=100)

    @model_validator(mode='after')
    def fiscal_date(self):
        from datetime import date
        date(2001, self.fiscal_year_start_month, self.fiscal_year_start_day)
        if self.email and ('@' not in self.email or ' ' in self.email):
            raise ValueError('Invalid business email')
        return self

    @field_validator('timezone')
    @classmethod
    def timezone_exists(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError('Unknown timezone') from None
        return value


class SettingsRead(SettingsUpdate):
    model_config = ConfigDict(from_attributes=True)
    business_id: UUID
