from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from config import SHOPS


class Article(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    quantity: float = Field(1, gt=0, le=100000)
    unit: Literal["kg", "g", "l", "dl", "cl", "ml", "Stk"] = "Stk"


class ShoppingList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Article] = Field(min_length=1, max_length=100)


class Position(Article):
    price: float = Field(gt=0, le=10000)
    condition: str | None = Field(None, max_length=120)
    promo: bool = False
    regular: float | None = Field(None, gt=0, le=10000, allow_inf_nan=False)


class Import(BaseModel):
    shop: str
    kind: Literal["receipt", "flyer"]
    observed: str
    valid_from: str | None = None
    valid_to: str | None = None
    items: list[Position] = Field(min_length=1, max_length=300)
    # Printed total in Rappen. The sum of the confirmed lines remains authoritative.
    receipt_total: int | None = Field(None, gt=0, le=99999999, strict=True)


class Settings(BaseModel):
    active: Literal["sample", "own", "orbit"]
    limit: Literal[1, 2, 6]
    fee: int = Field(ge=0, le=5000)
    enabled: list[str] = Field(min_length=1, max_length=6)

    @field_validator("enabled")
    @classmethod
    def shops(cls, v):
        if not set(v).issubset(SHOPS) or len(set(v)) != len(v):
            raise ValueError("Bitte wähle gültige Läden.")
        return v


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    remember: bool = False
    setup_code: str | None = Field(None, max_length=160)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=120)
    product_id: int = Field(gt=0)


class ForgetSelection(BaseModel):
    query: str | None = Field(min_length=1, max_length=120)


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str | None = Field(default=None, min_length=1, max_length=120)


class ModelCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str = Field(max_length=200)
    confirm: Literal[True]
