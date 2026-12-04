"use client";

import { FormEvent, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, SectionCard } from "@/components/ui-kit";
import { createAnalysisProfile, listAnalysisMethods, listAnalysisProfiles, listDevices, listLiquids, updateAnalysisProfile } from "@/lib/api";
import { prettyJson } from "@/lib/format";
import { AnalysisMethodDescriptor, AnalysisProfileResponse, StrategyConfigHint } from "@/lib/types";

function MethodPicker({
  methods,
  selectedKey,
  onSelect,
}: {
  methods: AnalysisMethodDescriptor[];
  selectedKey: string;
  onSelect: (method: AnalysisMethodDescriptor) => void;
}) {
  return (
    <div className="method-picker">
      {methods.map((method) => {
        const active = method.key === selectedKey;
        return (
          <button
            className={`method-card ${active ? "is-active" : ""}`}
            key={method.key}
            onClick={() => onSelect(method)}
            type="button"
          >
            <div className="method-card__header">
              <strong>{method.label}</strong>
              <span className="method-card__key">{method.key}</span>
            </div>
            <p>{method.description}</p>
          </button>
        );
      })}
    </div>
  );
}

function ConfigHintsPanel({ method }: { method: AnalysisMethodDescriptor | null }) {
  if (!method) {
    return null;
  }

  if (!method.config_hints.length) {
    return (
      <div className="analysis-method-panel">
        <p className="eyebrow">Method Notes</p>
        <p className="muted">This method does not expose any structured config hints yet.</p>
      </div>
    );
  }

  return (
    <div className="analysis-method-panel">
      <p className="eyebrow">Method Config Guide</p>
      <div className="analysis-method-panel__grid">
        {method.config_hints.map((hint) => (
          <div className="analysis-method-hint" key={hint.key}>
            <div className="split-line">
              <strong>{hint.label}</strong>
              <span className="method-card__key">{hint.kind}</span>
            </div>
            <p className="muted">{hint.description}</p>
            <code>{hint.key}</code>
            <div className="analysis-method-hint__default">
              Default: <code>{formatHintDefault(hint)}</code>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function formatHintDefault(hint: StrategyConfigHint): string {
  if (hint.default === undefined || hint.default === null || hint.default === "") {
    return "none";
  }
  if (typeof hint.default === "object") {
    return JSON.stringify(hint.default);
  }
  return String(hint.default);
}

function applyMethodDefaults(
  method: AnalysisMethodDescriptor,
  setMethodName: (value: string) => void,
  setConfigText: (value: string) => void,
) {
  setMethodName(method.key);
  setConfigText(prettyJson(method.config_defaults));
}

function ProfileEditorCard({
  item,
  devices,
  liquids,
  methods,
  onSaved,
}: {
  item: AnalysisProfileResponse;
  devices: Array<{ device_id: number; name: string }>;
  liquids: Array<{ liquid_id: number; name: string }>;
  methods: AnalysisMethodDescriptor[];
  onSaved: () => Promise<void>;
}) {
  const [name, setName] = useState(item.name);
  const [deviceId, setDeviceId] = useState(item.device_id == null ? "" : String(item.device_id));
  const [liquidId, setLiquidId] = useState(item.liquid_id == null ? "" : String(item.liquid_id));
  const [inputMetric, setInputMetric] = useState(item.input_metric);
  const [outputMetric, setOutputMetric] = useState(item.output_metric);
  const [methodName, setMethodName] = useState(item.method_name);
  const [priority, setPriority] = useState(String(item.priority));
  const [configText, setConfigText] = useState(prettyJson(item.config_json));
  const [isActive, setIsActive] = useState(item.is_active);
  const [error, setError] = useState<string | null>(null);
  const selectedMethod = methods.find((candidate) => candidate.key === methodName) ?? null;

  return (
    <article className="editor-card">
      <div className="editor-card__header">
        <div>
          <strong>{item.name}</strong>
          <p className="muted">Profile {item.analysis_profile_id}</p>
        </div>
      </div>
      <div className="field-grid">
        <div className="field">
          <label>Name</label>
          <input onChange={(event) => setName(event.target.value)} value={name} />
        </div>
        <div className="field">
          <label>Device</label>
          <select onChange={(event) => setDeviceId(event.target.value)} value={deviceId}>
            <option value="">Any device</option>
            {devices.map((device) => (
              <option key={device.device_id} value={device.device_id}>
                {device.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Liquid</label>
          <select onChange={(event) => setLiquidId(event.target.value)} value={liquidId}>
            <option value="">Any liquid</option>
            {liquids.map((liquid) => (
              <option key={liquid.liquid_id} value={liquid.liquid_id}>
                {liquid.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label>Input Metric</label>
          <input onChange={(event) => setInputMetric(event.target.value)} value={inputMetric} />
        </div>
        <div className="field">
          <label>Output Metric</label>
          <input onChange={(event) => setOutputMetric(event.target.value)} value={outputMetric} />
        </div>
        <div className="field">
          <label>Priority</label>
          <input onChange={(event) => setPriority(event.target.value)} type="number" value={priority} />
        </div>
        <div className="field field--wide">
          <label>Method</label>
          <MethodPicker
            methods={methods}
            onSelect={(method) => applyMethodDefaults(method, setMethodName, setConfigText)}
            selectedKey={methodName}
          />
        </div>
        <div className="field field--wide">
          <label>Active</label>
          <button
            className={`toggle-card ${isActive ? "is-active" : ""}`}
            onClick={() => setIsActive((current) => !current)}
            type="button"
          >
            <div>
              <strong>{isActive ? "Routing enabled" : "Routing disabled"}</strong>
              <p>{isActive ? "Matching raw results will use this profile." : "This profile will be skipped by routing."}</p>
            </div>
            <span className="toggle-card__thumb" aria-hidden="true" />
          </button>
        </div>
        <div className="field field--wide">
          <label>Config JSON</label>
          <textarea onChange={(event) => setConfigText(event.target.value)} value={configText} />
        </div>
      </div>
      <ConfigHintsPanel method={selectedMethod} />
      {error ? <div className="state-banner state-banner--error">{error}</div> : null}
      <div className="control-strip">
        <button
          className="button"
          onClick={async () => {
            setError(null);
            try {
              await updateAnalysisProfile(item.analysis_profile_id, {
                name,
                liquid_id: liquidId ? Number(liquidId) : null,
                device_id: deviceId ? Number(deviceId) : null,
                input_metric: inputMetric,
                output_metric: outputMetric,
                method_name: methodName,
                config_json: JSON.parse(configText || "{}"),
                is_active: isActive,
                priority: Number(priority),
              });
              await onSaved();
            } catch (caught) {
              setError(caught instanceof Error ? caught.message : "Unable to save profile");
            }
          }}
          type="button"
        >
          Save Profile
        </button>
      </div>
    </article>
  );
}

export function AnalysisProfilesPage() {
  const [name, setName] = useState("");
  const [deviceId, setDeviceId] = useState("");
  const [liquidId, setLiquidId] = useState("");
  const [inputMetric, setInputMetric] = useState("absorbance");
  const [outputMetric, setOutputMetric] = useState("volume_ul");
  const [methodName, setMethodName] = useState("identity");
  const [priority, setPriority] = useState("100");
  const [isActive, setIsActive] = useState(true);
  const [configText, setConfigText] = useState("{}");
  const [error, setError] = useState<string | null>(null);

  const query = usePollingResource(
    async () => {
      const [profiles, devices, liquids, methods] = await Promise.all([
        listAnalysisProfiles(),
        listDevices(false),
        listLiquids(),
        listAnalysisMethods(),
      ]);
      return { profiles, devices, liquids, methods };
    },
    { intervalMs: 20000 },
  );

  const methods = query.data?.methods.items ?? [];
  const devices = query.data?.devices.items ?? [];
  const liquids = query.data?.liquids.items ?? [];
  const selectedMethod = methods.find((candidate) => candidate.key === methodName) ?? null;

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await createAnalysisProfile({
        name,
        liquid_id: liquidId ? Number(liquidId) : null,
        device_id: deviceId ? Number(deviceId) : null,
        input_metric: inputMetric,
        output_metric: outputMetric,
        method_name: methodName,
        config_json: JSON.parse(configText || "{}"),
        is_active: isActive,
        priority: Number(priority),
      });
      setName("");
      await query.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create profile");
    }
  }

  return (
    <div className="resource-layout">
      <SectionCard eyebrow="Analysis Routing" title="Analysis Profiles">
        <p className="muted">
          Profiles map raw lab measurements into analyzed metrics for campaigns. Method descriptors are API-discovered.
        </p>
      </SectionCard>
      <SectionCard eyebrow="Create" title="Add Analysis Profile">
        <form className="stack" onSubmit={onCreate}>
          <div className="field-grid">
            <div className="field">
              <label>Name</label>
              <input onChange={(event) => setName(event.target.value)} required value={name} />
            </div>
            <div className="field">
              <label>Device</label>
              <select onChange={(event) => setDeviceId(event.target.value)} value={deviceId}>
                <option value="">Any device</option>
                {devices.map((device) => (
                  <option key={device.device_id} value={device.device_id}>
                    {device.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Liquid</label>
              <select onChange={(event) => setLiquidId(event.target.value)} value={liquidId}>
                <option value="">Any liquid</option>
                {liquids.map((liquid) => (
                  <option key={liquid.liquid_id} value={liquid.liquid_id}>
                    {liquid.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Input Metric</label>
              <input onChange={(event) => setInputMetric(event.target.value)} value={inputMetric} />
            </div>
            <div className="field">
              <label>Output Metric</label>
              <input onChange={(event) => setOutputMetric(event.target.value)} value={outputMetric} />
            </div>
            <div className="field">
              <label>Priority</label>
              <input onChange={(event) => setPriority(event.target.value)} type="number" value={priority} />
            </div>
            <div className="field field--wide">
              <label>Method</label>
              <MethodPicker
                methods={methods}
                onSelect={(method) => applyMethodDefaults(method, setMethodName, setConfigText)}
                selectedKey={methodName}
              />
            </div>
            <div className="field field--wide">
              <label>Active</label>
              <button
                className={`toggle-card ${isActive ? "is-active" : ""}`}
                onClick={() => setIsActive((current) => !current)}
                type="button"
              >
                <div>
                  <strong>{isActive ? "Routing enabled" : "Routing disabled"}</strong>
                  <p>{isActive ? "Matching results will be routed through this profile." : "This profile will remain inactive until toggled on."}</p>
                </div>
                <span className="toggle-card__thumb" aria-hidden="true" />
              </button>
            </div>
            <div className="field field--wide">
              <label>Config JSON</label>
              <textarea onChange={(event) => setConfigText(event.target.value)} value={configText} />
            </div>
          </div>
          <ConfigHintsPanel method={selectedMethod} />
          {error ? <div className="state-banner state-banner--error">{error}</div> : null}
          <div className="control-strip">
            <button className="button" type="submit">
              Create Profile
            </button>
          </div>
        </form>
      </SectionCard>
      <SectionCard eyebrow="Profiles" title="Current Analysis Profiles">
        <DataState
          empty={!query.data || query.data.profiles.items.length === 0}
          error={query.error}
          isLoading={query.isLoading}
        >
          <div className="resource-grid">
            {query.data?.profiles.items.map((item) => (
              <ProfileEditorCard
                devices={devices}
                item={item}
                key={item.analysis_profile_id}
                liquids={liquids}
                methods={methods}
                onSaved={query.reload}
              />
            ))}
          </div>
        </DataState>
      </SectionCard>
    </div>
  );
}
