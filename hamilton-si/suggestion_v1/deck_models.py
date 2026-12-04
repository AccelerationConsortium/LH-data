from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from .models import DeckLinkStatus, DeviceDeckLocationStatus


DeckActionStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
DeckActionKind = Literal[
    "create_plate",
    "update_plate",
    "move_plate",
    "remove_plate",
    "create_tip_rack",
    "update_tip_rack",
    "move_tip_rack",
    "remove_tip_rack",
    "update_well",
    "bulk_update_wells",
    "update_tip",
    "bulk_update_tips",
]
DeckLayoutName = Literal["96", "12", "6", "8trough"]


class DeckLocationEntityRef(BaseModel):
    entity_id: int
    entity_type: Literal["plate", "tip_rack"]
    label: Optional[str] = None
    barcode: Optional[str] = None


class DeckLocationStatus(DeviceDeckLocationStatus):
    active_plate: DeckLocationEntityRef | None = None
    active_tip_rack: DeckLocationEntityRef | None = None


class DeckWellStatus(BaseModel):
    well_code: str
    pos_y: str
    pos_x: int
    volume_ul: float = 0.0
    is_stock: bool = False
    absorbance: Optional[float] = None


class DeckPlateStatus(BaseModel):
    plate_id: int
    barcode: Optional[str] = None
    deck_location: str
    well_count: int = 0
    empty_well_count: int = 0
    stock_well_count: int = 0
    total_volume_ul: float = 0.0
    layout_name: DeckLayoutName = "96"
    wells: List[DeckWellStatus] = Field(default_factory=list)


class DeckTipStatus(BaseModel):
    tip_code: str
    pos_y: str
    pos_x: int
    used: bool = False


class DeckTipRackStatus(BaseModel):
    tip_rack_id: int
    deck_location: str
    rack_type: Optional[str] = None
    tip_count: int = 0
    used_tip_count: int = 0
    layout_name: DeckLayoutName = "96"
    tips: List[DeckTipStatus] = Field(default_factory=list)


class DeckActionEventResponse(BaseModel):
    action_id: int
    kind: DeckActionKind
    status: DeckActionStatus
    summary: str
    detail: Optional[str] = None
    actor: Optional[str] = None
    request_json: Dict[str, Any] = Field(default_factory=dict)
    result_json: Dict[str, Any] = Field(default_factory=dict)
    requested_at: datetime
    completed_at: Optional[datetime] = None


class DeckDeviceSnapshotResponse(BaseModel):
    device_id: int
    name: str
    serial_number: Optional[str] = None
    model: Optional[str] = None
    link_status: DeckLinkStatus
    legacy_device_id: Optional[int] = None
    locations_total: int = 0
    locations_occupied: int = 0
    plates_total: int = 0
    tip_racks_total: int = 0
    wells_total: int = 0
    wells_empty: int = 0
    stock_wells: int = 0
    total_volume_ul: float = 0.0
    tips_total: int = 0
    tips_used: int = 0
    locations: List[DeckLocationStatus] = Field(default_factory=list)
    plates: List[DeckPlateStatus] = Field(default_factory=list)
    tip_racks: List[DeckTipRackStatus] = Field(default_factory=list)
    activity_feed: List[DeckActionEventResponse] = Field(default_factory=list)
    updated_at: datetime


class DeckDeviceListResponse(BaseModel):
    items: List[DeckDeviceSnapshotResponse] = Field(default_factory=list)


class DeckCreatePlatePayload(BaseModel):
    location_code: str
    barcode: Optional[str] = None
    layout_name: DeckLayoutName = "96"
    initial_volume_ul: float = 0.0
    is_stock: bool = False
    filled_wells: List[str] = Field(default_factory=list)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class DeckUpdatePlatePayload(BaseModel):
    location_code: Optional[str] = None
    barcode: Optional[str] = None


class DeckMovePlatePayload(BaseModel):
    location_code: str


class DeckRemovePayload(BaseModel):
    reason: Optional[str] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class DeckCreateTipRackPayload(BaseModel):
    location_code: str
    rack_kind: Optional[str] = None
    layout_name: DeckLayoutName = "96"
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class DeckUpdateTipRackPayload(BaseModel):
    location_code: Optional[str] = None
    rack_kind: Optional[str] = None


class DeckMoveTipRackPayload(BaseModel):
    location_code: str


class DeckBulkWellUpdateItem(BaseModel):
    well_code: Optional[str] = None
    pos_y: Optional[str] = None
    pos_x: Optional[int] = None
    volume_ul: Optional[float] = None
    is_stock: Optional[bool] = None
    absorbance: Optional[float] = None


class DeckBulkWellUpdatePayload(BaseModel):
    updates: List[DeckBulkWellUpdateItem] = Field(default_factory=list)


class DeckWellUpdatePayload(BaseModel):
    volume_ul: Optional[float] = None
    is_stock: Optional[bool] = None
    absorbance: Optional[float] = None


class DeckBulkTipUpdateItem(BaseModel):
    tip_code: Optional[str] = None
    pos_y: Optional[str] = None
    pos_x: Optional[int] = None
    used: bool


class DeckBulkTipUpdatePayload(BaseModel):
    updates: List[DeckBulkTipUpdateItem] = Field(default_factory=list)


class DeckTipUpdatePayload(BaseModel):
    used: bool
