"use client";

import { FormEvent, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, SectionCard } from "@/components/ui-kit";
import { createLiquid, listLiquids, updateLiquid } from "@/lib/api";
import { prettyJson } from "@/lib/format";
import { LiquidResponse } from "@/lib/types";

function LiquidEditorCard({ item, onSaved }: { item: LiquidResponse; onSaved: () => Promise<void> }) {
  const [name, setName] = useState(item.name);
  const [viscosity, setViscosity] = useState(item.viscosity_cp == null ? "" : String(item.viscosity_cp));
  const [density, setDensity] = useState(item.density_g_ml == null ? "" : String(item.density_g_ml));
  const [metadataText, setMetadataText] = useState(prettyJson(item.metadata_json));
  const [error, setError] = useState<string | null>(null);

  return (
    <article className="editor-card">
      <div className="editor-card__header">
        <div>
          <strong>{item.name}</strong>
          <p className="muted">Liquid {item.liquid_id}</p>
        </div>
      </div>
      <div className="field-grid">
        <div className="field">
          <label>Name</label>
          <input onChange={(event) => setName(event.target.value)} value={name} />
        </div>
        <div className="field">
          <label>Viscosity (cP)</label>
          <input onChange={(event) => setViscosity(event.target.value)} type="number" value={viscosity} />
        </div>
        <div className="field">
          <label>Density (g/mL)</label>
          <input onChange={(event) => setDensity(event.target.value)} type="number" value={density} />
        </div>
        <div className="field field--wide">
          <label>Metadata</label>
          <textarea onChange={(event) => setMetadataText(event.target.value)} value={metadataText} />
        </div>
      </div>
      {error ? <div className="state-banner state-banner--error">{error}</div> : null}
      <div className="control-strip">
        <button
          className="button"
          onClick={async () => {
            setError(null);
            try {
              await updateLiquid(item.liquid_id, {
                name,
                viscosity_cp: viscosity ? Number(viscosity) : null,
                density_g_ml: density ? Number(density) : null,
                metadata_json: JSON.parse(metadataText || "{}"),
              });
              await onSaved();
            } catch (caught) {
              setError(caught instanceof Error ? caught.message : "Unable to save liquid");
            }
          }}
          type="button"
        >
          Save Liquid
        </button>
      </div>
    </article>
  );
}

export function LiquidsPage() {
  const [name, setName] = useState("");
  const [viscosity, setViscosity] = useState("");
  const [density, setDensity] = useState("");
  const [metadataText, setMetadataText] = useState("{}");
  const [error, setError] = useState<string | null>(null);
  const query = usePollingResource(() => listLiquids(), { intervalMs: 20000 });

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await createLiquid({
        name,
        viscosity_cp: viscosity ? Number(viscosity) : null,
        density_g_ml: density ? Number(density) : null,
        metadata_json: JSON.parse(metadataText || "{}"),
      });
      setName("");
      setViscosity("");
      setDensity("");
      setMetadataText("{}");
      await query.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create liquid");
    }
  }

  return (
    <div className="resource-layout">
      <SectionCard eyebrow="Materials" title="Liquids">
        <p className="muted">Track fluid properties and metadata used during campaign setup and analysis routing.</p>
      </SectionCard>
      <SectionCard eyebrow="Create" title="Add Liquid">
        <form className="stack" onSubmit={onCreate}>
          <div className="field-grid">
            <div className="field">
              <label>Name</label>
              <input onChange={(event) => setName(event.target.value)} required value={name} />
            </div>
            <div className="field">
              <label>Viscosity (cP)</label>
              <input onChange={(event) => setViscosity(event.target.value)} type="number" value={viscosity} />
            </div>
            <div className="field">
              <label>Density (g/mL)</label>
              <input onChange={(event) => setDensity(event.target.value)} type="number" value={density} />
            </div>
            <div className="field field--wide">
              <label>Metadata JSON</label>
              <textarea onChange={(event) => setMetadataText(event.target.value)} value={metadataText} />
            </div>
          </div>
          {error ? <div className="state-banner state-banner--error">{error}</div> : null}
          <div className="control-strip">
            <button className="button" type="submit">
              Create Liquid
            </button>
          </div>
        </form>
      </SectionCard>
      <SectionCard eyebrow="Inventory" title="Current Liquids">
        <DataState empty={!query.data || query.data.items.length === 0} error={query.error} isLoading={query.isLoading}>
          <div className="resource-grid">
            {query.data?.items.map((item) => (
              <LiquidEditorCard item={item} key={item.liquid_id} onSaved={query.reload} />
            ))}
          </div>
        </DataState>
      </SectionCard>
    </div>
  );
}
