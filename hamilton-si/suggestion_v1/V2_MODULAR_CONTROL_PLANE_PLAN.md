# V2 Simplified Extensibility Plan

Status: Proposed rewrite  
Scope: reduce complexity while improving usability and flexibility in `suggestion_v1`  
Defaults chosen: keep `/v1` stable, keep local synchronous generation as the default, prefer explicit registration over generic plugin loading, defer distributed optimizer execution

## Why Rewrite The Plan

The original v2 plan tried to solve several different problems in one step:

- modular strategies
- modular optimizers
- remote optimizer execution
- canonical event history
- worker registration and leasing
- new `/v2` control-plane APIs

That direction is powerful, but it is also a large jump away from the current system.

Today the codebase is still centered around a very simple shape:

- one FastAPI app
- one service layer
- one repository layer
- strategies as Python classes
- Ax behind a relatively small adapter
- device polling through the existing `/v1` endpoints

The simpler v2 goal should be:

- make strategies and optimizers easier to add
- make the API easier to understand and operate
- keep state cleaner and more predictable
- preserve a straightforward local deployment model
- leave room for remote execution later without building it now

## Key Simplifications

Compared with the earlier draft, the proposed v2 intentionally removes several large concepts from the first delivery:

- no worker fleet
- no job queue
- no event-sourcing layer
- no new `/v2` external API family
- no generic runtime plugin loading
- no separate optimizer-session persistence model in phase 1

The first v2 cut is about modularity and usability, not distributed execution.

## Design Principles

- Preserve the current mental model. `SuggestionService` should remain the orchestrator for campaigns, rounds, and results.
- Separate strategy policy from optimizer implementation, but do not introduce a full distributed control plane yet.
- Prefer explicit registration and clear metadata over generic plugin discovery.
- Keep state in as few places as possible.
- Make the common local path simple; only add async/remote complexity when optimizer runtime or scale actually requires it.

## What V2 Should Be

V2 should be a lean extensibility layer on top of the current architecture, not a brand new control plane.

Core shape:

- `SuggestionService` still owns campaign progression.
- Strategies still decide stage transitions.
- Optimizers become modular components behind a small shared interface.
- Strategies may choose different optimizers for different stages or states using the same shared history model.
- `/v1` remains the primary API surface.
- Current suggestions and analyzed results remain the source data for a normalized shared history object.

This gives us better flexibility without forcing a new worker fleet, new lifecycle states, or an event-sourcing model on day one.

## What V2 Should Not Be

The following should be explicitly out of scope for the first v2 cut:

- `optimizer_workers`
- worker heartbeats and leases
- `optimizer_jobs`
- `optimizer_sessions`
- `campaign_events`
- runtime plugin loading from arbitrary packages
- a new `/v2` namespace just to support internal architecture changes
- replacing Prefect orchestration and API behavior at the same time

These may become useful later, but they should be follow-on phases, not the entry cost of modularity.

## Target Architecture

### 1. Strategy Registry

Replace the hard-coded strategy map in [service.py](service.py) with a `StrategyRegistry`.

Recommended approach:

- use explicit registration in code
- load built-in strategies at startup
- fail fast on duplicate keys
- expose strategy metadata through an API endpoint

Do not start with package scanning or entry-point discovery. That is extra machinery with limited immediate value.

New strategy addition should mean:

- add a new strategy module
- register it in one obvious place
- add tests

That is a good tradeoff between simplicity and extensibility.

### 2. Optimizer Registry

Add an `OptimizerRegistry` with the same philosophy:

- explicit built-in registrations
- small descriptors
- simple key-based lookup
- discovery endpoint for clients and operators

This is the main flexibility improvement we want. Right now Ax is effectively baked into strategy code. V2 should allow strategies to ask for an optimizer by key without knowing the underlying implementation details.

### 3. Optimizer Choice Can Depend On State

We should assume that one strategy may want different optimizers in different situations.

Examples:

- one optimizer for first-target exploration
- another optimizer for later-target transfer
- one optimizer for multi-objective search
- another optimizer for constrained fine-tuning

That means optimizer selection should not be a single hard-coded property of the strategy class.

Recommended model:

- a campaign can declare a default `optimizer_key`
- a strategy can override that choice for a given stage or state
- the service resolves the effective optimizer for the current round before candidate generation

Suggested strategy hook:

```python
def resolve_optimizer_key(
    self,
    *,
    stage_name: str,
    stage_round: int,
    objective_config: dict[str, Any],
    override_config: dict[str, Any],
    state_json: dict[str, Any],
    history: "CampaignHistory",
) -> str | None:
    ...
```

