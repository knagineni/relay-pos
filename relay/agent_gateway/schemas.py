"""Typed results shared by the tool endpoints and the imported connector definitions."""

from pydantic import Field

from relay.pos.models import Item, Strict


class Line(Strict):
    id: str
    plan: str
    device: str
    status: str


class Plan(Strict):
    id: str
    data_gb: int
    service_cents: int


class Device(Strict):
    sku: str
    name: str
    storage: str
    color: str
    price_cents: int
    in_stock: bool


class SalesContext(Strict):
    account: str
    locked: bool
    current_monthly_cents: int
    lines: list[Line]
    plans: list[Plan]
    devices: list[Device]
    offers: list[str]


class CartRequest(Strict):
    items: list[Item] = Field(min_length=1, max_length=5)
    maximum_monthly_cents: int = Field(ge=1, description="Monthly limit in cents for the whole account.")
    minimum_data_gb: int = Field(ge=0, description="Minimum data allowance in GB for each edited line.")


class PricedLine(Strict):
    line: str
    device: str
    plan: str
    monthly_cents: int


class CartPreview(Strict):
    account: str
    currency: str
    monthly_cents: int
    due_today_cents: int
    after_financing_cents: int
    meets_data_requirement: bool
    within_monthly_budget: bool
    lines: list[PricedLine]
    draft_items: list[Item]


class OrderRequest(Strict):
    sale_id: str = Field(min_length=1, max_length=40, description="Relay's sale reference for the case.")


class OrderEvent(Strict):
    kind: str
    unix_time: float


class OrderInvestigation(Strict):
    sale_id: str
    state: str
    receipt: str
    events: list[OrderEvent]
    next_step: str
    case_note: str
