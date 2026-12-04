from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query

from .errors import ConflictError, NotFoundError
from .models import (
    CampaignListResponse,
    AnalysisProfileCreate,
    AnalysisProfileListResponse,
    AnalysisProfileResponse,
    AnalysisProfileUpdate,
    AnalysisMethodListResponse,
    CampaignCreate,
    CampaignDetail,
    CampaignResultsSummaryResponse,
    CampaignResponse,
    CampaignStateResponse,
    CampaignSuggestionsResponse,
    CampaignTimelineResponse,
    DeviceCreate,
    DeviceLogCreate,
    DeviceLogListResponse,
    DeviceLogResponse,
    DeviceListResponse,
    DeviceResponse,
    DeviceUpdate,
    DeviceSuggestionResponse,
    LiquidCreate,
    LiquidListResponse,
    LiquidResponse,
    LiquidUpdate,
    ManualProgressionRequest,
    ManualSuggestionsCreate,
    ManualSuggestionsResponse,
    OptimizerListResponse,
    RawResultAccepted,
    RawResultCreate,
    StopCampaignRequest,
    StrategyListResponse,
    TroughRecipeResponse,
    SuggestionDetail,
)
from .service import SuggestionService


def create_app(service: SuggestionService | None = None) -> FastAPI:
    svc = service or SuggestionService()
    app = FastAPI(title="Suggestion System V1", version="0.1.0")

    def translate(exc: Exception):
        if isinstance(exc, ConflictError):
            raise HTTPException(status_code=409, detail=str(exc))
        if isinstance(exc, NotFoundError):
            raise HTTPException(status_code=404, detail=str(exc))
        raise exc

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "suggestion_v1"}

    @app.get("/v1/strategies", response_model=StrategyListResponse)
    def list_strategies():
        try:
            return svc.list_strategies()
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/optimizers", response_model=OptimizerListResponse)
    def list_optimizers():
        try:
            return svc.list_optimizers()
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/devices", response_model=DeviceListResponse)
    def list_devices(
        device_type: str | None = Query(default=None),
        include_active_campaign_summary: bool = Query(default=False),
        include_deck_status: bool = Query(default=False),
    ):
        try:
            return svc.list_devices(
                device_type=device_type,
                include_active_campaign_summary=include_active_campaign_summary,
                include_deck_status=include_deck_status,
            )
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/devices", response_model=DeviceResponse, status_code=201)
    def create_device(payload: DeviceCreate):
        try:
            return svc.create_device(payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/devices/{device_id}", response_model=DeviceResponse)
    def get_device(
        device_id: int,
        include_active_campaign_summary: bool = Query(default=False),
        include_deck_status: bool = Query(default=False),
    ):
        try:
            return svc.get_device(
                device_id,
                include_active_campaign_summary=include_active_campaign_summary,
                include_deck_status=include_deck_status,
            )
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/devices/{device_id}", response_model=DeviceResponse)
    def update_device(device_id: int, payload: DeviceUpdate):
        try:
            return svc.update_device(device_id, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/devices/{device_id}/logs", response_model=DeviceLogListResponse)
    def list_device_logs(
        device_id: int,
        log_level: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=1000),
    ):
        try:
            return svc.list_device_logs(device_id, log_level=log_level, limit=limit)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/devices/{device_id}/logs", response_model=DeviceLogResponse, status_code=201)
    def create_device_log(device_id: int, payload: DeviceLogCreate):
        try:
            return svc.create_device_log(device_id, payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/liquids", response_model=LiquidListResponse)
    def list_liquids():
        try:
            return svc.list_liquids()
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/liquids", response_model=LiquidResponse, status_code=201)
    def create_liquid(payload: LiquidCreate):
        try:
            return svc.create_liquid(payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/liquids/{liquid_id}", response_model=LiquidResponse)
    def get_liquid(liquid_id: int):
        try:
            return svc.get_liquid(liquid_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/liquids/{liquid_id}", response_model=LiquidResponse)
    def update_liquid(liquid_id: int, payload: LiquidUpdate):
        try:
            return svc.update_liquid(liquid_id, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/analysis-profiles", response_model=AnalysisProfileListResponse)
    def list_analysis_profiles(
        device_id: int | None = Query(default=None),
        liquid_id: int | None = Query(default=None),
        input_metric: str | None = Query(default=None),
        output_metric: str | None = Query(default=None),
        method_name: str | None = Query(default=None),
        is_active: bool | None = Query(default=None),
    ):
        try:
            return svc.list_analysis_profiles(
                device_id=device_id,
                liquid_id=liquid_id,
                input_metric=input_metric,
                output_metric=output_metric,
                method_name=method_name,
                is_active=is_active,
            )
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/analysis-methods", response_model=AnalysisMethodListResponse)
    def list_analysis_methods():
        try:
            return svc.list_analysis_methods()
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/analysis-profiles", response_model=AnalysisProfileResponse, status_code=201)
    def create_analysis_profile(payload: AnalysisProfileCreate):
        try:
            return svc.create_analysis_profile(payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/analysis-profiles/{analysis_profile_id}", response_model=AnalysisProfileResponse)
    def get_analysis_profile(analysis_profile_id: int):
        try:
            return svc.get_analysis_profile(analysis_profile_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.patch("/v1/analysis-profiles/{analysis_profile_id}", response_model=AnalysisProfileResponse)
    def update_analysis_profile(analysis_profile_id: int, payload: AnalysisProfileUpdate):
        try:
            return svc.update_analysis_profile(analysis_profile_id, payload.model_dump(exclude_unset=True))
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns", response_model=CampaignListResponse)
    def list_campaigns(
        status: str | None = Query(default=None),
        device_id: int | None = Query(default=None),
        liquid_id: int | None = Query(default=None),
        strategy_name: str | None = Query(default=None),
        search: str | None = Query(default=None),
        limit: int | None = Query(default=None, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
    ):
        try:
            return svc.list_campaigns(
                status=status,
                device_id=device_id,
                liquid_id=liquid_id,
                strategy_name=strategy_name,
                search=search,
                limit=limit,
                offset=offset,
            )
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/campaigns", response_model=CampaignResponse, status_code=201)
    def create_campaign(payload: CampaignCreate):
        try:
            return svc.create_campaign(payload.model_dump())
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns/{campaign_id}", response_model=CampaignDetail)
    def get_campaign(campaign_id: int):
        try:
            return svc.get_campaign(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/campaigns/{campaign_id}/start", response_model=CampaignResponse)
    def start_campaign(campaign_id: int):
        try:
            return svc.start_campaign(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/campaigns/{campaign_id}/pause", response_model=CampaignResponse)
    def pause_campaign(campaign_id: int):
        try:
            return svc.pause_campaign(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/campaigns/{campaign_id}/resume", response_model=CampaignResponse)
    def resume_campaign(campaign_id: int):
        try:
            return svc.resume_campaign(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/campaigns/{campaign_id}/stop", response_model=CampaignResponse)
    def stop_campaign(campaign_id: int, payload: StopCampaignRequest):
        try:
            return svc.stop_campaign(campaign_id, payload.reason)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/devices/{device_id}/request-suggestions", response_model=DeviceSuggestionResponse)
    def request_suggestions(device_id: int):
        try:
            return svc.request_suggestions(device_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post(
        "/v1/campaigns/{campaign_id}/manual-suggestions",
        response_model=ManualSuggestionsResponse,
        status_code=201,
    )
    def submit_manual_suggestions(campaign_id: int, payload: ManualSuggestionsCreate):
        try:
            return svc.submit_manual_suggestions(campaign_id, payload.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post(
        "/v1/campaigns/{campaign_id}/manual-progression",
        response_model=CampaignStateResponse,
    )
    def set_manual_progression(campaign_id: int, payload: ManualProgressionRequest):
        try:
            return svc.set_manual_progression(campaign_id, payload.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.post("/v1/raw-results", response_model=RawResultAccepted, status_code=202)
    def submit_raw_result(payload: RawResultCreate):
        try:
            raw_result, analyzed = svc.submit_raw_result(payload)
            return {
                "raw_result_id": raw_result["raw_result_id"],
                "suggestion_id": raw_result["suggestion_id"],
                "analysis_status": "completed" if analyzed else "queued",
            }
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/suggestions/{suggestion_id}", response_model=SuggestionDetail)
    def get_suggestion(suggestion_id: int):
        try:
            return svc.get_suggestion_detail(suggestion_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns/{campaign_id}/suggestions", response_model=CampaignSuggestionsResponse)
    def list_campaign_suggestions(
        campaign_id: int,
        stage_name: str | None = Query(default=None),
        stage_round: int | None = Query(default=None),
        status: str | None = Query(default=None),
    ):
        try:
            return svc.list_campaign_suggestions(campaign_id, stage_name=stage_name, stage_round=stage_round, status=status)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns/{campaign_id}/timeline", response_model=CampaignTimelineResponse)
    def get_campaign_timeline(campaign_id: int):
        try:
            return svc.get_campaign_timeline(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns/{campaign_id}/results-summary", response_model=CampaignResultsSummaryResponse)
    def get_campaign_results_summary(campaign_id: int):
        try:
            return svc.get_campaign_results_summary(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns/{campaign_id}/trough-recipe", response_model=TroughRecipeResponse)
    def export_trough_recipe(
        campaign_id: int,
        output_format: str = Query(default="json", alias="format"),
        include_all_liquids: bool = Query(default=False),
    ):
        try:
            return svc.export_trough_recipe(
                campaign_id,
                output_format=output_format,
                include_all_liquids=include_all_liquids,
            )
        except Exception as exc:  # pragma: no cover
            translate(exc)

    @app.get("/v1/campaigns/{campaign_id}/state", response_model=CampaignStateResponse)
    def get_campaign_state(campaign_id: int):
        try:
            return svc.get_campaign_state(campaign_id)
        except Exception as exc:  # pragma: no cover
            translate(exc)

    return app


app = create_app()
