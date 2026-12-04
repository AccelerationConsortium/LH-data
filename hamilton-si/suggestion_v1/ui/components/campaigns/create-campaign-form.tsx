"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { EmptyState, SectionCard } from "@/components/ui-kit";
import { campaignAction, createCampaign, listDevices, listLiquids, listOptimizers, listStrategies } from "@/lib/api";
import { prettyJson, titleCase } from "@/lib/format";
import { StrategyConfigHint, StrategyDescriptorItem } from "@/lib/types";

function parseJsonObject(source: string, label: string): Record<string, unknown> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(source || "{}");
  } catch {
    throw new Error(`${label} must be valid JSON.`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`${label} must be a JSON object.`);
  }
  return parsed as Record<string, unknown>;
}

function stringifyConfig(value: Record<string, unknown>) {
  return JSON.stringify(value, null, 2);
}

function updateHintValue(
  current: Record<string, unknown>,
  hint: StrategyConfigHint,
  rawValue: string | boolean,
): Record<string, unknown> {
  const next = { ...current };
  if (hint.kind === "boolean") {
    next[hint.key] = rawValue;
    return next;
  }
  if (typeof rawValue !== "string") {
    return next;
  }
  if (rawValue.trim() === "") {
    delete next[hint.key];
    return next;
  }
  if (hint.kind === "integer") {
    next[hint.key] = Number.parseInt(rawValue, 10);
    return next;
  }
  if (hint.kind === "number") {
    next[hint.key] = Number.parseFloat(rawValue);
    return next;
  }
  if (hint.kind === "array" || hint.kind === "object") {
    next[hint.key] = JSON.parse(rawValue);
    return next;
  }
  next[hint.key] = rawValue;
  return next;
}

function ConfigFields({
  hints,
  value,
  onChange,
}: {
  hints: StrategyConfigHint[];
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
}) {
  if (!hints.length) {
    return <p className="muted">This strategy does not expose structured fields yet. Use the JSON editor below.</p>;
  }

  return (
    <div className="field-grid">
      {hints.map((hint) => {
        const current = value[hint.key];
        const stringValue =
          hint.kind === "array" || hint.kind === "object"
            ? prettyJson(current ?? hint.default ?? (hint.kind === "array" ? [] : {}))
            : current == null
              ? hint.default == null
                ? ""
                : String(hint.default)
              : String(current);

        return (
          <div className={hint.kind === "array" || hint.kind === "object" ? "field field--wide" : "field"} key={hint.key}>
            <label>{hint.label}</label>
            {hint.kind === "boolean" ? (
              <label className="checkbox-row">
                <input
                  checked={Boolean(current ?? hint.default ?? false)}
                  onChange={(event) => onChange(updateHintValue(value, hint, event.target.checked))}
                  type="checkbox"
                />
                <span>{hint.description || "Toggle value"}</span>
              </label>
            ) : hint.kind === "array" || hint.kind === "object" ? (
              <textarea
                onChange={(event) => {
                  try {
                    onChange(updateHintValue(value, hint, event.target.value));
                  } catch {
                    // ignore partial json edits until valid
                  }
                }}
                defaultValue={stringValue}
              />
            ) : (
              <input
                onChange={(event) => {
                  try {
                    onChange(updateHintValue(value, hint, event.target.value));
                  } catch {
                    // ignore invalid partial numeric edits until stable
                  }
                }}
                defaultValue={stringValue}
                type={hint.kind === "number" || hint.kind === "integer" ? "number" : "text"}
              />
            )}
            {hint.description ? <p className="field__hint">{hint.description}</p> : null}
          </div>
        );
      })}
    </div>
  );
}

