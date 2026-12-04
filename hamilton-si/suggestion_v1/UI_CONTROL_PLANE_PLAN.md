# UI Control Plane Plan For `suggestion_v1`

## Current Status

The backend has moved forward since this note was first written.

Already implemented:

- `GET /v1/campaigns`
- `POST /v1/campaigns/{campaign_id}/resume`
- `GET /v1/campaigns/{campaign_id}/timeline`
- `GET /v1/campaigns/{campaign_id}/results-summary`
- enriched `GET /v1/campaigns/{campaign_id}/state`
- `GET|POST /v1/devices/{device_id}/logs`
- setup/admin APIs for `devices`, `liquids`, and `analysis_profiles`
- strategy descriptor setup metadata for campaign forms

Still worth addressing:

- a lighter-weight campaign list path for aggressive dashboard polling
- a true campaign-scoped event/audit stream if operators need lifecycle history beyond derived timeline data
- the actual frontend implementation described in [ui/README.md](ui/README.md)

## Current Backend Shape

`suggestion_v1` already has a solid orchestration core for a UI to sit on top of:

- FastAPI app with `/v1` endpoints for strategy discovery, optimizer discovery, campaign create/get/start/pause/stop, suggestion fetch, raw-result submission, suggestion detail, campaign suggestions, campaign state, and read/write operations for `devices`, `liquids`, and `analysis_profiles`.
- Service-layer orchestration in [service.py](service.py) that owns campaign progression, round generation, result ingestion, stage transitions, and optimizer progress tracking.
- Postgres schema in [schema.sql](schema.sql) with tables for `campaigns`, `suggestions`, `raw_results`, `analyzed_results`, `devices`, `liquids`, `analysis_profiles`, and `device_logs`.
- Strategy and optimizer registries that already expose descriptors for discovery.
- State objects that already contain useful UI data like `current_target_index`, `current_target_volume_ul`, `best_candidate`, `best_candidates_by_target`, `optimizers`, `freeze_plan`, and `verification_candidate`.

That means the hard part is not campaign logic. The main missing piece is an operator-facing control plane surface and a few API endpoints that make that surface efficient.

## What The UI Should Cover

The UI should be organized around four operator jobs:

1. Visualize overall system state.
2. Set up and start campaigns.
3. Control running campaigns.
4. Monitor round-by-round progress and results.

Recommended screens:

### 1. Campaign Dashboard

Purpose: show all campaigns across devices at a glance.

Each row/card should show:

- campaign name and id
- device and liquid
- strategy and optimizer
- status
- current stage and round
- current target index and target volume
- round completion counts
- started/completed/stopped timestamps
- stop reason if present
- whether the device already has an active campaign

### 2. Campaign Detail

Purpose: be the main operating page for one campaign.

Panels to include:

- campaign summary header
- state snapshot
- target progress strip for multi-target campaigns
- stage/round timeline
- current round suggestion table
- suggestion detail drawer with params, raw results, analyzed results, completion, and metadata
- best-candidate summary
- optimizer telemetry panel
- BO-MCP linkage panel when relevant

### 3. Campaign Setup

Purpose: create a new campaign without hand-writing JSON.

The form should support:

- choosing device
- choosing liquid
- choosing strategy
- optionally choosing optimizer
- entering target volume(s)
- editing `override_config`
- editing `metadata_json`
- previewing the device parameter schema
- previewing the strategy descriptor

For the first pass, `objective_config`, `override_config`, and `metadata_json` can be advanced JSON editors with helper defaults instead of a fully schema-driven form builder.

### 4. Resource Admin

Purpose: manage the data campaigns depend on.

Subpages:

- devices
- liquids
- analysis profiles
- device logs

This area is already partly supported because the current API exposes list/create/update endpoints for `devices`, `liquids`, and `analysis_profiles`. That means a setup/admin UI can start sooner than expected.

## What The Backend Already Supports Well

These existing endpoints are directly useful to a UI:

