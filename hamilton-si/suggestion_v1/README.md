# suggestion_v1

Fresh implementation of the new suggestion system, isolated from the legacy Prefect orchestration stack.

## Current scope

- PostgreSQL schema for `opt_v2`
- SQLAlchemy Core repository layer
- Service layer for campaigns, suggestion pulling, raw-result ingestion, and campaign state tracking
- Minimal FastAPI app exposing the initial `/v1` endpoints
- External Postgres-friendly env loading and bootstrap helpers
- Strategy-driven stage transitions
- Registry-backed strategy and optimizer discovery
- Shared campaign-history interface for optimizer-driven stages
- Separate deck inventory runtime wiring with its own service port and legacy/LH DB settings

## Currently implemented strategies

- `bayesian_only`
- `bo_mcp_only`
- `bo_mcp_target_matching`
- `budgeted_sobol_bayesian_verification`
- `manual_input`
- `screening_only`
- `random_all_params`
- `screening_then_bayesian`
- `screening_calibration_bayesian`
- `screening_calibration_bayesian_validation`
- `calibration_modular_v2_like`
- `multi_target_bayesian_verified`

The `bayesian` stage uses Ax-backed search over:
- `volume_error_abs_ul`
- `elapsed_s`

The `bo_mcp_only` strategy uses a remote BO-MCP service over MCP/SSE:
- the optimizer acts as an MCP adapter to BO-MCP's `bo_create_campaign`, `bo_generate_suggestions`, `bo_list_campaigns`, and `bo_submit_results` tools
- BO-MCP owns optimizer state remotely
- single-objective mode minimizes `volume_error_abs_ul`
- multi-objective mode minimizes `volume_error_abs_ul` and `elapsed_s`
- local analyzed results sent upstream are still based on `volume_ul` and `elapsed_s`; `volume_error_abs_ul` is derived locally from the target volume before submission
- BO-MCP campaign linkage is stored in `campaigns.metadata_json`
- per-suggestion BO-MCP provenance is stored in `suggestions.metadata_json`
- local optimizer progress is stored in `campaigns.state_json`

`bo_mcp_target_matching` is a target-first BO-MCP variant:
- by default it optimizes only `volume_error_abs_ul`, so the search is driven toward the requested `target_volume_ul`
- `elapsed_s` can still be submitted and stored locally
- you can still opt into BO-MCP multi-objective behavior by overriding `bo_mcp.objective_mode`

`budgeted_sobol_bayesian_verification` defaults to:
- 8 suggestions per round
- 96 total suggestions
- round 1 as Sobol
- rounds 2-11 as optimizer-driven exploration
- round 12 as 4 top candidates duplicated twice each

`manual_input` is a no-optimizer strategy where an operator authors every
suggestion through the API instead of relying on Bayesian optimization or
screening generators:

- the strategy uses a single stage named `manual` with monotonically
  increasing rounds
- on campaign start the active round is empty; the operator pushes one or
  more suggestions through `POST /v1/campaigns/{campaign_id}/manual-suggestions`
- the LH submits raw results normally through `POST /v1/raw-results`; the
  system marks the round complete when every suggestion has its required
  metrics
- the operator controls round and target transitions through
  `POST /v1/campaigns/{campaign_id}/manual-progression`. Supported actions:
  - `next_round` (default): start a new manual round on the same target
  - `advance_target`: move to the next target's first manual round (or
    complete the campaign when on the last target)
  - `complete`: finish the campaign on the next round-close
  - `stop`: stop the campaign on the next round-close, optionally with a
    `reason`
- `next_action` in the campaign-state payload reports
  `wait_for_manual_input` whenever the current round has no suggestions
  posted yet, so external schedulers can poll for the right state instead
  of needing a separate flag store

Example manual-input flow:

