from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

BrainKind = Literal["STRATEGY", "TECHNIQUE", "CONCEPT", "SOURCE", "TRADE"]
BrainStatus = Literal["WIN", "CANDIDATE", "RETIRED", "ACTIVE"]
BrainDirection = Literal["LONG", "SHORT", "BOTH"]
BrainSourceType = Literal["BACKTEST", "MODEL", "FORWARD", "MANUAL"]


class BrainNodeCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    kind: BrainKind = "TECHNIQUE"
    status: BrainStatus = "CANDIDATE"
    direction: BrainDirection = "BOTH"
    timeframe: str | None = Field(default=None, max_length=20)
    session: str | None = Field(default=None, max_length=50)
    rules_text: str | None = None
    tags: list[str] = Field(default_factory=list)
    source_type: BrainSourceType = "MANUAL"
    source_ref: str | None = Field(default=None, max_length=200)
    trade_count: int | None = Field(default=None, ge=0)
    win_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    expectancy_r: float | None = None
    profit_factor: float | None = Field(default=None, ge=0.0)
    net_return_r: float | None = None
    strength: float | None = Field(default=None, ge=0.0, le=1.0)
    pos_x: float | None = None
    pos_y: float | None = None
    notes: str | None = None


class BrainNodeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    kind: BrainKind | None = None
    status: BrainStatus | None = None
    direction: BrainDirection | None = None
    timeframe: str | None = None
    session: str | None = None
    rules_text: str | None = None
    tags: list[str] | None = None
    source_type: BrainSourceType | None = None
    source_ref: str | None = None
    trade_count: int | None = Field(default=None, ge=0)
    win_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    expectancy_r: float | None = None
    profit_factor: float | None = Field(default=None, ge=0.0)
    net_return_r: float | None = None
    strength: float | None = Field(default=None, ge=0.0, le=1.0)
    pos_x: float | None = None
    pos_y: float | None = None
    notes: str | None = None


class BrainNodeResponse(BaseModel):
    brain_node_id: int
    title: str
    kind: str
    status: str
    direction: str
    timeframe: str | None = None
    session: str | None = None
    rules_text: str | None = None
    tags: list[str] = Field(default_factory=list)
    source_type: str
    source_ref: str | None = None
    trade_count: int | None = None
    win_rate: float | None = None
    expectancy_r: float | None = None
    profit_factor: float | None = None
    net_return_r: float | None = None
    strength: float
    pos_x: float | None = None
    pos_y: float | None = None
    notes: str | None = None
    created_at_utc: datetime
    updated_at_utc: datetime


class BrainLinkCreate(BaseModel):
    source_node_id: int = Field(..., ge=1)
    target_node_id: int = Field(..., ge=1)
    relation: str = Field(default="LINKS_TO", min_length=1, max_length=40)
    weight: float = Field(default=1.0, gt=0.0, le=10.0)


class BrainLinkResponse(BaseModel):
    brain_link_id: int
    source_node_id: int
    target_node_id: int
    relation: str
    weight: float
    created_at_utc: datetime


class BrainGraphResponse(BaseModel):
    nodes: list[BrainNodeResponse]
    links: list[BrainLinkResponse]
    stats: dict


class BrainPositionUpdate(BaseModel):
    pos_x: float
    pos_y: float


class BrainHarvestResponse(BaseModel):
    created_nodes: int
    updated_nodes: int
    created_links: int
    details: list[dict]
    # Same-strategy re-harvests that were NOT stronger than what is saved.
    skipped_weaker: int = 0
    # Individual winning-trade satellite nodes added by this harvest.
    winning_trades_created: int = 0
