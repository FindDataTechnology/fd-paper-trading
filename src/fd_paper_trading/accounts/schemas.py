"""Pydantic schemas for paper accounts."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class AccountCreate(BaseModel):
    name: str = Field(default="default", min_length=1, max_length=120)
    starting_balance: Decimal | None = Field(default=None, ge=0)
    #: None = all supported classes (backwards compatible default).
    asset_classes: list[str] | None = None


class AccountDeposit(BaseModel):
    # Signed: positive deposits, negative withdrawals.
    amount: Decimal


class AccountReset(BaseModel):
    starting_balance: Decimal | None = Field(default=None, ge=0)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    venue: str
    currency: str
    asset_classes: list[str] | None = None
    starting_balance: Decimal
    cash_balance: Decimal
    created_at: datetime


class AccountSummary(BaseModel):
    id: uuid.UUID
    name: str
    venue: str
    currency: str
    cash_balance: Decimal
    # cash + unrealized PnL. Until the market-data layer marks positions to
    # market, equity equals cash balance.
    equity: Decimal
    #: Holdings valued in each quote currency. No FX conversion is applied;
    #: `equity` is the account-currency slice only when `multi_currency` is true.
    equity_by_currency: dict[str, Decimal] = {}
    multi_currency: bool = False
    open_positions: int
    open_orders: int
    created_at: datetime


class LiveExecutionUpdate(BaseModel):
    enabled: bool
    venue: str = ""
    environment: str = "testnet"
    credential_ref: str = ""


class LiveExecutionOut(BaseModel):
    enabled: bool
    venue: str = ""
    environment: str = ""
    #: Whether a credential reference is configured. The reference/value itself
    #: is never returned.
    credentials_configured: bool = False
    #: Set when reconciliation disagrees with the venue; live routing refuses
    #: until a clean reconciliation clears it.
    held: bool = False
    held_reason: str = ""
