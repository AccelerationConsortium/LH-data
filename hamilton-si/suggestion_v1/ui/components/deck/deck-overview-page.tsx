"use client";

import Link from "next/link";

import { usePollingResource } from "@/components/polling";
import { DataState, MetricTile, SectionCard, StatusBadge } from "@/components/ui-kit";
import { listDeckDevices } from "@/lib/api";
import { formatRelativeNumber, formatTimestamp } from "@/lib/format";
import type { DeckDeviceSnapshot } from "@/lib/types";

function deviceSummary(snapshot: DeckDeviceSnapshot) {
  return `${snapshot.locations_occupied}/${snapshot.locations_total} occupied, ${snapshot.plates_total} plates, ${snapshot.tip_racks_total} tip racks`;
}

export function DeckOverviewPage() {
  const query = usePollingResource(listDeckDevices, { intervalMs: 12000 });
  const items = query.data?.items ?? [];
  const linked = items.filter((item) => item.link_status === "linked").length;
  const occupiedLocations = items.reduce((total, item) => total + item.locations_occupied, 0);
  const totalLocations = items.reduce((total, item) => total + item.locations_total, 0);
  const totalPlates = items.reduce((total, item) => total + item.plates_total, 0);
  const totalTipRacks = items.reduce((total, item) => total + item.tip_racks_total, 0);

  return (
    <div className="deck-page">
      <section className="deck-hero">
        <div className="deck-hero__copy">
          <p className="eyebrow">Deck</p>
          <h2>Deck state, inventory, and targeted edits.</h2>
        </div>
        <div className="deck-hero__metrics">
          <MetricTile label="Deck devices" value={items.length} detail={`${linked} linked`} />
          <MetricTile label="Occupied" value={occupiedLocations} detail={`${totalLocations} total locations`} />
          <MetricTile label="Plates" value={totalPlates} detail="Tracked in deck inventory" />
          <MetricTile label="Tip racks" value={totalTipRacks} detail="Tracked in deck inventory" />
        </div>
      </section>

      <SectionCard eyebrow="Monitoring" title="Deck fleet">
        <DataState empty={!query.data || items.length === 0} error={query.error} isLoading={query.isLoading}>
          <div className="deck-overview-grid">
            {items.map((item) => (
              <article className="deck-overview-card" key={item.device_id}>
                <div className="deck-overview-card__header">
                  <div>
                    <p className="eyebrow">Device {item.device_id}</p>
                    <strong>{item.name}</strong>
                  </div>
                  <StatusBadge value={item.link_status} />
                </div>
                <p className="muted">{deviceSummary(item)}</p>
                <div className="deck-overview-card__metrics">
                  <span>{item.wells_empty}/{item.wells_total} wells empty</span>
                  <span>{formatRelativeNumber(item.total_volume_ul, 0)} total uL</span>
                  <span>{item.tips_used}/{item.tips_total} tips used</span>
                </div>
                <div className="deck-overview-card__actions">
                  <Link className="button" href={`/deck/${item.device_id}`}>
                    Open inventory editor
                  </Link>
                  <span className="muted">Last sync {formatTimestamp(item.updated_at)}</span>
                </div>
              </article>
            ))}
          </div>
        </DataState>
      </SectionCard>
    </div>
  );
}