export function CreateCampaignForm() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [deviceId, setDeviceId] = useState("");
  const [liquidId, setLiquidId] = useState("");
  const [strategyName, setStrategyName] = useState("");
  const [optimizerKey, setOptimizerKey] = useState("");
  const [autoStart, setAutoStart] = useState(true);
  const [objectiveConfig, setObjectiveConfig] = useState<Record<string, unknown>>({});
  const [overrideConfig, setOverrideConfig] = useState<Record<string, unknown>>({});
  const [objectiveText, setObjectiveText] = useState("{}");
  const [overrideText, setOverrideText] = useState("{}");
  const [metadataText, setMetadataText] = useState("{}");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const { data, isLoading } = usePollingResource(
    async () => {
      const [devices, liquids, strategies, optimizers] = await Promise.all([
        listDevices(false),
        listLiquids(),
        listStrategies(),
        listOptimizers(),
      ]);
      return { devices, liquids, strategies, optimizers };
    },
    { intervalMs: 30000 },
  );

  const strategies = data?.strategies.items ?? [];
  const selectedStrategy = strategies.find((item) => item.key === strategyName) ?? null;

  useEffect(() => {
    if (!data) {
      return;
    }
    if (!deviceId && data.devices.items[0]) {
      setDeviceId(String(data.devices.items[0].device_id));
    }
    if (!liquidId && data.liquids.items[0]) {
      setLiquidId(String(data.liquids.items[0].liquid_id));
    }
    if (!strategyName && data.strategies.items[0]) {
      const nextStrategy = data.strategies.items[0];
      setStrategyName(nextStrategy.key);
      setObjectiveConfig(nextStrategy.objective_config_defaults);
      setOverrideConfig(nextStrategy.override_config_defaults);
      setObjectiveText(stringifyConfig(nextStrategy.objective_config_defaults));
      setOverrideText(stringifyConfig(nextStrategy.override_config_defaults));
      setOptimizerKey(nextStrategy.default_optimizer_key ?? "");
      if (!name) {
        setName(`${nextStrategy.label} campaign`);
      }
    }
  }, [data, deviceId, liquidId, strategyName, name]);

  function hydrateStrategy(descriptor: StrategyDescriptorItem) {
    setStrategyName(descriptor.key);
    setObjectiveConfig(descriptor.objective_config_defaults);
    setOverrideConfig(descriptor.override_config_defaults);
    setObjectiveText(stringifyConfig(descriptor.objective_config_defaults));
    setOverrideText(stringifyConfig(descriptor.override_config_defaults));
    setOptimizerKey(descriptor.default_optimizer_key ?? "");
    setError(null);
  }

  function applyJsonEditor(
    label: string,
    text: string,
    setter: (next: Record<string, unknown>) => void,
    textSetter: (next: string) => void,
  ) {
    const parsed = parseJsonObject(text, label);
    setter(parsed);
    textSetter(stringifyConfig(parsed));
    setError(null);
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      const objective = parseJsonObject(objectiveText, "Objective config");
      const overrides = parseJsonObject(overrideText, "Override config");
      const metadata = parseJsonObject(metadataText, "Metadata");
      const created = await createCampaign({
        name,
        device_id: Number(deviceId),
        liquid_id: Number(liquidId),
        strategy_name: strategyName,
        optimizer_key: optimizerKey || null,
        objective_config: objective,
        override_config: overrides,
        metadata_json: metadata,
      });
      if (autoStart) {
        await campaignAction(created.campaign_id, "start");
      }
      router.push(`/campaigns/${created.campaign_id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to create campaign");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="page-stack">
      <section className="hero-card">
        <div className="split-line">
          <div className="stack">
            <p className="eyebrow">New Campaign</p>
            <h2>Select a strategy, set targets, and launch.</h2>
          </div>
          <div className="hero-card__actions">
            <Link className="button-ghost" href="/campaigns">
              Back to Dashboard
            </Link>
          </div>
        </div>
      </section>

      {isLoading ? (
        <div className="state-banner">Loading devices, liquids, and strategy descriptors…</div>
      ) : !data ? (
        <EmptyState action={null} body="No configuration data came back from the API." title="Missing setup data" />
      ) : (
        <form className="page-stack" onSubmit={onSubmit}>
          <SectionCard eyebrow="Identity" title="Campaign Basics">
            <div className="form-grid__fields">
              <div className="field">
                <label htmlFor="campaign-name">Name</label>
                <input id="campaign-name" onChange={(event) => setName(event.target.value)} value={name} />
              </div>
              <div className="field">
                <label htmlFor="strategy-name">Strategy</label>
                <select
                  id="strategy-name"
                  onChange={(event) => {
                    const next = strategies.find((item) => item.key === event.target.value);
                    if (next) {
                      hydrateStrategy(next);
                    }
                  }}
                  value={strategyName}
                >
                  {strategies.map((item) => (
                    <option key={item.key} value={item.key}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="device-id">Device</label>
                <select id="device-id" onChange={(event) => setDeviceId(event.target.value)} value={deviceId}>
                  {data.devices.items.map((item) => (
                    <option key={item.device_id} value={item.device_id}>
                      {item.name} · {item.device_type}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="liquid-id">Liquid</label>
                <select id="liquid-id" onChange={(event) => setLiquidId(event.target.value)} value={liquidId}>
                  {data.liquids.items.map((item) => (
                    <option key={item.liquid_id} value={item.liquid_id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="optimizer-key">Optimizer Override</label>
                <select id="optimizer-key" onChange={(event) => setOptimizerKey(event.target.value)} value={optimizerKey}>
                  <option value="">Use strategy default</option>
                  {data.optimizers.items.map((item) => (
                    <option key={item.key} value={item.key}>
                      {item.label} · {item.tags.join(", ") || "optimizer"}
                    </option>
                  ))}
                </select>
                <p className="field__hint">Compatibility is still strategy-managed, so treat this as an advanced override.</p>
              </div>
              <div className="field">
                <label>Launch</label>
                <label className="checkbox-row">
                  <input checked={autoStart} onChange={(event) => setAutoStart(event.target.checked)} type="checkbox" />
                  <span>Start immediately after creation</span>
                </label>
              </div>
            </div>
            {selectedStrategy ? (
              <div className="callout">
                <strong>{selectedStrategy.label}</strong> starts in <strong>{titleCase(selectedStrategy.initial_stage_name)}</strong>
                {" "}and supports {selectedStrategy.supports_multi_target ? "multi-target" : "single-target"} operation.
              </div>
            ) : null}
          </SectionCard>

          <SectionCard eyebrow="Objective" title="Objective Configuration">
            <ConfigFields
              key={`objective-${selectedStrategy?.key ?? "none"}`}
              hints={selectedStrategy?.objective_config_hints ?? []}
              onChange={(next) => {
                setObjectiveConfig(next);
                setObjectiveText(stringifyConfig(next));
              }}
              value={objectiveConfig}
            />
            <div className="field field--wide">
              <label htmlFor="objective-json">Advanced JSON</label>
              <textarea id="objective-json" onChange={(event) => setObjectiveText(event.target.value)} value={objectiveText} />
              <div className="inline-actions">
                <button
                  className="button-ghost"
                  onClick={() => applyJsonEditor("Objective config", objectiveText, setObjectiveConfig, setObjectiveText)}
                  type="button"
                >
                  Apply JSON
                </button>
              </div>
            </div>
          </SectionCard>

          <SectionCard eyebrow="Overrides" title="Runtime Overrides">
            <ConfigFields
              key={`override-${selectedStrategy?.key ?? "none"}`}
              hints={selectedStrategy?.override_config_hints ?? []}
              onChange={(next) => {
                setOverrideConfig(next);
                setOverrideText(stringifyConfig(next));
              }}
              value={overrideConfig}
            />
            <div className="field field--wide">
              <label htmlFor="override-json">Advanced JSON</label>
              <textarea id="override-json" onChange={(event) => setOverrideText(event.target.value)} value={overrideText} />
              <div className="inline-actions">
                <button
                  className="button-ghost"
                  onClick={() => applyJsonEditor("Override config", overrideText, setOverrideConfig, setOverrideText)}
                  type="button"
                >
                  Apply JSON
                </button>
              </div>
            </div>
          </SectionCard>

          <SectionCard eyebrow="Metadata" title="Campaign Metadata">
            <div className="field field--wide">
              <label htmlFor="metadata-json">Metadata JSON</label>
              <textarea id="metadata-json" onChange={(event) => setMetadataText(event.target.value)} value={metadataText} />
              <div className="inline-actions">
                <button
                  className="button-ghost"
                  onClick={() => applyJsonEditor("Metadata", metadataText, () => undefined, setMetadataText)}
                  type="button"
                >
                  Apply JSON
                </button>
              </div>
            </div>
          </SectionCard>

          {error ? <div className="state-banner state-banner--error">{error}</div> : null}

          <div className="control-strip">
            <button className="button" disabled={isSubmitting} type="submit">
              {isSubmitting ? "Creating…" : autoStart ? "Create and Start" : "Create Campaign"}
            </button>
            <button
              className="button-ghost"
              onClick={() => {
                if (selectedStrategy) {
                  hydrateStrategy(selectedStrategy);
                }
                setMetadataText("{}");
              }}
              type="button"
            >
              Reset to Strategy Defaults
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