Behavior:

- return `None` for stages that do not use an optimizer
- return an optimizer key for stages that do
- allow the same strategy to switch optimizer based on target index, objective mode, or progress state

For reproducibility, the chosen optimizer key should be persisted on the generated suggestions for that round, or on a round-level record if we later add one.

### 4. Keep Strategy Lifecycle Mostly Intact

Do not replace the strategy contract with a larger planning model yet.

Keep:

- `generate_round(...)`
- `on_round_complete(...)`

This avoids a large refactor across all existing strategies.

Instead, simplify internally:

- direct/manual strategies can continue returning suggestions directly
- optimizer-driven strategies can resolve an optimizer key, then call a registered optimizer through a shared helper

This keeps the current strategy surface familiar while still decoupling policy from search implementation.

### 5. Introduce A Shared History Interface

The most important interface is not actually the optimizer itself. It is the history contract shared between service, strategy logic, and optimizer logic.

Right now the code mixes two different history shapes:

- full suggestion detail objects used for optimization input
- lighter summary history stored in `state_json` for strategy transitions

V2 should make that split explicit.

Recommended shared history model:

```python
@dataclass(frozen=True)
class MetricObservation:
    metric: str
    value: float
    unit: str | None
    replicate_index: int | None
    observed_at: datetime | None


@dataclass(frozen=True)
class HistoryObservation:
    suggestion_id: int
    campaign_id: int
    stage_name: str
    stage_round: int
    target_index: int | None
    target_volume_ul: float | None
    params: dict[str, Any]
    fixed_context: dict[str, Any]
    metrics: list[MetricObservation]
    completion_status: str
    created_at: datetime | None
    metadata: dict[str, Any]


@dataclass(frozen=True)
class CampaignHistory:
    observations: list[HistoryObservation]
```

Design rules:

- `CampaignHistory` is built by the service from suggestions + analyzed results
- it is the canonical history representation passed into strategies and optimizers
- it should preserve enough raw detail for different optimizers to derive their own features
- helper methods can provide filtered views like `completed()`, `for_stage(...)`, `for_target(...)`, or `up_to_round(...)`

This avoids every strategy or optimizer having to reinterpret repository-shaped dicts differently.

### 6. Introduce A Small Optimizer Contract

We only need one small contract for now.

Suggested shape:

- input:
  - current stage/state context
  - parameter schema
  - fixed context
  - objective config
  - override config
  - normalized history view
  - batch size
  - optimizer state
- output:
  - candidate suggestions
  - updated optimizer state
  - optional telemetry/warnings

Keep this contract small and Python-native. We do not need `RoundPlan`, `OptimizationProblem`, `OptimizationSession`, or `OptimizationResult` as separate top-level architecture concepts in phase 1.

Suggested shape:

```python
def generate_candidates(
    self,
    *,
    parameter_schema: dict[str, Any],
    fixed_context: dict[str, Any],
    objective_config: dict[str, Any],
    override_config: dict[str, Any],
    history: CampaignHistory,
    batch_size: int,
    state: dict[str, Any] | None,
) -> OptimizerOutput:
    ...
```

Every optimizer gets the same history contract. Each optimizer is responsible for selecting the slice and transformations it needs.

### 7. Normalize History Once, Then Derive Views

We do not need an append-only event table to make optimizers swappable, but we do need one correct shared history object.

For phase 1:

- reuse existing suggestion detail + analyzed result history as source data
- add one service-layer builder that converts that source data into `CampaignHistory`
- let strategies and optimizers derive filtered or summarized views from that common object
- keep strategy-specific summary history in `state_json` only as a derived convenience, not as the canonical record

That gives us optimizer portability and state-aware optimizer routing without introducing `campaign_events` and projectors.

### 8. Clean Up State Ownership Without Adding New Tables

Keep `campaigns.state_json` as the single persisted state object for now, but make it more structured.

Recommended shape:

```json
{
  "strategy": {
    "best_candidate": null,
    "history": []
  },
  "optimizers": {
    "ax": {
      "snapshot": {}
    }
  },
  "targets": [],
  "current_target_index": 0,
  "current_target_volume_ul": 1000.0
}
```

Important point:

- strategy-owned state and optimizer-owned state should be separated by namespace
- derived round summaries may live under strategy state
- canonical observation history should be rebuilt from persisted suggestions/results, not duplicated into state
- but they do not need separate database tables yet

This improves debuggability and keeps migrations smaller.

### 9. Improve Usability Through Metadata And Validation

