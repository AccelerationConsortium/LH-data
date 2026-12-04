from __future__ import annotations

from fastapi import Body, FastAPI, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError

from .deck_models import (
    DeckBulkTipUpdatePayload,
    DeckBulkWellUpdatePayload,
    DeckCreatePlatePayload,
    DeckCreateTipRackPayload,
    DeckDeviceListResponse,
    DeckDeviceSnapshotResponse,
    DeckMovePlatePayload,
    DeckMoveTipRackPayload,
    DeckPlateStatus,
    DeckRemovePayload,
    DeckTipRackStatus,
    DeckTipUpdatePayload,
    DeckUpdatePlatePayload,
    DeckUpdateTipRackPayload,
    DeckWellUpdatePayload,
)
from .deck_service import DeckControlService
from .errors import ConflictError, NotFoundError


def create_deck_app(service: DeckControlService | None = None) -> FastAPI:
    svc = service or DeckControlService()
    app = FastAPI(title="Suggestion V1 Deck Inventory", version="0.1.0")

    def translate(exc: Exception):
        if isinstance(exc, ConflictError):
            raise HTTPException(status_code=409, detail=str(exc))
        if isinstance(exc, NotFoundError):
            raise HTTPException(status_code=404, detail=str(exc))
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc))
        if isinstance(exc, SQLAlchemyError):
            raise HTTPException(status_code=503, detail="Deck backend unavailable")
        raise exc

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "suggestion_v1_deck"}

    @app.get("/v1/deck/devices", response_model=DeckDeviceListResponse)
    def list_devices(eligible_only: bool = Query(default=False)):
        try:
            return svc.list_devices(eligible_only=eligible_only)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/deck/devices/{device_id}", response_model=DeckDeviceSnapshotResponse)
    def get_device(device_id: int):
        try:
            return svc.get_device(device_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/deck/devices/{device_id}/plates/{plate_id}", response_model=DeckPlateStatus)
    def get_plate(device_id: int, plate_id: int):
        try:
            return svc.get_plate(device_id, plate_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}", response_model=DeckTipRackStatus)
    def get_tip_rack(device_id: int, tip_rack_id: int):
        try:
            return svc.get_tip_rack(device_id, tip_rack_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/deck/devices/{device_id}/plates", response_model=DeckDeviceSnapshotResponse)
    def create_plate(device_id: int, payload: DeckCreatePlatePayload):
        try:
            return svc.create_plate(device_id, payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/deck/devices/{device_id}/plates/{plate_id}", response_model=DeckDeviceSnapshotResponse)
    def update_plate(device_id: int, plate_id: int, payload: DeckUpdatePlatePayload):
        try:
            return svc.update_plate(device_id, plate_id, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/deck/devices/{device_id}/plates/{plate_id}/move", response_model=DeckDeviceSnapshotResponse)
    def move_plate(device_id: int, plate_id: int, payload: DeckMovePlatePayload):
        try:
            return svc.move_plate(device_id, plate_id, payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.delete("/v1/deck/devices/{device_id}/plates/{plate_id}", response_model=DeckDeviceSnapshotResponse)
    def remove_plate(device_id: int, plate_id: int, payload: DeckRemovePayload | None = Body(default=None)):
        try:
            return svc.remove_plate(device_id, plate_id, payload.model_dump() if payload else {})
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/deck/devices/{device_id}/tip-racks", response_model=DeckDeviceSnapshotResponse)
    def create_tip_rack(device_id: int, payload: DeckCreateTipRackPayload):
        try:
            return svc.create_tip_rack(device_id, payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}", response_model=DeckDeviceSnapshotResponse)
    def update_tip_rack(device_id: int, tip_rack_id: int, payload: DeckUpdateTipRackPayload):
        try:
            return svc.update_tip_rack(device_id, tip_rack_id, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}/move", response_model=DeckDeviceSnapshotResponse)
    def move_tip_rack(device_id: int, tip_rack_id: int, payload: DeckMoveTipRackPayload):
        try:
            return svc.move_tip_rack(device_id, tip_rack_id, payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.delete("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}", response_model=DeckDeviceSnapshotResponse)
    def remove_tip_rack(device_id: int, tip_rack_id: int, payload: DeckRemovePayload | None = Body(default=None)):
        try:
            return svc.remove_tip_rack(device_id, tip_rack_id, payload.model_dump() if payload else {})
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/deck/devices/{device_id}/plates/{plate_id}/wells", response_model=DeckDeviceSnapshotResponse)
    def bulk_update_wells(device_id: int, plate_id: int, payload: DeckBulkWellUpdatePayload):
        try:
            return svc.bulk_update_wells(device_id, plate_id, [item.model_dump(exclude_unset=True) for item in payload.updates])
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/deck/devices/{device_id}/plates/{plate_id}/wells/{well_code}", response_model=DeckDeviceSnapshotResponse)
    def update_well(device_id: int, plate_id: int, well_code: str, payload: DeckWellUpdatePayload):
        try:
            return svc.update_well(device_id, plate_id, well_code, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}/tips", response_model=DeckDeviceSnapshotResponse)
    def bulk_update_tips(device_id: int, tip_rack_id: int, payload: DeckBulkTipUpdatePayload):
        try:
            return svc.bulk_update_tips(device_id, tip_rack_id, [item.model_dump(exclude_unset=True) for item in payload.updates])
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/deck/devices/{device_id}/tip-racks/{tip_rack_id}/tips/{tip_code}", response_model=DeckDeviceSnapshotResponse)
    def update_tip(device_id: int, tip_rack_id: int, tip_code: str, payload: DeckTipUpdatePayload):
        try:
            return svc.update_tip(device_id, tip_rack_id, tip_code, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    return app


app = create_deck_app()