```bash
# create + start a manual_input campaign
curl -X POST http://localhost:8010/v1/campaigns -H 'content-type: application/json' \
  -d '{
    "name": "manual-demo",
    "device_id": 1,
    "liquid_id": 1,
    "strategy_name": "manual_input",
    "objective_config": {"target_volume_ul": 100.0}
  }'
curl -X POST http://localhost:8010/v1/campaigns/<id>/start

# push two manual suggestions for the current round
curl -X POST http://localhost:8010/v1/campaigns/<id>/manual-suggestions \
  -H 'content-type: application/json' \
  -d '{
    "suggestions": [
      {"params": {"flow_rate_aspirate": 120.0, "overaspirate_vol": 1.5}},
      {"params": {"flow_rate_aspirate": 140.0, "overaspirate_vol": 2.5}}
    ]
  }'

# (LH submits raw results via POST /v1/raw-results as usual)

# tell the system to complete the campaign once the current round closes
curl -X POST http://localhost:8010/v1/campaigns/<id>/manual-progression \
  -H 'content-type: application/json' -d '{"action": "complete"}'
```

## Strategy and optimizer discovery

The API now exposes:

- `GET /v1/strategies`
- `GET /v1/optimizers`
- `GET|POST /v1/devices`
- `GET|PATCH /v1/devices/{device_id}`
- `GET|POST /v1/devices/{device_id}/logs`
- `GET|POST /v1/liquids`
- `GET|PATCH /v1/liquids/{liquid_id}`
- `GET|POST /v1/analysis-profiles`
- `GET|PATCH /v1/analysis-profiles/{analysis_profile_id}`
- `GET /v1/campaigns`
- `GET /v1/campaigns/{campaign_id}/timeline`
- `GET /v1/campaigns/{campaign_id}/results-summary`
- `POST /v1/campaigns/{campaign_id}/resume`
- `POST /v1/campaigns/{campaign_id}/manual-suggestions`
- `POST /v1/campaigns/{campaign_id}/manual-progression`

Strategies remain responsible for stage progression, while optimizers are selected through a shared interface. A campaign can set a default optimizer with `optimizer_key`, or by passing `override_config["optimizer.key"]`.

Strategies may also choose different optimizers for different stages or states using stage-specific override keys such as:

- `bootstrap.optimizer_key`
- `bayesian.optimizer_key`
- `bayesian.multi.optimizer_key`
- `bayesian.single.optimizer_key`

## External Postgres setup

1. Copy the example env file:
   ```bash
   cp suggestion_v1/.env.example suggestion_v1/.env
   ```
2. Fill in your external Postgres connection values.
3. Create the schema:
   ```bash
   python3 -m suggestion_v1.bootstrap_db
   ```
   If you already created the schema from an older revision, apply the migrations in `suggestion_v1/migrations/` or rebuild the schema.
4. Seed demo rows if you want a quick smoke test:
   ```bash
   python3 -m suggestion_v1.seed_demo
   ```
5. Run the API:
   ```bash
   python3 -m suggestion_v1.run_api
   ```

For BO-MCP-backed campaigns, also configure:
```bash
SUGGESTION_V1_BO_MCP_SSE_URL=http://your-bo-mcp-host:8001/sse
SUGGESTION_V1_BO_MCP_API_URL=http://your-bo-mcp-host:8000
SUGGESTION_V1_BO_MCP_API_KEY=your-api-key
```

If you already know the BO-MCP user UUID, you can skip the API bootstrap and set:

```bash
SUGGESTION_V1_BO_MCP_OWNER_ID=00000000-0000-0000-0000-000000000001
```

`SUGGESTION_V1_BO_MCP_OWNER_ID` must be a real BO-MCP user UUID. If it is omitted and `SUGGESTION_V1_BO_MCP_API_KEY` is set, `suggestion_v1` bootstraps the owner UUID from the BO-MCP service and stores it in `campaigns.metadata_json`.

### Deck inventory runtime

The deck inventory service is intended to run as a separate container from the main suggestion API. It reuses the same image but starts with a different command and port:

- main suggestion API: `python -m suggestion_v1.run_api`
- deck inventory API: `python -m suggestion_v1.run_deck_api`

The deck service expects its own host/port settings:

