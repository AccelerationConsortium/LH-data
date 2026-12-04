"use client";

import { useEffect, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, JsonPanel, MetricTile, ProgressRail, SectionCard, StatusBadge } from "@/components/ui-kit";
import { SuggestionMeasurementTable } from "@/components/campaigns/suggestion-measurements";
import {
  campaignAction,
  getCampaign,
  getCampaignResultsSummary,
  getCampaignState,
  getCampaignTimeline,
  getLiquid,
  getSuggestionDetail,
  listAnalysisProfiles,
  listCampaignSuggestions,
  stopCampaign,
} from "@/lib/api";
import { formatRelativeNumber, formatTimestamp } from "@/lib/format";
import {
  CampaignResultsSummaryResponse,
  CampaignSuggestionRow,
  CampaignTimelineGroup,
  SuggestionMetricsSummary,
} from "@/lib/types";

function paramsSummary(params?: Record<string, unknown>) {
  if (!params) {
    return "No params";
  }
  return Object.entries(params)
    .slice(0, 3)
    .map(([key, value]) => `${key}:${String(value)}`)
    .join(" · ");
}

interface VolumePlotPoint {
  id: string;
  label: string;
  stage_name: string;
  stage_round: number;
  target_volume_ul: number;
  mean_volume_ul: number;
  replicate_count: number;
  suggestion_id: number;
}

function buildVolumePlotPoints(
  results: CampaignResultsSummaryResponse | null,
  timeline: CampaignTimelineGroup[],
  currentTargetIndex?: number | null,
): VolumePlotPoint[] {
  if (!results) {
    return [];
  }
  const orderedGroups = timeline.filter((group) => currentTargetIndex == null || group.target_index === currentTargetIndex);
  const stageOrder = new Map<string, number>();
  orderedGroups.forEach((group, index) => {
    stageOrder.set(`${group.stage_name}:${group.stage_round}`, index);
  });
  const filtered = results.items
    .filter((item) => item.is_complete && item.mean_volume_ul != null && item.target_volume_ul != null)
    .filter((item) => currentTargetIndex == null || item.target_index === currentTargetIndex)
    .sort((left, right) => {
      const leftStageKey = `${left.stage_name}:${left.stage_round}`;
      const rightStageKey = `${right.stage_name}:${right.stage_round}`;
      const leftStageRank = stageOrder.get(leftStageKey) ?? Number.MAX_SAFE_INTEGER;
      const rightStageRank = stageOrder.get(rightStageKey) ?? Number.MAX_SAFE_INTEGER;
      if (leftStageRank !== rightStageRank) {
        return leftStageRank - rightStageRank;
      }
      if (left.stage_round !== right.stage_round) {
        return left.stage_round - right.stage_round;
      }
      return left.suggestion_id - right.suggestion_id;
    });

  return filtered.map((item) => ({
    id: `${item.suggestion_id}`,
    label: `${Math.max(item.replicate_count, 1)}x`,
    stage_name: item.stage_name,
    stage_round: item.stage_round,
    target_volume_ul: Number(item.target_volume_ul),
    mean_volume_ul: Number(item.mean_volume_ul),
    replicate_count: Math.max(item.replicate_count, 1),
    suggestion_id: item.suggestion_id,
  }));
}

function stageAccent(stageName: string): string {
  const palette = [
    "#45d2c3",
    "#ffb866",
    "#77c0ff",
    "#ff8db3",
    "#9fdb7d",
  ];
  let hash = 0;
  for (let index = 0; index < stageName.length; index += 1) {
    hash = (hash * 31 + stageName.charCodeAt(index)) >>> 0;
  }
  return palette[hash % palette.length];
}

