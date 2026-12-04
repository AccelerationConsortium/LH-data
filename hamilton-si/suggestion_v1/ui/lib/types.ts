export type CampaignStatus = "draft" | "active" | "paused" | "completed" | "stopped" | "failed";
export type SuggestionStatus = "available" | "closed" | "cancelled";
export type DeckLinkStatus =
  | "linked"
  | "serial_missing"
  | "legacy_device_missing"
  | "schema_unavailable"
  | "backend_unavailable";
export type DeckOccupancyType = "empty" | "plate" | "tip_rack" | "conflict";
export type DeckActionStatus = "pending" | "running" | "succeeded" | "failed" | "cancelled";
export type DeckActionKind =
  | "create_plate"
  | "update_plate"
  | "move_plate"
  | "remove_plate"
  | "create_tip_rack"
  | "update_tip_rack"
  | "move_tip_rack"
  | "remove_tip_rack"
  | "update_well"
  | "bulk_update_wells"
  | "update_tip"
  | "bulk_update_tips";

export interface RoundCompletion {
  suggestions_total: number;
  suggestions_complete: number;
}

export interface CampaignSummaryItem {
  campaign_id: number;
  name: string;
  device_id: number;
  device_name?: string | null;
  liquid_id: number;
  liquid_name?: string | null;
  strategy_name: string;
  optimizer_key?: string | null;
  status: CampaignStatus;
  current_stage_name?: string | null;
  current_stage_round: number;
  current_target_index?: number | null;
  current_target_volume_ul?: number | null;
  round_completion: RoundCompletion;
  next_action: string;
  stop_reason?: string | null;
  device_has_active_campaign: boolean;
  device_active_campaign_id?: number | null;
  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  stopped_at?: string | null;
  updated_at: string;
}

export interface CampaignListResponse {
  items: CampaignSummaryItem[];
  total?: number | null;
  limit?: number | null;
  offset?: number;
}

export interface CampaignDetail {
  campaign_id: number;
  name: string;
  device_id: number;
  liquid_id: number;
  strategy_name: string;
  optimizer_key?: string | null;
  objective_config: Record<string, unknown>;
  override_config: Record<string, unknown>;
  state_json: Record<string, unknown>;
  metadata_json: Record<string, unknown>;
  status: CampaignStatus;
  current_stage_name?: string | null;
  current_stage_round: number;
  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  stopped_at?: string | null;
  updated_at: string;
}

export interface TargetDescriptor {
  target_index: number;
  target_volume_ul: number;
}

export interface CampaignStateResponse {
  campaign_id: number;
  status: CampaignStatus;
  strategy_name?: string | null;
  current_stage_name?: string | null;
  current_stage_round: number;
  current_target_index?: number | null;
  current_target_volume_ul?: number | null;
  strategy_status?: Record<string, unknown> | null;
  optimizer_key?: string | null;
  optimizer_status?: Record<string, unknown> | null;
  freeze_plan?: Record<string, unknown> | null;
  verification_candidate?: Record<string, unknown> | null;
  stop_reason?: string | null;
  round_completion: RoundCompletion;
  next_action: string;
  targets: TargetDescriptor[];
  best_candidate?: Record<string, unknown> | null;
  best_candidates_by_target?: Record<string, unknown> | null;
  accepted_candidates_by_target?: Record<string, unknown> | null;
  optimizers?: Record<string, unknown> | null;
  bo_mcp?: Record<string, unknown> | null;
  updated_at?: string | null;
}

export interface SuggestionMetricsSummary {
  campaign_id: number;
  suggestion_id: number;
  stage_name: string;
  stage_round: number;
  target_index?: number | null;
  target_volume_ul?: number | null;
  status: SuggestionStatus;
  params: Record<string, unknown>;
  fixed_context: Record<string, unknown>;
  metadata_json: Record<string, unknown>;
  suggestor_type: string;
  result_requirements: Record<string, unknown>;
  created_at: string;
  closed_at?: string | null;
  is_complete: boolean;
  raw_result_count: number;
  replicate_count: number;
  mean_volume_ul?: number | null;
  mean_elapsed_s?: number | null;
  error_abs_ul?: number | null;
  composite_score?: number | null;
  verification_status?: string | null;
}

export interface CampaignTimelineGroup {
  target_index?: number | null;
  target_volume_ul?: number | null;
  stage_name: string;
  stage_round: number;
  suggestions_total: number;
  suggestions_complete: number;
  items: SuggestionMetricsSummary[];
}

export interface CampaignTimelineResponse {
  campaign_id: number;
  items: CampaignTimelineGroup[];
}