- `GET /v1/strategies`
- `GET /v1/optimizers`
- `GET /v1/devices`
- `POST /v1/devices`
- `GET /v1/devices/{device_id}`
- `PATCH /v1/devices/{device_id}`
- `GET /v1/liquids`
- `POST /v1/liquids`
- `GET /v1/liquids/{liquid_id}`
- `PATCH /v1/liquids/{liquid_id}`
- `GET /v1/analysis-profiles`
- `POST /v1/analysis-profiles`
- `GET /v1/analysis-profiles/{analysis_profile_id}`
- `PATCH /v1/analysis-profiles/{analysis_profile_id}`
- `POST /v1/campaigns`
- `GET /v1/campaigns/{campaign_id}`
- `POST /v1/campaigns/{campaign_id}/start`
- `POST /v1/campaigns/{campaign_id}/pause`
- `POST /v1/campaigns/{campaign_id}/stop`
- `GET /v1/campaigns/{campaign_id}/state`
- `GET /v1/campaigns/{campaign_id}/suggestions`
- `GET /v1/suggestions/{suggestion_id}`

The most UI-friendly existing response is the campaign state endpoint because it already returns:

- campaign status
- stage and round
- target index and volume
- strategy status
- active optimizer key
- optimizer progress
- freeze plan
- verification candidate
- stop reason
- round completion
- next action

## Gaps That Block A Real UI

### 1. No Campaign List Endpoint

There is no `GET /v1/campaigns` endpoint today.

Without that, a dashboard cannot list campaigns or filter by:

- status
- device
- liquid
- strategy
- active vs completed

### 2. Resource Setup APIs Exist, But Campaign Setup Still Needs Better UI Contracts

The code now exposes device, liquid, and analysis-profile list/create/update APIs, which is a strong base for setup screens.

What is still missing for a smooth campaign-setup UI is:

- a campaign list endpoint for linking and reuse
- strategy-specific form metadata
- objective-config helper schemas
- override-config helper schemas
- stronger backend validation/error messages for invalid campaign config combinations

### 3. No Good “Timeline” Endpoint

`GET /v1/campaigns/{campaign_id}/suggestions` only returns a light summary list.

It does not include:

- params
- suggestion metadata
- raw/analyzed results
- completion details
- grouped stage/round structure

So the UI would have to do:

1. fetch campaign suggestion summaries
2. fetch each suggestion detail one by one

That creates an avoidable N+1 pattern.

### 4. Pause Exists, But Resume Does Not

There is a `pause_campaign()` path, but there is no dedicated `resume_campaign()` API.

More importantly, the current `start_campaign()` path resets:

- `current_stage_name` to the strategy initial stage
- `current_stage_round` to `1`

That means a UI should not treat `start` as a safe resume action for paused campaigns without backend changes.

### 5. Campaign State Is Useful But Still Too Opaque

The state endpoint is good for control logic, but it does not give the UI several things it would want directly:

- target list
- accepted candidates by target
- best candidate by target
- richer optimizer telemetry
- stage history
- aggregate result metrics

Some of that data lives in `state_json`, but the UI should not have to understand every strategy’s private state shape directly.

### 6. No Log/Event API

There is a `device_logs` table in the schema, but no API for reading or writing logs.

For monitoring, we likely want either:

- device logs surfaced in the UI, or
- a new campaign event stream/table, or
- both

### 7. No Polling/Streaming Contract For Live Views

For a first version, polling is fine.

But we need at least one of:

- stable `updated_at` fields on response models
- a summary endpoint designed for polling
- SSE/WebSocket later for near-real-time updates

## Recommended API Additions

These would unlock a strong v1 control plane without changing the core orchestration model.

### Dashboard APIs

- `GET /v1/campaigns`
  - filter by `status`, `device_id`, `liquid_id`, `strategy_name`
  - return summary rows with current progress fields

- extend `GET /v1/devices`
  - optionally include active campaign summary if present

### Campaign Detail APIs

- `GET /v1/campaigns/{campaign_id}/timeline`
  - grouped by target, stage, and round
  - include suggestion params, metadata, completion, and summarized result metrics

- `GET /v1/campaigns/{campaign_id}/results-summary`
  - aggregate metrics for charts and KPIs

- `GET /v1/campaigns/{campaign_id}/state`
  - keep this, but extend the response with `targets`, `best_candidate`, `best_candidates_by_target`, `accepted_candidates_by_target`, and `updated_at`

### Control APIs

- `POST /v1/campaigns/{campaign_id}/resume`
  - resumes from current stage/round/state instead of resetting