function VolumeProgressChart({
  points,
  timeline,
  targetIndex,
}: {
  points: VolumePlotPoint[];
  timeline: CampaignTimelineGroup[];
  targetIndex?: number | null;
}) {
  if (!points.length) {
    return (
      <div className="empty-state">
        <h3>Volume trend not ready</h3>
        <p>Once analyzed volume results are available, this chart will show how each stage moves toward the target.</p>
      </div>
    );
  }

  const width = 960;
  const height = 280;
  const padding = { top: 24, right: 24, bottom: 46, left: 56 };
  const values = points.flatMap((point) => [point.mean_volume_ul, point.target_volume_ul]);
  const minValue = Math.min(...values);
  const maxValue = Math.max(...values);
  const spread = Math.max(1, maxValue - minValue);
  const chartWidth = width - padding.left - padding.right;
  const chartHeight = height - padding.top - padding.bottom;

  const xForIndex = (index: number) =>
    padding.left + (points.length === 1 ? chartWidth / 2 : (chartWidth * index) / (points.length - 1));
  const yForValue = (value: number) =>
    padding.top + chartHeight - ((value - minValue) / spread) * chartHeight;
  const markerRadiusForPoint = (point: VolumePlotPoint) => 5 + Math.min(point.replicate_count - 1, 4) * 0.7;

  const path = points
    .map((point, index) => `${index === 0 ? "M" : "L"} ${xForIndex(index)} ${yForValue(point.mean_volume_ul)}`)
    .join(" ");
  const targetLineY = yForValue(points[0].target_volume_ul);
  const stageSummaries = timeline
    .filter((group) => targetIndex == null || group.target_index === targetIndex)
    .map((group) => `${group.stage_name} r${group.stage_round}`);
  const legendStageNames = Array.from(
    new Set(
      timeline
        .filter((group) => targetIndex == null || group.target_index === targetIndex)
        .map((group) => group.stage_name),
    ),
  );

  return (
    <div className="chart-card">
      <div className="chart-card__header">
        <div>
          <p className="eyebrow">Targeted Volume Trend</p>
          <h3>Mean analyzed volume by stage progression</h3>
        </div>
        <div className="muted">Target line: {formatRelativeNumber(points[0].target_volume_ul, 3)} uL</div>
      </div>
      <svg aria-label="Volume progression chart" className="volume-chart" role="img" viewBox={`0 0 ${width} ${height}`}>
        {[0, 1, 2, 3].map((step) => {
          const value = minValue + (spread * step) / 3;
          const y = yForValue(value);
          return (
            <g key={step}>
              <line className="volume-chart__grid" x1={padding.left} x2={width - padding.right} y1={y} y2={y} />
              <text className="volume-chart__axis" x={padding.left - 8} y={y + 4}>
                {formatRelativeNumber(value, 2)}
              </text>
            </g>
          );
        })}
        <line className="volume-chart__target" x1={padding.left} x2={width - padding.right} y1={targetLineY} y2={targetLineY} />
        <path className="volume-chart__path" d={path} />
        {points.map((point, index) => {
          const x = xForIndex(index);
          const y = yForValue(point.mean_volume_ul);
          const runLabel = `${point.replicate_count} ${point.replicate_count === 1 ? "run" : "runs"}`;
          return (
            <g key={point.id}>
              <circle
                cx={x}
                cy={y}
                fill={stageAccent(point.stage_name)}
                r={markerRadiusForPoint(point)}
                stroke="rgba(7, 19, 27, 0.85)"
                strokeWidth="2"
              >
                <title>
                  {`${point.stage_name} r${point.stage_round} · suggestion #${point.suggestion_id} · mean ${formatRelativeNumber(point.mean_volume_ul, 3)} uL · ${runLabel}`}
                </title>
              </circle>
              <text className="volume-chart__point-label" x={x} y={height - 16}>
                {point.label}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="chart-legend">
        <span className="chart-legend__item chart-legend__item--target">Target</span>
        {legendStageNames.map((stageName) => (
          <span className="chart-legend__item" key={stageName}>
            <span className="chart-legend__dot" style={{ backgroundColor: stageAccent(stageName) }} />
            {stageName}
          </span>
        ))}
      </div>
      <div className="chart-footnote">
        {stageSummaries.length
          ? `Stages included: ${stageSummaries.join(" · ")}. Point labels show analyzed runs per suggestion, so 3x means three attempts were averaged into that point.`
          : "Awaiting stage summaries"}
      </div>
    </div>
  );
}

type SuggestionFilter = "all" | "current" | "complete";

function suggestionMatchesFilter(
  item: CampaignSuggestionRow | SuggestionMetricsSummary,
  filter: SuggestionFilter,
  currentStageName?: string | null,
  currentStageRound?: number | null,
) {
  if (filter === "all") {
    return true;
  }
  if (filter === "complete") {
    return Boolean("is_complete" in item ? item.is_complete : item.completion?.is_complete);
  }
  return item.stage_name === currentStageName && item.stage_round === currentStageRound;
}

function selectSuggestion(suggestionId: number, setter: (value: number) => void) {
  setter(suggestionId);
}

export function CampaignDetailView({ campaignId }: { campaignId: string }) {
  const [selectedSuggestionId, setSelectedSuggestionId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [selectedChartTargetIndex, setSelectedChartTargetIndex] = useState<number | null>(null);
  const [suggestionFilter, setSuggestionFilter] = useState<SuggestionFilter>("all");

  const campaignQuery = usePollingResource(() => getCampaign(campaignId), {
    intervalMs: 15000,
    dependencies: [campaignId],
  });
  const stateQuery = usePollingResource(() => getCampaignState(campaignId), {
    intervalMs: campaignQuery.data?.status === "active" ? 3000 : 10000,
    dependencies: [campaignId, campaignQuery.data?.status],
  });
  const timelineQuery = usePollingResource(() => getCampaignTimeline(campaignId), {
    intervalMs: stateQuery.data?.status === "active" ? 5000 : 12000,
    dependencies: [campaignId, stateQuery.data?.status],
  });
  const resultsQuery = usePollingResource(() => getCampaignResultsSummary(campaignId), {
    intervalMs: stateQuery.data?.status === "active" ? 5000 : 12000,
    dependencies: [campaignId, stateQuery.data?.status],
  });
  const suggestionsQuery = usePollingResource(() => listCampaignSuggestions(campaignId), {
    enabled: Boolean(campaignId),
    intervalMs: stateQuery.data?.status === "active" ? 5000 : 12000,
    dependencies: [campaignId, stateQuery.data?.status],
  });
  const liquidQuery = usePollingResource(
    () => getLiquid(campaignQuery.data?.liquid_id as number),
    {
      enabled: campaignQuery.data?.liquid_id != null,
      intervalMs: 60000,
      dependencies: [campaignQuery.data?.liquid_id],
    },
  );
  const analysisProfilesQuery = usePollingResource(() => listAnalysisProfiles(), {
    intervalMs: 60000,
    dependencies: [],
  });
  const suggestionDetailQuery = usePollingResource(
    () => getSuggestionDetail(selectedSuggestionId as number),
    {
      enabled: selectedSuggestionId != null,
      intervalMs: stateQuery.data?.status === "active" ? 7000 : 15000,
      dependencies: [selectedSuggestionId, stateQuery.data?.status],
    },
  );

  useEffect(() => {
    if (selectedSuggestionId || !suggestionsQuery.data?.items.length) {
      return;
    }
    const currentRoundSuggestion = suggestionsQuery.data.items.find(
      (item) =>
        item.stage_name === stateQuery.data?.current_stage_name &&
        item.stage_round === stateQuery.data?.current_stage_round,
    );
    const fallback = currentRoundSuggestion ?? suggestionsQuery.data.items[0];
    setSelectedSuggestionId(fallback.suggestion_id);
  }, [selectedSuggestionId, suggestionsQuery.data, stateQuery.data?.current_stage_name, stateQuery.data?.current_stage_round]);

  const chartTargets = [
    ...(stateQuery.data?.targets ?? []).map((target) => ({
      target_index: target.target_index,
      target_volume_ul: target.target_volume_ul,
    })),
    ...(resultsQuery.data?.targets ?? [])
      .filter((target) => target.target_index != null && target.target_volume_ul != null)
      .map((target) => ({
        target_index: target.target_index as number,
        target_volume_ul: target.target_volume_ul as number,
      })),
    ...(timelineQuery.data?.items ?? [])
      .filter((group) => group.target_index != null && group.target_volume_ul != null)
      .map((group) => ({
        target_index: group.target_index as number,
        target_volume_ul: group.target_volume_ul as number,
      })),
  ].reduce<{ target_index: number; target_volume_ul: number }[]>((accumulator, target) => {
    if (accumulator.some((candidate) => candidate.target_index === target.target_index)) {
      return accumulator;
    }
    accumulator.push(target);
    return accumulator;
  }, []);

  useEffect(() => {
    if (!chartTargets.length) {
      if (selectedChartTargetIndex != null) {
        setSelectedChartTargetIndex(null);
      }
      return;
    }

    if (
      selectedChartTargetIndex != null &&
      chartTargets.some((target) => target.target_index === selectedChartTargetIndex)
    ) {
      return;
    }

    const preferredTargetIndex = stateQuery.data?.current_target_index;
    if (
      preferredTargetIndex != null &&
      chartTargets.some((target) => target.target_index === preferredTargetIndex)
    ) {
      setSelectedChartTargetIndex(preferredTargetIndex);
      return;
    }

    setSelectedChartTargetIndex(chartTargets[0].target_index);
  }, [chartTargets, selectedChartTargetIndex, stateQuery.data?.current_target_index]);

  async function runAction(action: "start" | "pause" | "resume") {
    setActionError(null);
    try {
      await campaignAction(campaignId, action);
      await Promise.all([
        campaignQuery.reload(),
        stateQuery.reload(),
        timelineQuery.reload(),
        resultsQuery.reload(),
        suggestionsQuery.reload(),
      ]);
    } catch (caught) {
      setActionError(caught instanceof Error ? caught.message : "Action failed");
    }
  }

  async function runStop() {
    const reason = window.prompt("Stop reason", "stopped_from_ui");
    if (!reason) {
      return;
    }
    setActionError(null);
    try {
      await stopCampaign(campaignId, reason);
      await Promise.all([campaignQuery.reload(), stateQuery.reload()]);
    } catch (caught) {
      setActionError(caught instanceof Error ? caught.message : "Stop failed");
    }
  }

  const campaign = campaignQuery.data;
  const state = stateQuery.data;
  const results = resultsQuery.data;
  const allSuggestions = suggestionsQuery.data?.items ?? [];
  const filteredSuggestions = allSuggestions.filter((item) =>
    suggestionMatchesFilter(item, suggestionFilter, state?.current_stage_name, state?.current_stage_round),
  );
  const selectedSuggestion = suggestionDetailQuery.data;
  const liquid = liquidQuery.data;
  const analysisProfiles = (analysisProfilesQuery.data?.items ?? []).filter(
    (profile) =>
      (profile.liquid_id == null || profile.liquid_id === campaign?.liquid_id) &&
      (profile.device_id == null || profile.device_id === campaign?.device_id),
  );
  const chartTargetIndex =
    selectedChartTargetIndex ??
    state?.current_target_index ??
    chartTargets[0]?.target_index ??
    null;
  const volumePlotPoints = buildVolumePlotPoints(results ?? null, timelineQuery.data?.items ?? [], chartTargetIndex);

  return (
    <div className="page-stack">
      <section className="hero-card">
        <div className="split-line">
          <div className="stack">
            <p className="eyebrow">Campaign Detail</p>
            <h2>{campaign?.name ?? `Campaign ${campaignId}`}</h2>
            <div className="chip-row">
              <StatusBadge value={state?.status ?? campaign?.status ?? "draft"} />
              {state?.current_stage_name ? <span className="target-chip">Stage: {state.current_stage_name}</span> : null}
              <span className="target-chip">Strategy: {campaign?.strategy_name ?? "Unknown"}</span>
              {state?.optimizer_key ? <span className="target-chip">Optimizer: {state.optimizer_key}</span> : null}
            </div>
            <p className="muted">
              Device {campaign?.device_id ?? "?"} · Liquid{" "}
              {liquid ? `${liquid.name} (#${liquid.liquid_id})` : campaign?.liquid_id ?? "?"} · Updated{" "}
              {formatTimestamp(state?.updated_at ?? campaign?.updated_at)}
            </p>
            {liquid ? (
              <div className="chip-row">
                <span className="target-chip">Liquid: {liquid.name}</span>
                {liquid.viscosity_cp != null ? <span className="target-chip">{liquid.viscosity_cp} cP</span> : null}
                {liquid.density_g_ml != null ? <span className="target-chip">{liquid.density_g_ml} g/mL</span> : null}
              </div>
            ) : null}
          </div>
          <div className="control-strip">
            {state?.status === "draft" ? (
              <button className="button" onClick={() => void runAction("start")} type="button">
                Start
              </button>
            ) : null}
            {state?.status === "active" ? (
              <button className="button-ghost" onClick={() => void runAction("pause")} type="button">
                Pause
              </button>
            ) : null}
            {state?.status === "paused" ? (
              <button className="button" onClick={() => void runAction("resume")} type="button">
                Resume
              </button>
            ) : null}
            {state && state.status !== "completed" && state.status !== "failed" && state.status !== "stopped" ? (
              <button className="button-danger" onClick={() => void runStop()} type="button">
                Stop
              </button>
            ) : null}
          </div>
        </div>
        {actionError ? <div className="state-banner state-banner--error">{actionError}</div> : null}
        <div className="metrics-grid">
          <MetricTile label="Next Action" value={state?.next_action ?? "Waiting"} detail="Derived from current run state" />
          <MetricTile
            label="Round Completion"
            value={
              state ? `${state.round_completion.suggestions_complete}/${state.round_completion.suggestions_total}` : "N/A"
            }
            detail={state ? <ProgressRail complete={state.round_completion.suggestions_complete} total={state.round_completion.suggestions_total} /> : null}
          />
          <MetricTile
            label="Current Target"
            value={state?.current_target_volume_ul != null ? `${state.current_target_volume_ul} uL` : "Not selected"}
            detail={state?.current_target_index != null ? `Target index ${state.current_target_index}` : "No target in focus"}
          />
          <MetricTile
            label="Lowest Error"
            value={formatRelativeNumber(results?.best_suggestion?.error_abs_ul, 3)}
            detail={results?.best_suggestion ? `Suggestion ${results.best_suggestion.suggestion_id}` : "No complete candidate yet"}
          />
        </div>
      </section>

      <SectionCard eyebrow="Targets" title="Target Sweep">
        <div className="target-row">
          {chartTargets.map((target) => (
            <button
              className={`target-chip ${target.target_index === chartTargetIndex ? "is-active" : ""}`}
              key={target.target_index}
              onClick={() => setSelectedChartTargetIndex(target.target_index)}
              type="button"
            >
              T{target.target_index} · {target.target_volume_ul} uL
              {target.target_index === state?.current_target_index ? " · current" : ""}
            </button>
          ))}
          {!chartTargets.length
            ? (state?.targets ?? []).map((target) => (
                <span
                  className={`target-chip ${target.target_index === state?.current_target_index ? "is-active" : ""}`}
                  key={target.target_index}
                >
                  T{target.target_index} · {target.target_volume_ul} uL
                </span>
              ))
            : null}
        </div>
      </SectionCard>

      <SectionCard eyebrow="Performance" title="Results Summary">
        <DataState empty={!results || results.targets.length === 0} error={resultsQuery.error} isLoading={resultsQuery.isLoading}>
          <div className="three-up-grid">
            {results?.targets.map((target) => (
              <div className="result-highlight" key={`${target.target_index}-${target.target_volume_ul}`}>
                <div className="split-line">
                  <strong>
                    Target {target.target_index ?? "?"} · {target.target_volume_ul ?? "?"} uL
                  </strong>
                  <span className="muted">
                    {target.suggestions_complete}/{target.suggestions_total} complete
                  </span>
                </div>
                <div className="inline-stat">
                  <span className="muted">Mean abs error</span>
                  <strong>{formatRelativeNumber(target.mean_error_abs_ul, 3)}</strong>
                </div>
                {target.best_suggestion ? (
                  <div className="muted">
                    Lowest error #{target.best_suggestion.suggestion_id} · err {formatRelativeNumber(target.best_suggestion.error_abs_ul, 3)} · score {formatRelativeNumber(target.best_suggestion.composite_score, 3)}
                  </div>
                ) : (
                  <div className="muted">No complete best suggestion yet</div>
                )}
              </div>
            ))}
          </div>
        </DataState>
      </SectionCard>

      <SectionCard eyebrow="Volume Drift" title="Volume Progress Through Stages">
        {chartTargets.length > 1 ? (
          <div className="target-row">
            {chartTargets.map((target) => (
              <button
                aria-pressed={target.target_index === chartTargetIndex}
                className={`target-chip ${target.target_index === chartTargetIndex ? "is-active" : ""}`}
                key={`chart-target-${target.target_index}`}
                onClick={() => setSelectedChartTargetIndex(target.target_index)}
                type="button"
              >
                Graph T{target.target_index} · {target.target_volume_ul} uL
              </button>
            ))}
          </div>
        ) : null}
        <VolumeProgressChart
          points={volumePlotPoints}
          targetIndex={chartTargetIndex}
          timeline={timelineQuery.data?.items ?? []}
        />
      </SectionCard>

      <SectionCard eyebrow="Timeline" title="Stage and Round Flow">
        <DataState empty={!timelineQuery.data || timelineQuery.data.items.length === 0} error={timelineQuery.error} isLoading={timelineQuery.isLoading}>
          <div className="timeline-grid">
            {timelineQuery.data?.items.map((group) => (
              <article className="timeline-item" key={`${group.target_index}-${group.stage_name}-${group.stage_round}`}>
                <div className="timeline-item__header">
                  <div>
                    <strong>
                      {group.stage_name} · round {group.stage_round}
                    </strong>
                    <p className="muted">
                      Target {group.target_index ?? "?"} · {group.target_volume_ul ?? "?"} uL
                    </p>
                  </div>
                  <ProgressRail complete={group.suggestions_complete} total={group.suggestions_total} />
                </div>
                <div className="stack">
                  {group.items.map((item) => (
                    <button
                      className={`timeline-suggestion-row ${selectedSuggestionId === item.suggestion_id ? "is-selected" : ""}`}
                      key={item.suggestion_id}
                      onClick={() => selectSuggestion(item.suggestion_id, setSelectedSuggestionId)}
                      type="button"
                    >
                      <span>
                        #{item.suggestion_id}
                        {item.is_complete ? " · complete" : " · pending"}
                      </span>
                      <span className="muted">
                        vol {formatRelativeNumber(item.mean_volume_ul, 3)} · err {formatRelativeNumber(item.error_abs_ul, 3)} · score{" "}
                        {formatRelativeNumber(item.composite_score, 3)}
                      </span>
                    </button>
                  ))}
                </div>
              </article>
            ))}
          </div>
        </DataState>
      </SectionCard>

      <SectionCard eyebrow="Suggestions" title="Campaign Suggestions">
        <div className="filters">
          <div className="field">
            <label htmlFor="suggestion-filter">Show</label>
            <select
              id="suggestion-filter"
              onChange={(event) => setSuggestionFilter(event.target.value as SuggestionFilter)}
              value={suggestionFilter}
            >
              <option value="all">All suggestions</option>
              <option value="current">Current round</option>
              <option value="complete">Finished only</option>
            </select>
          </div>
          <span className="muted">{filteredSuggestions.length} suggestions visible</span>
        </div>
        <DataState empty={filteredSuggestions.length === 0} error={suggestionsQuery.error} isLoading={suggestionsQuery.isLoading}>
          <div className="table-shell">
            <table className="data-table data-table--suggestions">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Stage</th>
                  <th>Status</th>
                  <th>Generator</th>
                  <th>Parameters</th>
                  <th>Mean volume</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {filteredSuggestions.map((item) => (
                  <tr
                    className={`data-table__selectable-row ${selectedSuggestionId === item.suggestion_id ? "is-selected" : ""}`}
                    key={item.suggestion_id}
                    onClick={() => selectSuggestion(item.suggestion_id, setSelectedSuggestionId)}
                  >
                    <td>#{item.suggestion_id}</td>
                    <td>
                      <strong>
                        {item.stage_name} r{item.stage_round}
                      </strong>
                      <div className="muted">
                        Target {item.target_index ?? "?"} · {formatRelativeNumber(item.target_volume_ul, 1)} uL
                      </div>
                    </td>
                    <td>
                      <StatusBadge value={item.status} />
                      <div className="muted">{item.completion?.is_complete ? "Complete" : "Pending"}</div>
                    </td>
                    <td>{item.suggestor_type ?? "unknown"}</td>
                    <td>
                      <code>{paramsSummary(item.params)}</code>
                    </td>
                    <td>{formatRelativeNumber(item.mean_volume_ul, 3)}</td>
                    <td>{formatRelativeNumber(item.error_abs_ul, 3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </DataState>
      </SectionCard>

      <div className="two-up-grid">
        <SectionCard eyebrow="Suggestion Detail" title={selectedSuggestionId ? `Suggestion #${selectedSuggestionId}` : "Select a suggestion"}>
          <DataState
            empty={!selectedSuggestion && !suggestionDetailQuery.isLoading}
            error={suggestionDetailQuery.error}
            isLoading={suggestionDetailQuery.isLoading}
          >
            {selectedSuggestion ? (
              <div className="stack">
                <div className="split-line">
                  <StatusBadge value={selectedSuggestion.status} />
                  <span className="muted">
                    {selectedSuggestion.stage_name} round {selectedSuggestion.stage_round}
                    {selectedSuggestion.target_volume_ul != null
                      ? ` · target ${formatRelativeNumber(selectedSuggestion.target_volume_ul, 3)} uL`
                      : ""}
                  </span>
                </div>
                {liquid ? (
                  <div className="result-highlight">
                    <div className="split-line">
                      <strong>Liquid in use</strong>
                      <span className="muted">#{liquid.liquid_id}</span>
                    </div>
                    <div className="muted">{liquid.name}</div>
                  </div>
                ) : null}
                <SuggestionMeasurementTable profiles={analysisProfiles} suggestion={selectedSuggestion} />
                <JsonPanel title="Parameters" value={selectedSuggestion.params} />
                <JsonPanel title="Fixed Context" value={selectedSuggestion.fixed_context} />
                <JsonPanel title="Metadata" value={selectedSuggestion.metadata_json} />
              </div>
            ) : null}
          </DataState>
        </SectionCard>

        <SectionCard eyebrow="Run State" title="Optimizer and Strategy State">
          <div className="stack">
            <JsonPanel title="Strategy Status" value={state?.strategy_status} />
            <JsonPanel title="Optimizer Status" value={state?.optimizer_status} />
            <JsonPanel title="Verification Candidate" value={state?.verification_candidate} />
            <JsonPanel title="Best Candidate" value={state?.best_candidate} />
            <JsonPanel title="BO-MCP" value={state?.bo_mcp} />
            <JsonPanel title="Objective Config" value={campaign?.objective_config} />
            <JsonPanel title="Override Config" value={campaign?.override_config} />
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
