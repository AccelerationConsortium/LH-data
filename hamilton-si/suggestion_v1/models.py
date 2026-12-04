from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


CampaignStatus = Literal["draft", "active", "paused", "completed", "stopped", "failed"]
SuggestionStatus = Literal["available", "closed", "cancelled"]
DeckLinkStatus = Literal["linked", "serial_missing", "legacy_device_missing", "schema_unavailable", "backend_unavailable"]
DeckOccupancyType = Literal["empty", "plate", "tip_rack", "conflict"]


class CampaignCreate(BaseModel):
    name: str
    device_id: int
    liquid_id: int
    strategy_name: str
    optimizer_key: Optional[str] = None
    objective_config: Dict[str, Any] = Field(default_factory=dict)
    override_config: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class CampaignResponse(BaseModel):
    campaign_id: int
    status: CampaignStatus
    current_stage_name: Optional[str]
    current_stage_round: int


class CampaignDeviceSummary(BaseModel):
    campaign_id: int
    name: str
    strategy_name: str
    status: CampaignStatus
    current_stage_name: Optional[str]
    current_stage_round: int
    current_target_index: Optional[int] = None
    current_target_volume_ul: Optional[float] = None
    started_at: Optional[datetime] = None
    updated_at: datetime


class DeviceDeckLocationStatus(BaseModel):
    location_code: str
    occupancy_type: DeckOccupancyType
    plate_count: int = 0
    plate_id: Optional[int] = None
    barcode: Optional[str] = None
    well_count: int = 0
    empty_well_count: int = 0
    stock_well_count: int = 0
    total_volume_ul: float = 0.0
    tip_rack_count: int = 0
    tip_rack_id: Optional[int] = None
    rack_type: Optional[str] = None
    tip_count: int = 0
    used_tip_count: int = 0


class DeviceDeckStatus(BaseModel):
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
    locations: List[DeviceDeckLocationStatus] = Field(default_factory=list)


class TargetDescriptor(BaseModel):
    target_index: int
    target_volume_ul: float


class DeviceCreate(BaseModel):
    name: str
    vendor: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    device_type: str
    parameter_schema: Dict[str, Any]
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class DeviceUpdate(BaseModel):
    name: Optional[str] = None
    vendor: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    device_type: Optional[str] = None
    parameter_schema: Optional[Dict[str, Any]] = None
    metadata_json: Optional[Dict[str, Any]] = None

    @field_validator("name", "device_type", "parameter_schema", "metadata_json", mode="before")
    @classmethod
    def validate_non_nullable_fields(cls, value):
        if value is None:
            raise ValueError("field cannot be null")
        return value


class DeviceResponse(BaseModel):
    device_id: int
    name: str
    vendor: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    device_type: str
    parameter_schema: Dict[str, Any]
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    active_campaign: Optional[CampaignDeviceSummary] = None
    deck_status: Optional[DeviceDeckStatus] = None
    created_at: datetime
    updated_at: datetime


class DeviceListResponse(BaseModel):
    items: List[DeviceResponse] = Field(default_factory=list)


class LiquidCreate(BaseModel):
    name: str
    viscosity_cp: Optional[float] = None
    density_g_ml: Optional[float] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class LiquidUpdate(BaseModel):
    name: Optional[str] = None
    viscosity_cp: Optional[float] = None
    density_g_ml: Optional[float] = None
    metadata_json: Optional[Dict[str, Any]] = None

    @field_validator("name", "metadata_json", mode="before")
    @classmethod
    def validate_non_nullable_fields(cls, value):
        if value is None:
            raise ValueError("field cannot be null")
        return value


class LiquidResponse(BaseModel):
    liquid_id: int
    name: str
    viscosity_cp: Optional[float] = None
    density_g_ml: Optional[float] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class LiquidListResponse(BaseModel):
    items: List[LiquidResponse] = Field(default_factory=list)


class AnalysisProfileCreate(BaseModel):
    name: str
    liquid_id: Optional[int] = None
    device_id: Optional[int] = None
    input_metric: str
    output_metric: str
    method_name: str
    config_json: Dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True
    priority: int = 100


class AnalysisProfileUpdate(BaseModel):
    name: Optional[str] = None
    liquid_id: Optional[int] = None
    device_id: Optional[int] = None
    input_metric: Optional[str] = None
    output_metric: Optional[str] = None
    method_name: Optional[str] = None
    config_json: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None
    priority: Optional[int] = None

    @field_validator("name", "input_metric", "output_metric", "method_name", "config_json", "is_active", "priority", mode="before")
    @classmethod
    def validate_non_nullable_fields(cls, value):
        if value is None:
            raise ValueError("field cannot be null")
        return value


class AnalysisProfileResponse(BaseModel):
    analysis_profile_id: int
    name: str
    liquid_id: Optional[int] = None
    device_id: Optional[int] = None
    input_metric: str
    output_metric: str
    method_name: str
    config_json: Dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    priority: int
    created_at: datetime
    updated_at: datetime


class AnalysisProfileListResponse(BaseModel):
    items: List[AnalysisProfileResponse] = Field(default_factory=list)