export interface CampaignResultsTargetSummary {
  target_index?: number | null;
  target_volume_ul?: number | null;
  suggestions_total: number;
  suggestions_complete: number;
  mean_error_abs_ul?: number | null;
  best_suggestion?: SuggestionMetricsSummary | null;
}

export interface CampaignResultsSummaryResponse {
  campaign_id: number;
  suggestions_total: number;
  suggestions_complete: number;
  best_suggestion?: SuggestionMetricsSummary | null;
  targets: CampaignResultsTargetSummary[];
  items: SuggestionMetricsSummary[];
}

export interface CampaignSuggestionRow {
  suggestion_id: number;
  campaign_id?: number;
  stage_name: string;
  stage_round: number;
  target_index?: number | null;
  target_volume_ul?: number | null;
  fixed_context?: Record<string, unknown>;
  metadata_json?: Record<string, unknown>;
  params?: Record<string, unknown>;
  suggestor_type?: string;
  status: SuggestionStatus;
  created_at?: string;
  closed_at?: string | null;
  completion?: {
    is_complete: boolean;
    required_metrics_satisfied: boolean;
    raw_result_count: number;
  };
  raw_result_count?: number;
  replicate_count?: number;
  mean_volume_ul?: number | null;
  mean_elapsed_s?: number | null;
  error_abs_ul?: number | null;
  composite_score?: number | null;
  verification_status?: string | null;
}

export interface CampaignSuggestionsResponse {
  campaign_id: number;
  items: CampaignSuggestionRow[];
}

export interface SuggestionResultItem {
  raw_result_id?: number | null;
  analyzed_result_id?: number | null;
  metric: string;
  value?: number | null;
  unit?: string | null;
  replicate_index?: number | null;
  analysis_method?: string | null;
  accepted?: boolean | null;
  observed_at: string;
}

export interface SuggestionDetail {
  suggestion_id: number;
  campaign_id: number;
  stage_name: string;
  stage_round: number;
  target_index?: number | null;
  target_volume_ul?: number | null;
  fixed_context: Record<string, unknown>;
  metadata_json: Record<string, unknown>;
  params: Record<string, unknown>;
  suggestor_type: string;
  status: SuggestionStatus;
  result_requirements: Record<string, unknown>;
  raw_results: SuggestionResultItem[];
  analyzed_results: SuggestionResultItem[];
  completion: {
    is_complete: boolean;
    required_metrics_satisfied: boolean;
    raw_result_count: number;
  };
}

export interface DeckLocationEntityRef {
  entity_id: number;
  entity_type: "plate" | "tip_rack";
  label?: string | null;
  barcode?: string | null;
}

export interface DeckLocationStatus {
  location_code: string;
  occupancy_type: DeckOccupancyType;
  plate_count: number;
  plate_id?: number | null;
  barcode?: string | null;
  well_count: number;
  empty_well_count: number;
  stock_well_count: number;
  total_volume_ul: number;
  tip_rack_count: number;
  tip_rack_id?: number | null;
  rack_type?: string | null;
  tip_count: number;
  used_tip_count: number;
  active_plate?: DeckLocationEntityRef | null;
  active_tip_rack?: DeckLocationEntityRef | null;
}

export interface DeckWellStatus {
  well_code: string;
  pos_y: string;
  pos_x: number;
  volume_ul: number;
  is_stock: boolean;
  absorbance?: number | null;
}

export interface DeckPlateStatus {
  plate_id: number;
  barcode?: string | null;
  deck_location: string;
  well_count: number;
  empty_well_count: number;
  stock_well_count: number;
  total_volume_ul: number;
  layout_name: "96" | "12" | "6" | "8trough";
  wells: DeckWellStatus[];
}

export interface DeckTipStatus {
  tip_code: string;
  pos_y: string;
  pos_x: number;
  used: boolean;
}

export interface DeckTipRackStatus {
  tip_rack_id: number;
  deck_location: string;
  rack_type?: string | null;
  tip_count: number;
  used_tip_count: number;
  layout_name: "96" | "12" | "6" | "8trough";
  tips: DeckTipStatus[];
}

export interface DeckActionEvent {
  action_id: number | string;
  kind: DeckActionKind;
  status: DeckActionStatus;
  summary: string;
  detail?: string | null;
  actor?: string | null;
  request_json?: Record<string, unknown> | null;
  result_json?: Record<string, unknown> | null;
  requested_at: string;
  completed_at?: string | null;
}

export interface DeckDeviceSnapshot {
  device_id: number;
  name: string;
  serial_number?: string | null;
  model?: string | null;
  link_status: DeckLinkStatus;
  legacy_device_id?: number | null;
  locations_total: number;
  locations_occupied: number;
  plates_total: number;
  tip_racks_total: number;
  wells_total: number;
  wells_empty: number;
  stock_wells: number;
  total_volume_ul: number;
  tips_total: number;
  tips_used: number;
  locations?: DeckLocationStatus[];
  plates?: DeckPlateStatus[];
  tip_racks?: DeckTipRackStatus[];
  activity_feed?: DeckActionEvent[];
  updated_at: string;
}

