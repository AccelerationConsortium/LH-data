"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, SectionCard, StatusBadge } from "@/components/ui-kit";
import { createDevice, listDevices, updateDevice } from "@/lib/api";
import { prettyJson } from "@/lib/format";
import { DeviceResponse } from "@/lib/types";

function DeviceEditorCard({ item, onSaved }: { item: DeviceResponse; onSaved: () => Promise<void> }) {
  const [name, setName] = useState(item.name);
  const [vendor, setVendor] = useState(item.vendor ?? "");
  const [model, setModel] = useState(item.model ?? "");
  const [serialNumber, setSerialNumber] = useState(item.serial_number ?? "");
  const [deviceType, setDeviceType] = useState(item.device_type);
  const [schemaText, setSchemaText] = useState(prettyJson(item.parameter_schema));
  const [metadataText, setMetadataText] = useState(prettyJson(item.metadata_json));
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function save() {
    setIsSaving(true);
    setError(null);
    try {
      await updateDevice(item.device_id, {
        name,
        vendor: vendor || null,
        model: model || null,
        serial_number: serialNumber || null,
        device_type: deviceType,
        parameter_schema: JSON.parse(schemaText || "{}"),
        metadata_json: JSON.parse(metadataText || "{}"),
      });
      await onSaved();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to save device");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <article className="editor-card">
      <div className="editor-card__header">
        <div>
          <strong>{item.name}</strong>
          <p className="muted">
            Device {item.device_id} - {item.device_type}
          </p>
        </div>
        <div className="inline-actions">
          {item.active_campaign ? <StatusBadge value={item.active_campaign.status} /> : null}
          <Link className="button-ghost" href={`/resources/devices/${item.device_id}/logs`}>
            Logs
          </Link>
        </div>
      </div>
      <div className="field-grid">
        <div className="field">
          <label>Name</label>
          <input onChange={(event) => setName(event.target.value)} value={name} />
        </div>
        <div className="field">
          <label>Device Type</label>
          <input onChange={(event) => setDeviceType(event.target.value)} value={deviceType} />
        </div>
        <div className="field">
          <label>Vendor</label>
          <input onChange={(event) => setVendor(event.target.value)} value={vendor} />
        </div>
        <div className="field">
          <label>Model</label>
          <input onChange={(event) => setModel(event.target.value)} value={model} />
        </div>
        <div className="field field--wide">
          <label>Serial Number</label>
          <input onChange={(event) => setSerialNumber(event.target.value)} value={serialNumber} />
        </div>
        <div className="field field--wide">
          <label>Parameter Schema</label>
          <textarea onChange={(event) => setSchemaText(event.target.value)} value={schemaText} />
        </div>
        <div className="field field--wide">
          <label>Metadata</label>
          <textarea onChange={(event) => setMetadataText(event.target.value)} value={metadataText} />
        </div>
      </div>
      {item.active_campaign ? (
        <div className="callout">
          Active campaign {item.active_campaign.name} - target {item.active_campaign.current_target_volume_ul ?? "?"} uL
        </div>
      ) : null}
      {error ? <div className="state-banner state-banner--error">{error}</div> : null}
      <div className="control-strip">
        <button className="button" disabled={isSaving} onClick={() => void save()} type="button">
          {isSaving ? "Saving..." : "Save Device"}
        </button>
      </div>
    </article>
  );
}

export function DevicesPage() {
  const [createError, setCreateError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [name, setName] = useState("");
  const [vendor, setVendor] = useState("");
  const [model, setModel] = useState("");
  const [serialNumber, setSerialNumber] = useState("");
  const [deviceType, setDeviceType] = useState("liquid_handler");
  const [schemaText, setSchemaText] = useState("{\n  \"parameters\": []\n}");
  const [metadataText, setMetadataText] = useState("{}");

  const query = usePollingResource(() => listDevices(true), {
    intervalMs: 15000,
  });

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsCreating(true);
    setCreateError(null);
    try {
      await createDevice({
        name,
        vendor: vendor || null,
        model: model || null,
        serial_number: serialNumber || null,
        device_type: deviceType,
        parameter_schema: JSON.parse(schemaText || "{}"),
        metadata_json: JSON.parse(metadataText || "{}"),
      });
      setName("");
      setVendor("");
      setModel("");
      setSerialNumber("");
      setMetadataText("{}");
      await query.reload();
    } catch (caught) {
      setCreateError(caught instanceof Error ? caught.message : "Unable to create device");
    } finally {
      setIsCreating(false);
    }
  }

  return (
    <div className="resource-layout">
      <SectionCard eyebrow="Registry" title="Devices">
        <p className="muted">Instrument definitions, parameter schemas, and active campaign assignments.</p>
      </SectionCard>

      <SectionCard eyebrow="Create" title="Add Device">
        <form className="stack" onSubmit={onCreate}>
          <div className="field-grid">
            <div className="field">
              <label>Name</label>
              <input onChange={(event) => setName(event.target.value)} required value={name} />
            </div>
            <div className="field">
              <label>Type</label>
              <input onChange={(event) => setDeviceType(event.target.value)} required value={deviceType} />
            </div>
            <div className="field">
              <label>Vendor</label>
              <input onChange={(event) => setVendor(event.target.value)} value={vendor} />
            </div>
            <div className="field">
              <label>Model</label>
              <input onChange={(event) => setModel(event.target.value)} value={model} />
            </div>
            <div className="field field--wide">
              <label>Serial Number</label>
              <input onChange={(event) => setSerialNumber(event.target.value)} value={serialNumber} />
            </div>
            <div className="field field--wide">
              <label>Parameter Schema JSON</label>
              <textarea onChange={(event) => setSchemaText(event.target.value)} value={schemaText} />
            </div>
            <div className="field field--wide">
              <label>Metadata JSON</label>
              <textarea onChange={(event) => setMetadataText(event.target.value)} value={metadataText} />
            </div>
          </div>
          {createError ? <div className="state-banner state-banner--error">{createError}</div> : null}
          <div className="control-strip">
            <button className="button" disabled={isCreating} type="submit">
              {isCreating ? "Creating..." : "Create Device"}
            </button>
          </div>
        </form>
      </SectionCard>

      <SectionCard eyebrow="Inventory" title="Current Devices">
        <DataState empty={!query.data || query.data.items.length === 0} error={query.error} isLoading={query.isLoading}>
          <div className="resource-grid">
            {query.data?.items.map((item) => (
              <DeviceEditorCard item={item} key={item.device_id} onSaved={query.reload} />
            ))}
          </div>
        </DataState>
      </SectionCard>
    </div>
  );
}