class AnalysisMethodDescriptorItem(BaseModel):
    key: str
    label: str
    description: str = ""
    config_hints: List[StrategyConfigHint] = Field(default_factory=list)
    config_defaults: Dict[str, Any] = Field(default_factory=dict)


class AnalysisMethodListResponse(BaseModel):
    items: List[AnalysisMethodDescriptorItem] = Field(default_factory=list)


class CampaignDetail(CampaignResponse):
    name: str
    device_id: int
    liquid_id: int
    strategy_name: str
    optimizer_key: Optional[str] = None
    objective_config: Dict[str, Any]
    override_config: Dict[str, Any]
    state_json: Dict[str, Any]
    metadata_json: Dict[str, Any]
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    updated_at: datetime


class CampaignSummaryItem(BaseModel):
    campaign_id: int
    name: str
    device_id: int
    device_name: Optional[str] = None
    liquid_id: int
    liquid_name: Optional[str] = None
    strategy_name: str
    optimizer_key: Optional[str] = None
    status: CampaignStatus
    current_stage_name: Optional[str]
    current_stage_round: int
    current_target_index: Optional[int] = None
    current_target_volume_ul: Optional[float] = None
    round_completion: Dict[str, int]
    next_action: str
    stop_reason: Optional[str] = None
    device_has_active_campaign: bool = False
    device_active_campaign_id: Optional[int] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    updated_at: datetime


class CampaignListResponse(BaseModel):
    items: List[CampaignSummaryItem] = Field(default_factory=list)
    total: Optional[int] = None
    limit: Optional[int] = None
    offset: int = 0


class StopCampaignRequest(BaseModel):
    reason: str


ManualProgressionAction = Literal["next_round", "advance_target", "complete", "stop"]


class ManualSuggestionItem(BaseModel):
    params: Dict[str, Any]
    fixed_context: Optional[Dict[str, Any]] = None
    metadata_json: Optional[Dict[str, Any]] = None
    suggestor_type: Optional[str] = None
    result_requirements: Optional[Dict[str, Any]] = None


class ManualSuggestionsCreate(BaseModel):
    stage_name: Optional[str] = None
    stage_round: Optional[int] = Field(default=None, ge=1)
    target_index: Optional[int] = Field(default=None, ge=0)
    fixed_context: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    suggestions: List[ManualSuggestionItem] = Field(min_length=1)


class ManualSuggestionInserted(BaseModel):
    suggestion_id: int
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    fixed_context: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    params: Dict[str, Any]
    suggestor_type: str
    result_requirements: Dict[str, Any]
    status: SuggestionStatus


class ManualSuggestionsResponse(BaseModel):
    campaign_id: int
    stage_name: str
    stage_round: int
    target_index: Optional[int] = None
    suggestions: List[ManualSuggestionInserted] = Field(default_factory=list)


class ManualProgressionRequest(BaseModel):
    action: ManualProgressionAction = "next_round"
    reason: Optional[str] = None


class SuggestionView(BaseModel):
    suggestion_id: int
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    fixed_context: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    params: Dict[str, Any]
    suggestor_type: str
    result_requirements: Dict[str, Any]
    execution: Dict[str, Any] = Field(default_factory=dict)


class DeviceSuggestionResponse(BaseModel):
    device_id: int
    campaign_id: Optional[int] = None
    stage_name: Optional[str] = None
    stage_round: Optional[int] = None
    suggestions: List[SuggestionView] = Field(default_factory=list)


class RawResultCreate(BaseModel):
    suggestion_id: int
    metric: str
    value: Optional[float] = None
    unit: Optional[str] = None
    replicate_index: int = Field(ge=1)
    payload_json: Dict[str, Any] = Field(default_factory=dict)
    observed_at: datetime


class RawResultAccepted(BaseModel):
    raw_result_id: int
    suggestion_id: int
    analysis_status: Literal["queued", "completed"]


class ResultItem(BaseModel):
    raw_result_id: Optional[int] = None
    analyzed_result_id: Optional[int] = None
    metric: str
    value: Optional[float] = None
    unit: Optional[str] = None
    replicate_index: Optional[int] = None
    analysis_method: Optional[str] = None
    accepted: Optional[bool] = None
    observed_at: datetime


class SuggestionCompletion(BaseModel):
    is_complete: bool
    required_metrics_satisfied: bool
    raw_result_count: int


class CampaignSuggestionItem(BaseModel):
    suggestion_id: int
    campaign_id: int
    stage_name: str
    stage_round: int
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    fixed_context: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    params: Dict[str, Any]
    suggestor_type: str
    status: SuggestionStatus
    result_requirements: Dict[str, Any]
    created_at: datetime
    closed_at: Optional[datetime] = None
    is_complete: bool
    completion: SuggestionCompletion
    raw_result_count: int
    replicate_count: int
    mean_volume_ul: Optional[float] = None
    mean_elapsed_s: Optional[float] = None
    error_abs_ul: Optional[float] = None
    composite_score: Optional[float] = None
    verification_status: Optional[str] = None