- `POST /v1/campaigns/{campaign_id}/cancel-suggestion`
  - optional, only if operators need to invalidate a suggestion

### Setup/Admin APIs

- keep existing device/liquid/analysis-profile create and patch APIs
- optionally add delete/archive semantics later if operators need lifecycle management

If we want to keep write access narrow in the first iteration, these admin endpoints can wait until after the read-only dashboard and campaign setup flow.

## UI Architecture Recommendation

Because there is no existing frontend stack in this repo, I would build a small dedicated SPA instead of mixing UI logic into Python templates.

Recommended shape:

- new frontend package under `suggestion_v1/ui/`
- TypeScript SPA
- built static bundle served by FastAPI under something like `/control`
- API continues to live under `/v1`

Why this fits well:

- the UI will have dense stateful interactions
- campaign detail needs tables, filters, charts, drawers, and polling
- setup forms will benefit from client-side validation and dynamic form sections
- it keeps the current FastAPI app as the single deployment unit

If we want the absolute fastest MVP with no Node toolchain, a server-rendered FastAPI + Jinja + HTMX UI could work, but I would treat that as a speed tradeoff, not the best long-term control plane.

## Proposed Frontend Information Architecture

### Route: `/control/campaigns`

Read-only dashboard with:

- filters
- campaign table
- status badges
- “open campaign” action
- “create campaign” action

### Route: `/control/campaigns/new`

Campaign setup flow:

- select device/liquid/strategy
- select optimizer when applicable
- enter target volume(s)
- advanced config editors
- dry-run validation block
- create button
- start-now toggle

### Route: `/control/campaigns/:campaignId`

Main campaign operating page:

- overview
- stage progress
- target tabs
- round timeline
- current suggestions
- results charts
- start/pause/stop/resume controls

### Route: `/control/resources`

Tabs:

- devices
- liquids
- analysis profiles
- logs

## Data Shapes The UI Will Need

The frontend should not parse arbitrary internal state if we can avoid it.

I would expose normalized shapes for:

- campaign summary
- campaign timeline item
- suggestion summary with computed result metrics
- best candidate summary
- optimizer progress snapshot
- BO-MCP linkage info

Useful computed fields to return from the backend:

- `mean_volume_ul`
- `mean_elapsed_s`
- `error_abs_ul`
- `composite_score`
- `replicate_count`
- `is_complete`
- `verification_status`

The strategy layer already computes most of this logic in helpers like `summarize_suggestion()`, so the UI should consume those summaries rather than reimplement them.

## Suggested Implementation Phases

### Phase 1: Backend Read APIs For UI

Add:

- `GET /v1/campaigns`
- `GET /v1/campaigns/{campaign_id}/timeline`
- richer `GET /v1/campaigns/{campaign_id}/state`

Goal: support a read-only UI first.

### Phase 2: Read-Only Dashboard And Campaign Detail UI

Build:

- dashboard page
- campaign detail page
- polling loop for state/timeline refresh

Goal: operators can monitor everything before we add write-heavy forms.

### Phase 3: Setup And Control Flows

Add:

- campaign creation page
- start/pause/stop controls
- dedicated `resume` backend path

Goal: fully operate campaigns from the UI.

### Phase 4: Resource Management And Logs

Add:

- devices/liquids/analysis profile admin pages
- device log views
- optional note/event stream

### Phase 5: Live Updates And Hardening

Add:

- SSE for live updates
- auth if needed
- audit logging
- Docker multi-stage build for frontend assets

## Recommended Backend Touch Points

Most likely files to extend:

- [api.py](api.py)
- [models.py](models.py)
- [service.py](service.py)
- [repository.py](repository.py)
- [schema.sql](schema.sql) if we add campaign events or more audit support
- [Dockerfile](Dockerfile) and [docker-compose.yml](docker-compose.yml) if we bundle a frontend build into the API image

## Immediate Recommendation

The best near-term path is:

1. Add read-only list and timeline APIs.
2. Build a read-only dashboard and campaign detail UI.
3. Add explicit resume semantics and setup/admin APIs after the monitoring surface is working.

That sequence keeps risk low because we avoid changing the campaign engine until we have visibility into how operators actually use it.
