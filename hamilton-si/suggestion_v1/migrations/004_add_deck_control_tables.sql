CREATE TABLE IF NOT EXISTS opt_v2.deck_control_state (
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

CREATE TABLE IF NOT EXISTS opt_v2.deck_action_log (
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