```bash
DECK_API_HOST=0.0.0.0
DECK_API_PORT=8020
DECK_API_BASE=http://127.0.0.1:8020
```

and its own legacy/LH database connection:

```bash
SUGGESTION_V1_LH_POSTGRES_USER=suggestion
SUGGESTION_V1_LH_POSTGRES_PASSWORD=changeme
SUGGESTION_V1_LH_POSTGRES_HOST=127.0.0.1
SUGGESTION_V1_LH_POSTGRES_PORT=5432
SUGGESTION_V1_LH_POSTGRES_DB=suggestion
```

If the deck container runs in Docker and the legacy/LH database is on the host machine, point `SUGGESTION_V1_LH_POSTGRES_HOST` at `host.docker.internal` or another reachable network hostname instead of `127.0.0.1`.

The UI should call the deck service through the browser proxy path `/api/deck`, with the Next server forwarding to `DECK_API_BASE`.

BO-MCP is optional. The Compose file does not join an external network and does not set a BO-MCP URL. If you run your own BO-MCP service, set `SUGGESTION_V1_BO_MCP_SSE_URL` and `SUGGESTION_V1_BO_MCP_API_URL` to addresses that the API container can resolve. A container cannot reach a service on the host through `127.0.0.1`.

Default API health check:
- `GET /health`

## Docker

You can run the API and a local Postgres with persistent storage via Docker Compose.

Run these commands from `suggestion_v1/`.

Start only the API container against whatever Postgres is configured in `.env`:
```bash
cd suggestion_v1
docker compose up --build suggestion_api deck_api
```

Copy `.env.example` to `.env` and set a password before starting the API. BO-MCP stays disabled until you set its URL variables.

Start the optional local Postgres with persistent storage:
```bash
cd suggestion_v1
docker compose --profile local-db up -d postgres
```

Start the full local stack:
```bash
cd suggestion_v1
API_POSTGRES_HOST=postgres
docker compose --profile local-db up --build
```

The Postgres data is stored in the named volume `suggestion_v1_postgres_data`, so the database persists across restarts.

To use the local Postgres service, set these in `.env`:
```bash
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
```

When the API runs in Docker against the local Compose Postgres, use:
```bash
API_POSTGRES_HOST=postgres
```

To use an external Postgres, point `.env` at that host instead and run only the `suggestion_api` service.

To run the deck inventory service in Docker, expose its port separately:

```bash
DECK_API_PORT=8020
docker compose up --build deck_api
```

On the very first Postgres startup, Docker initializes the database from [schema.sql](schema.sql). To seed demo rows into that local DB, run:
```bash
cd suggestion_v1
docker compose run --rm suggestion_api python -m suggestion_v1.seed_demo
```

Useful commands:
```bash
cd suggestion_v1
docker compose ps
docker compose logs -f suggestion_api
docker compose logs -f deck_api
docker compose logs -f postgres
```

To reset the local database completely, remove the volume:
```bash
cd suggestion_v1
docker compose --profile local-db down -v
```

## Result submission model

`volume_ul` and `elapsed_s` should be submitted as separate raw results and analyzed through their own analysis profiles.

Recommended pattern:
- source A submits raw metric that becomes analyzed `volume_ul`
- source B submits raw metric `elapsed_s`
- an identity analysis profile maps `elapsed_s -> elapsed_s`

Suggestions are expected to wait for all required analyzed metrics, which by default now means both:
- `volume_ul`
- `elapsed_s`

## Notes

- This package intentionally does **not** depend on the old `runs` / `measurements` model.
- `current_stage_name` and `current_stage_round` are treated as canonical; `state_json` stores strategy details and best-candidate history.
- v1 enforces a single active campaign per device.
- Environment is loaded from `suggestion_v1/.env` by default, or from `SUGGESTION_V1_ENV_FILE` if set.
- Strategies are currently **single-target-first**. Native multi-target volume support would likely require changes beyond strategy code, including objective representation, per-target state, and target-aware suggestion/result context.