export interface DeckDeviceListResponse {
  items: DeckDeviceSnapshot[];
}

export interface DeckDeviceDetailResponse extends DeckDeviceSnapshot {}

export interface DeckCreatePlatePayload {
  location_code: string;
  barcode?: string | null;
  layout_name?: "96" | "12" | "6" | "8trough";
  initial_volume_ul?: number;
  is_stock?: boolean;
  filled_wells?: string[];
  metadata_json?: Record<string, unknown>;
}

export interface DeckUpdatePlatePayload {
  location_code?: string | null;
  barcode?: string | null;
}

export interface DeckMovePlatePayload {
  location_code: string;
}

export interface DeckCreateTipRackPayload {
  location_code: string;
  rack_kind?: string | null;
  layout_name?: "96" | "12" | "6" | "8trough";
  metadata_json?: Record<string, unknown>;
}

export interface DeckUpdateTipRackPayload {
  location_code?: string | null;
  rack_kind?: string | null;
}

export interface DeckMoveTipRackPayload {
  location_code: string;
}

export interface DeckBulkWellUpdatePayload {
  updates: Array<{
    well_code?: string | null;
    pos_y?: string | null;
    pos_x?: number | null;
    volume_ul?: number | null;
    is_stock?: boolean | null;
    absorbance?: number | null;
  }>;
}

export interface DeckBulkTipUpdatePayload {
  updates: Array<{
    tip_code?: string | null;
    pos_y?: string | null;
    pos_x?: number | null;
    used: boolean;
  }>;
}

export interface DeviceActiveCampaign {
  campaign_id: number;
  name: string;
  strategy_name: string;
  status: CampaignStatus;
  current_stage_name?: string | null;
  current_stage_round: number;
  current_target_index?: number | null;
  current_target_volume_ul?: number | null;
  started_at?: string | null;
  updated_at: string;
}

export interface DeviceResponse {
  device_id: number;
  name: string;
  vendor?: string | null;
  model?: string | null;
  serial_number?: string | null;
  device_type: string;
  parameter_schema: Record<string, unknown>;
  metadata_json: Record<string, unknown>;
  active_campaign?: DeviceActiveCampaign | null;
  created_at: string;
  updated_at: string;
}

export interface DeviceListResponse {
  items: DeviceResponse[];
}

export interface LiquidResponse {
  liquid_id: number;
  name: string;
  viscosity_cp?: number | null;
  density_g_ml?: number | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface LiquidListResponse {
  items: LiquidResponse[];
}

export interface AnalysisProfileResponse {
  analysis_profile_id: number;
  name: string;
  liquid_id?: number | null;
  device_id?: number | null;
  input_metric: string;
  output_metric: string;
  method_name: string;
  config_json: Record<string, unknown>;
  is_active: boolean;
  priority: number;
  created_at: string;
  updated_at: string;
}

export interface AnalysisProfileListResponse {
  items: AnalysisProfileResponse[];
}

export interface StrategyConfigHint {
  key: string;
  label: string;
  description: string;
  kind: string;
  default: unknown;
}

export interface StrategyDescriptorItem {
  key: string;
  label: string;
  description: string;
  initial_stage_name: string;
  supported_stages: string[];
  optimizer_stages: string[];
  default_optimizer_key?: string | null;
  supports_multi_target: boolean;
  objective_config_hints: StrategyConfigHint[];
  objective_config_defaults: Record<string, unknown>;
  override_config_hints: StrategyConfigHint[];
  override_config_defaults: Record<string, unknown>;
}

export interface StrategyListResponse {
  items: StrategyDescriptorItem[];
}

export interface OptimizerDescriptorItem {
  key: string;
  label: string;
  description: string;
  supported_objective_modes: string[];
  supports_resume_state: boolean;
  tags: string[];
}

export interface OptimizerListResponse {
  items: OptimizerDescriptorItem[];
}

export interface DeviceLogResponse {
  log_id: number;
  device_id?: number | null;
  log_level?: string | null;
  message: string;
  context_json: Record<string, unknown>;
  created_at: string;
}

export interface DeviceLogListResponse {
  items: DeviceLogResponse[];
}

export interface AnalysisMethodDescriptor {
  key: string;
  label: string;
  description: string;
  config_hints: StrategyConfigHint[];
  config_defaults: Record<string, unknown>;
}

export interface AnalysisMethodListResponse {
  items: AnalysisMethodDescriptor[];
}
