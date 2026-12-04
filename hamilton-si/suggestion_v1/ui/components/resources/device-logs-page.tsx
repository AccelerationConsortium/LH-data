"use client";

import { FormEvent, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, SectionCard } from "@/components/ui-kit";
import { createDeviceLog, listDeviceLogs } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";

export function DeviceLogsPage({ deviceId }: { deviceId: string }) {
  const [logLevel, setLogLevel] = useState("info");
  const [message, setMessage] = useState("");
  const [contextText, setContextText] = useState("{}");
  const [error, setError] = useState<string | null>(null);

  const query = usePollingResource(() => listDeviceLogs(deviceId, 200), {
    intervalMs: 5000,
    dependencies: [deviceId],
  });

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await createDeviceLog(deviceId, {
        log_level: logLevel,
        message,
        context_json: JSON.parse(contextText || "{}"),
      });
      setMessage("");
      setContextText("{}");
      await query.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create device log");
    }
  }

  return (
    <div className="resource-layout">
      <SectionCard eyebrow="Device Monitoring" title={`Device ${deviceId} Logs`}>
        <p className="muted">
          Polling-backed log view through the existing device log APIs. Useful for operator notes and instrument incidents.
        </p>
      </SectionCard>
      <SectionCard eyebrow="Create" title="Add Log Entry">
        <form className="stack" onSubmit={onCreate}>
          <div className="field-grid">
            <div className="field">
              <label>Level</label>
              <select onChange={(event) => setLogLevel(event.target.value)} value={logLevel}>
                <option value="info">Info</option>
                <option value="warning">Warning</option>
                <option value="error">Error</option>
              </select>
            </div>
            <div className="field field--wide">
              <label>Message</label>
              <input onChange={(event) => setMessage(event.target.value)} required value={message} />
            </div>
            <div className="field field--wide">
              <label>Context JSON</label>
              <textarea onChange={(event) => setContextText(event.target.value)} value={contextText} />
            </div>
          </div>
          {error ? <div className="state-banner state-banner--error">{error}</div> : null}
          <div className="control-strip">
            <button className="button" type="submit">
              Add Log
            </button>
          </div>
        </form>
      </SectionCard>
      <SectionCard eyebrow="Feed" title="Recent Logs">
        <DataState empty={!query.data || query.data.items.length === 0} error={query.error} isLoading={query.isLoading}>
          <div className="stack">
            {query.data?.items.map((item) => (
              <article className="log-entry" key={item.log_id}>
                <div className="log-entry__header">
                  <strong>{item.log_level?.toUpperCase() ?? "LOG"}</strong>
                  <span className="muted">{formatTimestamp(item.created_at)}</span>
                </div>
                <p>{item.message}</p>
                <pre>{JSON.stringify(item.context_json, null, 2)}</pre>
              </article>
            ))}
          </div>
        </DataState>
      </SectionCard>
    </div>
  );
}