class SuggestionDetail(BaseModel):
    suggestion_id: int
    campaign_id: int
    stage_name: str
    stage_round: int
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    fixed_context: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    params: Dict[str, Any]
    suggestor_type: str
    status: SuggestionStatus
    result_requirements: Dict[str, Any]
    raw_results: List[ResultItem]
    analyzed_results: List[ResultItem]
    completion: SuggestionCompletion


class CampaignSuggestionsResponse(BaseModel):
    campaign_id: int
    items: List[CampaignSuggestionItem] = Field(default_factory=list)


class SuggestionMetricsSummary(BaseModel):
    campaign_id: int
    suggestion_id: int
    stage_name: str
    stage_round: int
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    status: SuggestionStatus
    params: Dict[str, Any]
    fixed_context: Dict[str, Any] = Field(default_factory=dict)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    suggestor_type: str
    result_requirements: Dict[str, Any]
    created_at: datetime
    closed_at: Optional[datetime] = None
    is_complete: bool
    raw_result_count: int
    replicate_count: int
    mean_volume_ul: Optional[float] = None
    mean_elapsed_s: Optional[float] = None
    error_abs_ul: Optional[float] = None
    composite_score: Optional[float] = None
    verification_status: Optional[str] = None


class CampaignTimelineGroup(BaseModel):
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    stage_name: str
    stage_round: int
    suggestions_total: int
    suggestions_complete: int
    items: List[SuggestionMetricsSummary] = Field(default_factory=list)


class CampaignTimelineResponse(BaseModel):
    campaign_id: int
    items: List[CampaignTimelineGroup] = Field(default_factory=list)


class CampaignResultsTargetSummary(BaseModel):
    target_index: Optional[int] = None
    target_volume_ul: Optional[float] = None
    suggestions_total: int
    suggestions_complete: int
    mean_error_abs_ul: Optional[float] = None
    best_suggestion: Dict[str, Any] | None = None


class CampaignResultsSummaryResponse(BaseModel):
    campaign_id: int
    suggestions_total: int
    suggestions_complete: int
    best_suggestion: Dict[str, Any] | None = None
    targets: List[CampaignResultsTargetSummary] = Field(default_factory=list)
    items: List[SuggestionMetricsSummary] = Field(default_factory=list)


class DeviceLogCreate(BaseModel):
    log_level: Optional[str] = None
    message: str
    context_json: Dict[str, Any] = Field(default_factory=dict)


class DeviceLogResponse(BaseModel):
    log_id: int
    device_id: Optional[int] = None
    log_level: Optional[str] = None
    message: str
    context_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class DeviceLogListResponse(BaseModel):
    items: List[DeviceLogResponse] = Field(default_factory=list)


class CampaignStateResponse(BaseModel):
    campaign_id: int
    status: CampaignStatus
    strategy_name: Optional[str] = None
    current_stage_name: Optional[str]
    current_stage_round: int
    current_target_index: Optional[int] = None
    current_target_volume_ul: Optional[float] = None
    strategy_status: Dict[str, Any] | None = None
    optimizer_key: Optional[str] = None
    optimizer_status: Dict[str, Any] | None = None
    freeze_plan: Dict[str, Any] | None = None
    verification_candidate: Dict[str, Any] | None = None
    stop_reason: Optional[str] = None
    round_completion: Dict[str, int]
    next_action: str
    targets: List[TargetDescriptor] = Field(default_factory=list)
    best_candidate: Dict[str, Any] | None = None
    best_candidates_by_target: Dict[str, Any] | None = None
    accepted_candidates_by_target: Dict[str, Any] | None = None
    optimizers: Dict[str, Any] | None = None
    bo_mcp: Dict[str, Any] | None = None
    updated_at: Optional[datetime] = None


class StrategyConfigHint(BaseModel):
    key: str
    label: str
    description: str = ""
    kind: str = "string"
    default: Any = None


class StrategyDescriptorItem(BaseModel):
    key: str
    label: str
    description: str = ""
    initial_stage_name: str
    supported_stages: List[str] = Field(default_factory=list)
    optimizer_stages: List[str] = Field(default_factory=list)
    default_optimizer_key: Optional[str] = None
    supports_multi_target: bool = True
    objective_config_hints: List[StrategyConfigHint] = Field(default_factory=list)
    objective_config_defaults: Dict[str, Any] = Field(default_factory=dict)
    override_config_hints: List[StrategyConfigHint] = Field(default_factory=list)
    override_config_defaults: Dict[str, Any] = Field(default_factory=dict)


class StrategyListResponse(BaseModel):
    items: List[StrategyDescriptorItem] = Field(default_factory=list)


class OptimizerDescriptorItem(BaseModel):
    key: str
    label: str
    description: str = ""
    supported_objective_modes: List[str] = Field(default_factory=list)
    supports_resume_state: bool = True
    tags: List[str] = Field(default_factory=list)


class OptimizerListResponse(BaseModel):
    items: List[OptimizerDescriptorItem] = Field(default_factory=list)


class TroughRecipeResponse(BaseModel):
    campaign_id: int
    liquid_id: Optional[int] = None
    format: str
    row_count: int
    rows: List[Dict[str, Any]] = Field(default_factory=list)
    csv: Optional[str] = None