Instead of creating a new control-plane API family, add small discovery and validation improvements to `/v1`.

Recommended additions:

- `GET /v1/strategies`
- `GET /v1/optimizers`

Recommended behavior:

- return keys, labels, descriptions, supported modes, and basic config hints
- validate `strategy_name` against the registry at campaign creation
- make optimizer choice visible in campaign state when relevant

This is a direct usability win for UI work, scripts, and operators.

### 10. Keep Local Synchronous Generation As The Default

`request-suggestions` should continue to work the same way:

- campaign is active
- current round suggestions are generated if missing
- available suggestions are returned immediately

Do not introduce queued optimizer jobs or `waiting_on_optimizer` in the initial v2 cut.

If optimizer latency becomes a real operational problem later, that is the right time to add async generation. It should not be the starting point.

### 11. Keep Deployment Local-First

The default deployment model should remain:

- API
- Postgres
- optional poller

No dedicated optimizer worker container is required for phase 1.

Prefect can remain focused on lab orchestration. We should not redesign optimizer deployment and experiment orchestration at the same time.

## Concrete Phase Plan

### Phase 1: Simplify And Modularize

This should be the actual v2 target.

Changes:

- add `StrategyRegistry`
- add `OptimizerRegistry`
- add a shared `CampaignHistory` builder and helpers
- add strategy-level optimizer resolution for stage/state-aware routing
- extract Ax usage behind a registry-backed optimizer interface
- keep strategy lifecycle methods largely unchanged
- normalize observation history once and reuse it everywhere
- namespace strategy vs optimizer state inside `state_json`
- add `/v1/strategies` and `/v1/optimizers`
- improve campaign-state visibility around current strategy/optimizer behavior

Expected benefits:

- much easier to add new optimizers
- much easier to understand what strategies are available
- smaller refactor surface
- minimal impact on the device-facing API

### Phase 2: Optional Async Generation

Only do this if synchronous optimizer execution becomes too slow.

Possible additions:

- one DB-backed `optimizer_jobs` table
- one local runner process
- campaign state may expose `waiting_on_optimizer`

Still defer:

- worker registration
- leases
- multi-host scheduling

### Phase 3: Distributed Optimizer Workers

Only do this if we truly need remote CPU/GPU hosts.

Possible additions:

- `optimizer_workers`
- heartbeats and claim leases
- separate optimizer session storage if `state_json` becomes too large
- dedicated internal APIs for worker control

This is the stage where the earlier control-plane ideas become justified.

## Public API Direction

Keep existing endpoints stable:

- `POST /v1/devices/{device_id}/request-suggestions`
- `POST /v1/raw-results`
- existing campaign endpoints

Add only small, high-value discovery endpoints in phase 1:

- `GET /v1/strategies`
- `GET /v1/optimizers`

Keep `CampaignCreate.strategy_name` as a registry key. There is no need to rename it yet.

Avoid a new `/v2` namespace unless we introduce a genuinely different external contract later.

## Migration Guidance

The migration should be implementation-first, not schema-first.

Recommended order:

1. Add registries while preserving current behavior.
2. Build `CampaignHistory` from existing suggestion/result rows.
3. Move Ax access behind the optimizer interface.
4. Update strategies one by one to resolve optimizer keys and use the registry.
5. Restructure `state_json` with compatibility helpers.
6. Add discovery endpoints and campaign-state improvements.

This keeps the system runnable throughout the transition.

## Test Plan

### Registry Tests

- built-in strategies are registered
- built-in optimizers are registered
- duplicate keys fail fast
- discovery endpoints return expected metadata

### Strategy Compatibility Tests

- existing strategies still generate rounds correctly
- existing stage transitions still work
- campaign start and request-suggestions behavior stays intact

### Optimizer Contract Tests

- Ax-backed optimizer generates candidates from normalized history
- optimizer state is stored and restored through the new state namespace
- optimizer implementations can be swapped without changing service wiring
- the same strategy can select different optimizers in different states using the same history object

### API Regression Tests

- current `/v1` request/submit flow still works end-to-end
- campaign state remains consistent
- discovery endpoints improve operator visibility without breaking clients

## Summary

The right v2 is not a full modular control plane yet.

The right v2 is:

- a cleaner registry-based architecture
- a small optimizer abstraction
- better metadata and discoverability
- clearer state boundaries
- the same simple `/v1` operating model

That path reduces complexity immediately, improves usability for both developers and operators, and still leaves a clean upgrade path to async or remote optimizer execution if we later prove that we need it.
