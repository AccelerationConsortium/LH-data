# `suggestion_v1` UI

This directory now contains a hand-scaffolded Next.js App Router website for `suggestion_v1`.

## What is implemented

- `/campaigns`
  - live polling dashboard
  - status filters and search
  - campaign progress table
- `/campaigns/new`
  - campaign creation form
  - strategy-driven config fields
  - advanced JSON editors
  - optional auto-start
- `/campaigns/[campaignId]`
  - campaign control actions
  - live state, timeline, and results summary
  - current-round suggestion table
  - suggestion detail inspection
  - optimizer, BO-MCP, and config panels
- `/resources/devices`
  - create and edit devices
  - quick jump to device logs
- `/resources/liquids`
  - create and edit liquids
- `/resources/analysis-profiles`
  - create and edit analysis profiles
  - uses `GET /v1/analysis-methods`
- `/resources/devices/[deviceId]/logs`
  - poll and add device logs
- `/deck`
  - read-only deck fleet monitoring
  - separate deck API/proxy
- `/deck/[deviceId]`
  - deck inventory surface
  - plate and tip-rack mutation
  - per-well and per-tip edits

## API Integration Model

The browser never talks directly to the FastAPI service.

Instead:

- the website calls `app/api/suggestion/[...path]/route.ts`
- that proxy forwards requests to the existing FastAPI API
- the FastAPI layer remains the only backend integration point
- deck inventory requests use `app/api/deck/[...path]/route.ts`
- that proxy forwards requests to the deck API base

This keeps the website API-only and avoids direct database access.

Server-side env:

- `SUGGESTION_API_BASE=http://127.0.0.1:8010`
- `DECK_API_BASE=http://127.0.0.1:8020`

See [.env.example](.env.example).

## Theme and Design

The app ships with:

- light and dark theme support
- a dense lab-console layout
- teal and amber accents instead of generic purple SaaS styling
- responsive behavior for desktop and smaller screens

The design tokens live in [app/globals.css](app/globals.css).

## Notable Backend Endpoints Used

- `GET /v1/campaigns`
- `POST /v1/campaigns`
- `GET /v1/campaigns/{id}`
- `GET /v1/campaigns/{id}/state`
- `GET /v1/campaigns/{id}/timeline`
- `GET /v1/campaigns/{id}/results-summary`
- `GET /v1/campaigns/{id}/suggestions`
- `GET /v1/suggestions/{id}`
- `POST /v1/campaigns/{id}/start`
- `POST /v1/campaigns/{id}/pause`
- `POST /v1/campaigns/{id}/resume`
- `POST /v1/campaigns/{id}/stop`
- `GET /v1/devices`
- `POST /v1/devices`
- `PATCH /v1/devices/{id}`
- `GET /v1/devices/{id}/logs`
- `POST /v1/devices/{id}/logs`
- `GET /v1/liquids`
- `POST /v1/liquids`
- `PATCH /v1/liquids/{id}`
- `GET /v1/analysis-profiles`
- `POST /v1/analysis-profiles`
- `PATCH /v1/analysis-profiles/{id}`
- `GET /v1/analysis-methods`
- `GET /v1/strategies`
- `GET /v1/optimizers`
- `GET /v1/deck/devices`
- `GET /v1/deck/devices/{id}`
- `POST /v1/deck/devices/{id}/plates`
- `PATCH /v1/deck/devices/{id}/plates/{plateId}`
- `POST /v1/deck/devices/{id}/plates/{plateId}/move`
- `DELETE /v1/deck/devices/{id}/plates/{plateId}`
- `POST /v1/deck/devices/{id}/tip-racks`
- `PATCH /v1/deck/devices/{id}/tip-racks/{tipRackId}`
- `POST /v1/deck/devices/{id}/tip-racks/{tipRackId}/move`
- `DELETE /v1/deck/devices/{id}/tip-racks/{tipRackId}`
- `PATCH /v1/deck/devices/{id}/plates/{plateId}/wells`
- `PATCH /v1/deck/devices/{id}/plates/{plateId}/wells/{wellCode}`
- `PATCH /v1/deck/devices/{id}/tip-racks/{tipRackId}/tips`
- `PATCH /v1/deck/devices/{id}/tip-racks/{tipRackId}/tips/{tipCode}`

## Run Notes

Expected commands once Node is available:

```bash
cd suggestion_v1/ui
cp .env.example .env.local
npm install
npm run dev
```

## Current Limitation

This repo environment did not have `node` or `npm` available during implementation, so the website source was scaffolded and reviewed manually but not built locally yet.
- Resource admin pages for devices, liquids, analysis profiles, and device logs

Visual tone:
- precise
- calm
- technical
- trustworthy
- high information density

Avoid:
- playful startup visuals
- oversized hero sections
- empty whitespace-heavy cards
- purple-on-white defaults

Emphasize:
- status clarity
- clear hierarchy
- tables plus charts together
- operators making real decisions
```

## Implementation Phases

### Phase 1

- scaffold Next.js app
- add global layout
- add API client modules
- build `/campaigns`

### Phase 2

- build `/campaigns/[campaignId]`
- wire state, timeline, and results summary polling
- add start/pause/resume/stop controls

### Phase 3

- build `/campaigns/new`
- consume strategy setup metadata
- add advanced editors for `objective_config`, `override_config`, and `metadata_json`

### Phase 4

- build resources pages
- add log views
- polish empty/loading/error states

### Phase 5

- add deployment wiring
- optionally add auth
- optimize polling and caching

## Backend Notes To Keep In Mind

Already available:

- campaign list
- resume endpoint
- timeline endpoint
- results summary endpoint
- enriched campaign state
- device logs
- strategy setup metadata

Still likely useful later:

- lighter-weight dashboard summary path for heavy polling
- campaign-scoped event/audit stream
- same-origin proxy or CORS strategy for the website
