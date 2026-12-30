"""Typed results shared by the tool endpoints and the imported connector definitions."""

from pydantic import Field

from relay.contracts import ValidatedPayload
from relay.commerce.cart import LineChange


class Line(ValidatedPayload):
    id: str
    plan: str
    device: str
    status: str


class Plan(ValidatedPayload):
    id: str
    name: str
    data_gb: int
    service_cents: int


class Device(ValidatedPayload):
    sku: str
    name: str
    storage: str
    color: str
    price_cents: int
    in_stock: bool


class SalesContext(ValidatedPayload):
    account: str
    locked: bool
    current_monthly_cents: int
    lines: list[Line]
    plans: list[Plan]
    devices: list[Device]
    offers: list[str]


class CartRequest(ValidatedPayload):
    items: list[LineChange] = Field(min_length=1, max_length=5)
    maximum_monthly_cents: int = Field(ge=1, description="Monthly limit in cents for the whole account.")
    minimum_data_gb: int = Field(ge=0, description="Minimum hotspot allowance in GB for each edited line.")


class PricedLine(ValidatedPayload):
    line: str
    device: str
    plan: str
    monthly_cents: int


class CartPreview(ValidatedPayload):
    account: str
    currency: str
    monthly_cents: int
    due_today_cents: int
    after_financing_cents: int
    meets_data_requirement: bool
    within_monthly_budget: bool
    lines: list[PricedLine]
    draft_items: list[LineChange]


class OrderRequest(ValidatedPayload):
    sale_id: str = Field(min_length=1, max_length=40, description="Relay's sale reference for the case.")


class OrderEvent(ValidatedPayload):
    kind: str
    unix_time: float


class OrderInvestigation(ValidatedPayload):
    sale_id: str
    state: str
    receipt: str
    events: list[OrderEvent]
    next_step: str
    case_note: str
