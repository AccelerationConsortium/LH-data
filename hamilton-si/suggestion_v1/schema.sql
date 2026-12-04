DROP SCHEMA IF EXISTS opt_v2 CASCADE;
CREATE SCHEMA opt_v2;

CREATE OR REPLACE FUNCTION opt_v2.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TABLE opt_v2.liquids (
  liquid_id BIGSERIAL PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  viscosity_cp NUMERIC,
  density_g_ml NUMERIC,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE opt_v2.devices (
  device_id BIGSERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  vendor TEXT,
  model TEXT,
  serial_number TEXT UNIQUE,
  device_type TEXT NOT NULL,
  parameter_schema JSONB NOT NULL,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_devices_updated_at
BEFORE UPDATE ON opt_v2.devices
FOR EACH ROW EXECUTE FUNCTION opt_v2.set_updated_at();

CREATE TABLE opt_v2.analysis_profiles (
  analysis_profile_id BIGSERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  liquid_id BIGINT REFERENCES opt_v2.liquids(liquid_id),
  device_id BIGINT REFERENCES opt_v2.devices(device_id),
  input_metric TEXT NOT NULL,
  output_metric TEXT NOT NULL,
  method_name TEXT NOT NULL,
  config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  priority INTEGER NOT NULL DEFAULT 100,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_analysis_profiles_updated_at
BEFORE UPDATE ON opt_v2.analysis_profiles
FOR EACH ROW EXECUTE FUNCTION opt_v2.set_updated_at();

CREATE INDEX idx_analysis_profiles_lookup
  ON opt_v2.analysis_profiles (is_active, input_metric, liquid_id, device_id, priority);

CREATE TABLE opt_v2.campaigns (
  campaign_id BIGSERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  device_id BIGINT NOT NULL REFERENCES opt_v2.devices(device_id),
  liquid_id BIGINT NOT NULL REFERENCES opt_v2.liquids(liquid_id),
  strategy_name TEXT NOT NULL,
  objective_config JSONB NOT NULL DEFAULT '{}'::jsonb,
  override_config JSONB NOT NULL DEFAULT '{}'::jsonb,
  state_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL DEFAULT 'draft',
  current_stage_name TEXT,
  current_stage_round INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  stopped_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (status IN ('draft', 'active', 'paused', 'completed', 'stopped', 'failed'))
);

CREATE TRIGGER trg_campaigns_updated_at
BEFORE UPDATE ON opt_v2.campaigns
FOR EACH ROW EXECUTE FUNCTION opt_v2.set_updated_at();

CREATE UNIQUE INDEX uq_campaigns_one_active_per_device
  ON opt_v2.campaigns (device_id)
  WHERE status = 'active';

CREATE INDEX idx_campaigns_device_status
  ON opt_v2.campaigns (device_id, status);

CREATE TABLE opt_v2.suggestions (
  suggestion_id BIGSERIAL PRIMARY KEY,
  campaign_id BIGINT NOT NULL REFERENCES opt_v2.campaigns(campaign_id) ON DELETE CASCADE,
  stage_name TEXT NOT NULL,
  stage_round INTEGER NOT NULL,
  target_index INTEGER,
  target_volume_ul NUMERIC,
  fixed_context JSONB NOT NULL DEFAULT '{}'::jsonb,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  params JSONB NOT NULL,
  suggestor_type TEXT NOT NULL,
  result_requirements JSONB NOT NULL,
  status TEXT NOT NULL DEFAULT 'available',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  closed_at TIMESTAMPTZ,
  CHECK (status IN ('available', 'closed', 'cancelled'))
);

CREATE INDEX idx_suggestions_campaign_round
  ON opt_v2.suggestions (campaign_id, stage_name, stage_round);

CREATE INDEX idx_suggestions_campaign_status
  ON opt_v2.suggestions (campaign_id, status);

CREATE TABLE opt_v2.raw_results (
  raw_result_id BIGSERIAL PRIMARY KEY,
  suggestion_id BIGINT NOT NULL REFERENCES opt_v2.suggestions(suggestion_id) ON DELETE CASCADE,
  metric TEXT NOT NULL,
  value NUMERIC,
  unit TEXT,
  replicate_index INTEGER NOT NULL,
  payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  observed_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (replicate_index >= 1),
  UNIQUE (suggestion_id, metric, replicate_index)
);

CREATE INDEX idx_raw_results_suggestion ON opt_v2.raw_results (suggestion_id);
CREATE INDEX idx_raw_results_metric ON opt_v2.raw_results (metric);

CREATE TABLE opt_v2.analyzed_results (
  analyzed_result_id BIGSERIAL PRIMARY KEY,
  raw_result_id BIGINT NOT NULL REFERENCES opt_v2.raw_results(raw_result_id) ON DELETE CASCADE,
  suggestion_id BIGINT NOT NULL REFERENCES opt_v2.suggestions(suggestion_id) ON DELETE CASCADE,
  metric TEXT NOT NULL,
  value NUMERIC NOT NULL,
  unit TEXT,
  replicate_index INTEGER NOT NULL,
  analysis_method TEXT NOT NULL,
  accepted BOOLEAN NOT NULL DEFAULT TRUE,
  rejection_reason TEXT,
  observed_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (replicate_index >= 1),
  UNIQUE (raw_result_id, metric, analysis_method)
);

CREATE INDEX idx_analyzed_results_suggestion ON opt_v2.analyzed_results (suggestion_id);
CREATE INDEX idx_analyzed_results_metric ON opt_v2.analyzed_results (metric, accepted);

CREATE TABLE opt_v2.device_logs (
  log_id BIGSERIAL PRIMARY KEY,
  device_id BIGINT REFERENCES opt_v2.devices(device_id),
  log_level TEXT,
  message TEXT NOT NULL,
  context_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE opt_v2.deck_control_state (
  suggestion_device_id BIGINT PRIMARY KEY REFERENCES opt_v2.devices(device_id) ON DELETE CASCADE,
  mode TEXT NOT NULL DEFAULT 'monitor',
  active_work_plate_id BIGINT,
  active_stock_plate_id BIGINT,
  active_tip_rack_id BIGINT,
  locked BOOLEAN NOT NULL DEFAULT FALSE,
  notes TEXT,
  metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE opt_v2.deck_action_log (
  action_id BIGSERIAL PRIMARY KEY,
  suggestion_device_id BIGINT NOT NULL REFERENCES opt_v2.devices(device_id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  summary TEXT NOT NULL,
  detail TEXT,
  actor TEXT,
  request_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  result_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);
