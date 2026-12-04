"use client";

import Link from "next/link";
import { useDeferredValue, useEffect, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, MetricTile, ProgressRail, SectionCard, StatusBadge } from "@/components/ui-kit";
import { listCampaigns } from "@/lib/api";
import { formatTimestamp, titleCase } from "@/lib/format";
import { CampaignSummaryItem } from "@/lib/types";

function compactParams(item: CampaignSummaryItem) {
  return [item.device_name || `Device ${item.device_id}`, item.liquid_name || `Liquid ${item.liquid_id}`]
    .filter(Boolean)
    .join(" · ");
}

export function CampaignDashboard() {
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const deferredSearch = useDeferredValue(search.trim().toLowerCase());

  const CAMPAIGN_LIMIT = 10;

  useEffect(() => {
    setPage(0);
  }, [statusFilter, deferredSearch]);

  const { data, error, isLoading, isRefreshing, reload } = usePollingResource(
    async () => {
      const params = new URLSearchParams();
      params.set("limit", String(CAMPAIGN_LIMIT));
      params.set("offset", String(page * CAMPAIGN_LIMIT));
      if (statusFilter) {
        params.set("status", statusFilter);
      }
      if (deferredSearch) {
        params.set("search", deferredSearch);
      }
      return listCampaigns(params);
    },
    {
      intervalMs: 10000,
      dependencies: [statusFilter, deferredSearch, page],
    },
  );

  const fetchedItems = data?.items ?? [];
  const items = fetchedItems.slice(0, CAMPAIGN_LIMIT);
  const totalCampaigns = data?.total ?? null;
  const totalPages =
    totalCampaigns != null ? Math.max(1, Math.ceil(totalCampaigns / CAMPAIGN_LIMIT)) : null;
  const hasPreviousPage = page > 0;
  const hasNextPage =
    totalCampaigns != null ? (page + 1) * CAMPAIGN_LIMIT < totalCampaigns : items.length === CAMPAIGN_LIMIT;

  const activeCount = items.filter((item) => item.status === "active").length;
  const pausedCount = items.filter((item) => item.status === "paused").length;
  const completedCount = items.filter((item) => item.status === "completed").length;
  const attentionCount = items.filter((item) => item.status === "failed" || item.status === "stopped").length;

  const rangeStart = items.length ? page * CAMPAIGN_LIMIT + 1 : 0;
  const rangeEnd = page * CAMPAIGN_LIMIT + items.length;
  let showingLabel: string;
  if (totalCampaigns != null) {
    showingLabel = `Showing ${rangeStart}–${rangeEnd} of ${totalCampaigns} campaign${totalCampaigns === 1 ? "" : "s"}`;
  } else {
    showingLabel = `Showing ${items.length} campaign${items.length === 1 ? "" : "s"}`;
  }

  return (
    <div className="page-stack">
      <section className="hero-card">
        <div className="split-line">
          <div className="stack">
            <p className="eyebrow">Campaigns</p>
            <h2>All running and queued optimization experiments.</h2>
          </div>
          <div className="hero-card__actions">
            <Link href="/campaigns/new" className="button">
              Create Campaign
            </Link>
            <button className="button-ghost" onClick={() => void reload()} type="button">
              {isRefreshing ? "Refreshing…" : "Refresh"}
            </button>
          </div>
        </div>
        <div className="kpi-grid">
          <MetricTile label="Active" value={activeCount} detail="Runs progressing now" />
          <MetricTile label="Paused" value={pausedCount} detail="Waiting for operator input" />
          <MetricTile label="Completed" value={completedCount} detail="Finished campaigns" />
          <MetricTile label="Attention" value={attentionCount} detail="Stopped or failed" />
        </div>
      </section>

      <SectionCard
        eyebrow="Live Board"
        title="Campaign Monitor"
        actions={<span className="muted">{showingLabel}</span>}
      >
        <div className="filters">
          <div className="field">
            <label htmlFor="campaign-status-filter">Status</label>
            <select
              id="campaign-status-filter"
              onChange={(event) => setStatusFilter(event.target.value)}
              value={statusFilter}
            >
              <option value="">All statuses</option>
              <option value="draft">Draft</option>
              <option value="active">Active</option>
              <option value="paused">Paused</option>
              <option value="completed">Completed</option>
              <option value="stopped">Stopped</option>
              <option value="failed">Failed</option>
            </select>
          </div>
          <div className="field field--wide">
            <label htmlFor="campaign-search">Search</label>
            <input
              id="campaign-search"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search by name, stage, strategy, device, or liquid"
              value={search}
            />
          </div>
        </div>

        <DataState empty={items.length === 0} error={error} isLoading={isLoading}>
          <div className="table-shell">
            <table className="data-table data-table--campaigns">
              <thead>
                <tr>
                  <th>Campaign</th>
                  <th>Status</th>
                  <th>Stage</th>
                  <th>Progress</th>
                  <th>Target</th>
                  <th>Updated</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.campaign_id}>
                    <td className="campaign-table__campaign-cell">
                      <strong>{item.name}</strong>
                      <div className="muted">{compactParams(item)}</div>
                    </td>
                    <td>
                      <StatusBadge value={item.status} />
                      {item.next_action ? <div className="muted">{titleCase(item.next_action)}</div> : null}
                    </td>
                    <td>
                      <strong>{item.current_stage_name ?? "Not started"}</strong>
                      <div className="muted">Round {item.current_stage_round}</div>
                    </td>
                    <td>
                      <ProgressRail
                        complete={item.round_completion.suggestions_complete}
                        total={item.round_completion.suggestions_total}
                      />
                    </td>
                    <td>
                      {item.current_target_volume_ul != null ? `${item.current_target_volume_ul} uL` : "Not selected"}
                    </td>
                    <td>{formatTimestamp(item.updated_at)}</td>
                    <td>
                      <Link className="button-ghost" href={`/campaigns/${item.campaign_id}`}>
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </DataState>

        <div className="pagination">
          <button
            className="button-ghost"
            disabled={!hasPreviousPage || isLoading}
            onClick={() => setPage((current) => Math.max(0, current - 1))}
            type="button"
          >
            ← Previous
          </button>
          <span className="muted">
            Page {page + 1}
            {totalPages != null ? ` of ${totalPages}` : ""}
          </span>
          <button
            className="button-ghost"
            disabled={!hasNextPage || isLoading}
            onClick={() => setPage((current) => current + 1)}
            type="button"
          >
            Next →
          </button>
        </div>
      </SectionCard>
    </div>
  );
}
