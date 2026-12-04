"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";

import { usePollingResource } from "@/components/polling";
import { DataState, SectionCard, StatusBadge } from "@/components/ui-kit";
import {
  createDeckPlate,
  createDeckTipRack,
  getDeckDevice,
  getDeckPlate,
  getDeckTipRack,
  removeDeckPlate,
  removeDeckTipRack,
  updateDeckTip,
  updateDeckTipRack,
  updateDeckWell,
  updateDeckPlate,
} from "@/lib/api";
import { formatRelativeNumber, formatTimestamp, titleCase } from "@/lib/format";
import type {
  DeckActionEvent,
  DeckBulkTipUpdatePayload,
  DeckBulkWellUpdatePayload,
  DeckDeviceSnapshot,
  DeckOccupancyType,
  DeckLocationStatus,
  DeckPlateStatus,
  DeckTipRackStatus,
} from "@/lib/types";

type DeckOption = {
  value: string;
  label: string;
};

const DEFAULT_DECK_LOCATIONS = ["A1", "A2", "A3", "A4", "A5", "B1", "B2", "B3", "B4", "B5", "E1", "E2", "E3", "E4", "E5"];

function numberOrNull(value: string) {
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }
  const parsed = Number(trimmed);
  return Number.isNaN(parsed) ? null : parsed;
}

function deviceSummary(snapshot: DeckDeviceSnapshot) {
  return `${snapshot.locations_occupied}/${snapshot.locations_total} occupied, ${snapshot.plates_total} plates, ${snapshot.tip_racks_total} tip racks`;
}

function locationSummary(location: DeckLocationStatus) {
  if (location.occupancy_type === "plate") {
    const label = location.barcode ? `Plate ${location.barcode}` : `Plate ${location.plate_id ?? "unknown"}`;
    return `${label} - ${location.empty_well_count}/${location.well_count} wells empty`;
  }
  if (location.occupancy_type === "tip_rack") {
    const label = location.rack_type ? titleCase(location.rack_type) : `Tip rack ${location.tip_rack_id ?? "unknown"}`;
    return `${label} - ${location.used_tip_count}/${location.tip_count} tips used`;
  }
  if (location.occupancy_type === "conflict") {
    return "Plate and tip rack conflict at this location.";
  }
  return "Location is empty.";
}

function buildLocationOptions(snapshot?: DeckDeviceSnapshot | null): DeckOption[] {
  const populated = (snapshot?.locations ?? []).map((location) => ({
    value: location.location_code,
    label: location.location_code,
  }));
  if (populated.length > 0) {
    return populated;
  }
  return DEFAULT_DECK_LOCATIONS.map((locationCode) => ({
    value: locationCode,
    label: locationCode,
  }));
}

function locationHint(snapshot: DeckDeviceSnapshot | null | undefined, locationCode: string) {
  const normalized = locationCode.trim().toUpperCase();
  if (!normalized) {
    return "Choose a deck slot.";
  }
  const location = (snapshot?.locations ?? []).find((item) => item.location_code === normalized);
  if (!location) {
    return "Deck slot available.";
  }
  if (location.occupancy_type === "empty") {
    return "Empty slot.";
  }
  if (location.occupancy_type === "plate") {
    return location.barcode
      ? `Occupied by plate ${location.barcode}.`
      : `Occupied by plate ${location.plate_id ?? "unknown"}.`;
  }
  if (location.occupancy_type === "tip_rack") {
    return location.rack_type
      ? `Occupied by ${titleCase(location.rack_type)} tip rack.`
      : `Occupied by tip rack ${location.tip_rack_id ?? "unknown"}.`;
  }
  return "Conflict: plate and tip rack already present.";
}

function locationTone(snapshot: DeckDeviceSnapshot | null | undefined, locationCode: string): DeckOccupancyType {
  const normalized = locationCode.trim().toUpperCase();
  const location = (snapshot?.locations ?? []).find((item) => item.location_code === normalized);
  return location?.occupancy_type ?? "empty";
}

type DeckLocationPickerProps = {
  value: string;
  options: DeckOption[];
  snapshot?: DeckDeviceSnapshot | null;
  onChange: (value: string) => void;
  placeholder?: string;
};

type DeckSelectProps = {
  value: string;
  options: DeckOption[];
  onChange: (value: string) => void;
  placeholder?: string;
};

function DeckSelect({ value, options, onChange, placeholder = "Choose option" }: DeckSelectProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const selected = options.find((option) => option.value === value);

  useEffect(() => {
    function handlePointerDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  return (
    <div className="deck-slot-picker" ref={rootRef}>
      <button
        aria-expanded={open}
        className={`deck-slot-picker__trigger ${open ? "is-open" : ""}`}
        onClick={() => setOpen((current) => !current)}
        type="button"
      >
        <span className={`deck-slot-picker__value ${selected ? "" : "is-placeholder"}`}>{selected?.label ?? placeholder}</span>
        <span className="deck-slot-picker__chevron" />
      </button>
      {open ? (
        <div className="deck-slot-picker__panel">
          <p className="deck-slot-picker__caption">Select an option</p>
          <div className="deck-slot-picker__list">
            {options.map((option) => (
              <button
                className={`deck-slot-picker__row ${option.value === value ? "is-selected" : ""}`}
                key={option.value}
                onClick={() => {
                  onChange(option.value);
                  setOpen(false);
                }}
                type="button"
              >
                <span>{option.label}</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function DeckLocationPicker({ value, options, snapshot, onChange, placeholder = "Choose slot" }: DeckLocationPickerProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function handlePointerDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  return (
    <div className="deck-slot-picker" ref={rootRef}>
      <button
        aria-expanded={open}
        className={`deck-slot-picker__trigger ${open ? "is-open" : ""}`}
        onClick={() => setOpen((current) => !current)}
        type="button"
      >
        <span className={`deck-slot-picker__value ${value ? "" : "is-placeholder"}`}>{value || placeholder}</span>
        <span className="deck-slot-picker__chevron" />
      </button>
      {open ? (
        <div className="deck-slot-picker__panel">
          <p className="deck-slot-picker__caption">Select a deck slot</p>
          <div className="deck-slot-picker__grid">
            {options.map((option) => {
              const tone = locationTone(snapshot, option.value);
              return (
                <button
                  className={`deck-slot-picker__option is-${tone} ${option.value === value ? "is-selected" : ""}`}
                  key={option.value}
                  onClick={() => {
                    onChange(option.value);
                    setOpen(false);
                  }}
                  type="button"
                >
                  <strong>{option.value}</strong>
                  <small>{titleCase(tone)}</small>
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function buildPlateOptions(snapshot?: DeckDeviceSnapshot | null): DeckOption[] {
  return (snapshot?.locations ?? [])
    .filter((location) => location.occupancy_type === "plate" && location.plate_id !== undefined && location.plate_id !== null)
    .map((location) => ({
      value: String(location.plate_id),
      label: location.barcode ? `${location.barcode} (${location.location_code})` : `Plate ${location.plate_id} (${location.location_code})`,
    }));
}

function buildTipRackOptions(snapshot?: DeckDeviceSnapshot | null): DeckOption[] {
  return (snapshot?.locations ?? [])
    .filter((location) => location.occupancy_type === "tip_rack" && location.tip_rack_id !== undefined && location.tip_rack_id !== null)
    .map((location) => ({
      value: String(location.tip_rack_id),
      label: location.rack_type ? `${titleCase(location.rack_type)} (${location.location_code})` : `Tip rack ${location.tip_rack_id} (${location.location_code})`,
    }));
}

function AuditFeed({ items }: { items: DeckActionEvent[] }) {
  return (
    <div className="deck-audit-feed">
      {items.length > 0 ? (
        items.map((item) => (
          <article className="deck-audit-feed__item" key={item.action_id}>
            <div className="deck-audit-feed__header">
              <StatusBadge value={item.status} />
              <span className="muted">{formatTimestamp(item.requested_at)}</span>
            </div>
            <strong>{titleCase(item.kind)}</strong>
            <p>{item.summary}</p>
            {item.detail ? <p className="muted">{item.detail}</p> : null}
            <div className="deck-audit-feed__meta">
              {item.actor ? <span>Actor: {item.actor}</span> : null}
              {item.completed_at ? <span>Finished: {formatTimestamp(item.completed_at)}</span> : null}
            </div>
          </article>
        ))
      ) : (
        <div className="callout">No deck mutations have been recorded for this device yet.</div>
      )}
    </div>
  );
}

export function DeckDevicePage({ deviceId }: { deviceId: string }) {
  const query = usePollingResource(() => getDeckDevice(deviceId), {
    intervalMs: 8000,
    dependencies: [deviceId],
  });
  const snapshot = query.data;
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [createPlateLocation, setCreatePlateLocation] = useState("");
  const [createPlateBarcode, setCreatePlateBarcode] = useState("");
  const [createPlateLayout, setCreatePlateLayout] = useState<"96" | "12" | "6" | "8trough">("96");
  const [createPlateInitialVolume, setCreatePlateInitialVolume] = useState("0");
  const [createPlateIsStock, setCreatePlateIsStock] = useState(false);
  const [createPlateFilledWells, setCreatePlateFilledWells] = useState("");

  const [createTipRackLocation, setCreateTipRackLocation] = useState("");
  const [createTipRackKind, setCreateTipRackKind] = useState("standard");
  const [createTipRackLayout, setCreateTipRackLayout] = useState<"96" | "12">("96");
  const [removePlateId, setRemovePlateId] = useState("");
  const [removeTipRackId, setRemoveTipRackId] = useState("");
  const [selectedEntityType, setSelectedEntityType] = useState<"plate" | "tip_rack" | null>(null);
  const [selectedEntityId, setSelectedEntityId] = useState<string>("");
  const [loadedPlate, setLoadedPlate] = useState<DeckPlateStatus | null>(null);
  const [loadedTipRack, setLoadedTipRack] = useState<DeckTipRackStatus | null>(null);
  const [inspectBusy, setInspectBusy] = useState(false);
  const [plateInspectorLocation, setPlateInspectorLocation] = useState("");
  const [plateInspectorBarcode, setPlateInspectorBarcode] = useState("");
  const [selectedWellCode, setSelectedWellCode] = useState("");
  const [wellInspectorVolume, setWellInspectorVolume] = useState("0");
  const [wellInspectorIsStock, setWellInspectorIsStock] = useState(false);
  const [wellInspectorAbsorbance, setWellInspectorAbsorbance] = useState("");
  const [tipRackInspectorLocation, setTipRackInspectorLocation] = useState("");
  const [tipRackInspectorKind, setTipRackInspectorKind] = useState("");
  const [selectedTipCode, setSelectedTipCode] = useState("");

  const initialisedForDevice = useRef<string | null>(null);
  const inspectorSeed = useRef<string | null>(null);

  const plateOptions = buildPlateOptions(snapshot);
  const tipRackOptions = buildTipRackOptions(snapshot);
  const locationOptions = buildLocationOptions(snapshot);
  const plates = snapshot?.plates ?? [];
  const tipRacks = snapshot?.tip_racks ?? [];
  const selectedPlate = selectedEntityType === "plate" ? loadedPlate ?? plates.find((item) => String(item.plate_id) === selectedEntityId) ?? null : null;
  const selectedTipRack = selectedEntityType === "tip_rack" ? loadedTipRack ?? tipRacks.find((item) => String(item.tip_rack_id) === selectedEntityId) ?? null : null;
  const selectedWell = selectedPlate?.wells.find((well) => well.well_code === selectedWellCode) ?? null;

  useEffect(() => {
    if (!snapshot || initialisedForDevice.current === String(snapshot.device_id)) {
      return;
    }

    const firstPlate = buildPlateOptions(snapshot)[0]?.value ?? "";
    const firstTipRack = buildTipRackOptions(snapshot)[0]?.value ?? "";
    const firstLocation = buildLocationOptions(snapshot)[0]?.value ?? "";

    setCreatePlateLocation(firstLocation);
    setCreateTipRackLocation(firstLocation);
    setRemovePlateId(firstPlate);
    setRemoveTipRackId(firstTipRack);
    initialisedForDevice.current = String(snapshot.device_id);
  }, [snapshot]);

  useEffect(() => {
    if (!snapshot) {
      return;
    }
    const occupied = (snapshot.locations ?? []).find((location) => location.occupancy_type === "plate" || location.occupancy_type === "tip_rack");
    if (!occupied) {
      setSelectedEntityType(null);
      setSelectedEntityId("");
      inspectorSeed.current = null;
      return;
    }
    if (selectedEntityType === "plate" && selectedEntityId && plates.some((item) => String(item.plate_id) === selectedEntityId)) {
      return;
    }
    if (selectedEntityType === "tip_rack" && selectedEntityId && tipRacks.some((item) => String(item.tip_rack_id) === selectedEntityId)) {
      return;
    }
    if (occupied.occupancy_type === "plate" && occupied.plate_id != null) {
      setSelectedEntityType("plate");
      setSelectedEntityId(String(occupied.plate_id));
    } else if (occupied.occupancy_type === "tip_rack" && occupied.tip_rack_id != null) {
      setSelectedEntityType("tip_rack");
      setSelectedEntityId(String(occupied.tip_rack_id));
    }
  }, [snapshot, selectedEntityId, selectedEntityType, plates, tipRacks]);

  useEffect(() => {
    if (!selectedPlate) {
      return;
    }
    const seedKey = `plate:${selectedPlate.plate_id}`;
    if (inspectorSeed.current === seedKey) {
      return;
    }
    setPlateInspectorLocation(selectedPlate.deck_location);
    setPlateInspectorBarcode(selectedPlate.barcode ?? "");
    const preferredWell = selectedPlate.wells.find((well) => well.volume_ul > 0 || well.is_stock) ?? selectedPlate.wells[0] ?? null;
    setSelectedWellCode(preferredWell?.well_code ?? "");
    inspectorSeed.current = seedKey;
  }, [selectedPlate]);

  useEffect(() => {
    if (!selectedTipRack) {
      return;
    }
    const seedKey = `tip:${selectedTipRack.tip_rack_id}`;
    if (inspectorSeed.current === seedKey) {
      return;
    }
    setTipRackInspectorLocation(selectedTipRack.deck_location);
    setTipRackInspectorKind(selectedTipRack.rack_type ?? "");
    const preferredTip = selectedTipRack.tips.find((tip) => !tip.used) ?? selectedTipRack.tips[0] ?? null;
    setSelectedTipCode(preferredTip?.tip_code ?? "");
    inspectorSeed.current = seedKey;
  }, [selectedTipRack]);

  useEffect(() => {
    if (!selectedPlate || !selectedWellCode) {
      return;
    }
    const selectedWell = selectedPlate.wells.find((well) => well.well_code === selectedWellCode);
    if (!selectedWell) {
      return;
    }
    setWellInspectorVolume(String(selectedWell.volume_ul ?? 0));
    setWellInspectorIsStock(Boolean(selectedWell.is_stock));
    setWellInspectorAbsorbance(selectedWell.absorbance == null ? "" : String(selectedWell.absorbance));
  }, [selectedPlate, selectedWellCode]);

  async function refreshLoadedEntity() {
    const plateId = selectedEntityType === "plate" ? numberOrNull(selectedEntityId) : null;
    if (plateId !== null) {
      const detail = await getDeckPlate(deviceId, plateId);
      setLoadedPlate(detail);
      return;
    }
    const tipRackId = selectedEntityType === "tip_rack" ? numberOrNull(selectedEntityId) : null;
    if (tipRackId !== null) {
      const detail = await getDeckTipRack(deviceId, tipRackId);
      setLoadedTipRack(detail);
    }
  }

  async function runMutation(label: string, task: () => Promise<void>, successMessage: string) {
    setBusyAction(label);
    setError(null);
    setFeedback(null);
    try {
      await task();
      setFeedback(successMessage);
      await query.reload();
      await refreshLoadedEntity();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Deck mutation failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function onCreatePlateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runMutation(`Create a plate in location ${createPlateLocation || "unknown"} for device ${deviceId}?`, async () => {
      const filledWells = createPlateFilledWells
        .split(",")
        .map((value) => value.trim().toUpperCase())
        .filter(Boolean);
      await createDeckPlate(deviceId, {
        location_code: createPlateLocation,
        barcode: createPlateBarcode.trim() || null,
        layout_name: createPlateLayout,
        initial_volume_ul: Number(createPlateInitialVolume || "0"),
        is_stock: createPlateIsStock,
        filled_wells: filledWells,
      });
    }, "Plate created.");
  }

  async function onCreateTipRackSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runMutation(`Create a tip rack in location ${createTipRackLocation || "unknown"} for device ${deviceId}?`, async () => {
      await createDeckTipRack(deviceId, {
        location_code: createTipRackLocation,
        rack_kind: createTipRackKind,
        layout_name: createTipRackLayout,
      });
    }, "Tip rack created.");
  }

  function inspectPlate(plate: DeckPlateStatus) {
    setLoadedTipRack(null);
    setLoadedPlate(plate);
    setSelectedEntityType("plate");
    setSelectedEntityId(String(plate.plate_id));
    inspectorSeed.current = null;
  }

  async function inspectPlateById(plateId: number) {
    setSelectedEntityType("plate");
    setSelectedEntityId(String(plateId));
    setLoadedTipRack(null);
    setLoadedPlate(null);
    inspectorSeed.current = null;
    setInspectBusy(true);
    setError(null);
    try {
      const detail = await getDeckPlate(deviceId, plateId);
      inspectPlate(detail);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Failed to load plate detail");
    } finally {
      setInspectBusy(false);
    }
  }

  function inspectTipRack(tipRack: DeckTipRackStatus) {
    setLoadedPlate(null);
    setLoadedTipRack(tipRack);
    setSelectedEntityType("tip_rack");
    setSelectedEntityId(String(tipRack.tip_rack_id));
    inspectorSeed.current = null;
  }

  async function inspectTipRackById(tipRackId: number) {
    setSelectedEntityType("tip_rack");
    setSelectedEntityId(String(tipRackId));
    setLoadedPlate(null);
    setLoadedTipRack(null);
    inspectorSeed.current = null;
    setInspectBusy(true);
    setError(null);
    try {
      const detail = await getDeckTipRack(deviceId, tipRackId);
      inspectTipRack(detail);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Failed to load tip rack detail");
    } finally {
      setInspectBusy(false);
    }
  }

  async function onPlateInspectorSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const plateId = numberOrNull(selectedEntityType === "plate" ? selectedEntityId : "");
    if (plateId === null) {
      setError("Select a plate from monitoring before editing it.");
      return;
    }
    await runMutation(`Update plate ${plateId} for device ${deviceId}?`, async () => {
      await updateDeckPlate(deviceId, plateId, {
        location_code: plateInspectorLocation.trim() || undefined,
        barcode: plateInspectorBarcode.trim() || undefined,
      });
    }, "Plate updated.");
  }

  async function onTipRackInspectorSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const tipRackId = numberOrNull(selectedEntityType === "tip_rack" ? selectedEntityId : "");
    if (tipRackId === null) {
      setError("Select a tip rack from monitoring before editing it.");
      return;
    }
    await runMutation(`Update tip rack ${tipRackId} for device ${deviceId}?`, async () => {
      await updateDeckTipRack(deviceId, tipRackId, {
        location_code: tipRackInspectorLocation.trim() || undefined,
        rack_kind: tipRackInspectorKind.trim() || undefined,
      });
    }, "Tip rack updated.");
  }

  async function onRemovePlateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const plateId = numberOrNull(removePlateId);
    if (plateId === null) {
      setError("Select a plate to remove.");
      return;
    }
    await runMutation(`Remove plate ${plateId} from device ${deviceId}?`, async () => {
      await removeDeckPlate(deviceId, plateId, {});
    }, "Plate removed.");
  }

  async function onRemoveTipRackSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const tipRackId = numberOrNull(removeTipRackId);
    if (tipRackId === null) {
      setError("Select a tip rack to remove.");
      return;
    }
    await runMutation(`Remove tip rack ${tipRackId} from device ${deviceId}?`, async () => {
      await removeDeckTipRack(deviceId, tipRackId, {});
    }, "Tip rack removed.");
  }

  async function onWellEditSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const plateId = numberOrNull(selectedEntityType === "plate" ? selectedEntityId : "");
    if (plateId === null) {
      setError("Select a plate from monitoring before updating a well.");
      return;
    }
    const update: DeckBulkWellUpdatePayload["updates"][number] = {
      well_code: selectedWellCode.trim().toUpperCase(),
      volume_ul: numberOrNull(wellInspectorVolume),
      is_stock: wellInspectorIsStock,
      absorbance: wellInspectorAbsorbance.trim() ? Number(wellInspectorAbsorbance) : null,
    };
    await runMutation(`Update well ${update.well_code} on plate ${plateId}?`, async () => {
      await updateDeckWell(deviceId, plateId, update);
    }, "Well updated.");
  }

  async function onTipToggleSubmit(tipCode: string, used: boolean) {
    const tipRackId = numberOrNull(selectedEntityType === "tip_rack" ? selectedEntityId : "");
    if (tipRackId === null) {
      setError("Select a tip rack from monitoring before updating a tip.");
      return;
    }
    const update: DeckBulkTipUpdatePayload["updates"][number] = {
      tip_code: tipCode.trim().toUpperCase(),
      used,
    };
    await runMutation(`Update tip ${update.tip_code} on rack ${tipRackId}?`, async () => {
      await updateDeckTip(deviceId, tipRackId, update);
    }, "Tip updated.");
  }

  return (
    <div className="deck-page deck-page--detail">
      <section className="deck-hero deck-hero--detail">
        <div className="deck-hero__copy">
          <p className="eyebrow">Deck inventory</p>
          <h2>{snapshot ? snapshot.name : `Device ${deviceId}`}</h2>
          <p className="muted">
            Monitoring stays separate from inventory edits. Every change below is targeted to a plate, rack, well, or tip and is written through the deck API.
          </p>
        </div>
        <div className="deck-hero__actions">
          <Link className="button-ghost" href="/deck">
            Back to overview
          </Link>
          <button className="button" onClick={() => void query.reload()} type="button">
            Refresh snapshot
          </button>
        </div>
      </section>

      <DataState empty={!snapshot} error={query.error} isLoading={query.isLoading}>
        {snapshot ? (
          <>
            <section className="deck-surface-grid deck-surface-grid--controls">
              <SectionCard eyebrow="Monitoring" title="Current deck snapshot">
                <div className="deck-status-panel">
                  <div className="deck-status-panel__header">
                    <div>
                      <p className="eyebrow">Deck</p>
                      <strong>{snapshot.link_status === "linked" ? "Linked" : "Deck status"}</strong>
                    </div>
                    <StatusBadge value={snapshot.link_status} />
                  </div>
                  <p className="muted">{deviceSummary(snapshot)}</p>
                  <div className="deck-metrics">
                    <span>{snapshot.locations_occupied}/{snapshot.locations_total} occupied</span>
                    <span>{snapshot.wells_empty}/{snapshot.wells_total} wells empty</span>
                    <span>{snapshot.plates_total} plates</span>
                    <span>{snapshot.tip_racks_total} tip racks</span>
                    <span>{snapshot.tips_used}/{snapshot.tips_total} tips used</span>
                    <span>Last sync {formatTimestamp(snapshot.updated_at)}</span>
                  </div>
                </div>

                <div className="deck-location-grid deck-location-grid--detail">
                  {(snapshot.locations ?? []).map((location) => (
                    (() => {
                      const plateId = location.plate_id;
                      const tipRackId = location.tip_rack_id;

                      return (
                        <article className="deck-location-card" key={location.location_code}>
                          <div className="deck-location-card__header">
                            <strong>{location.location_code}</strong>
                            <StatusBadge value={location.occupancy_type} />
                          </div>
                          <p className="muted">{locationSummary(location)}</p>
                          <div className="deck-location-card__meta">
                            <span>{location.plate_count} plates</span>
                            <span>{location.tip_rack_count} tip racks</span>
                            <span>{formatRelativeNumber(location.total_volume_ul, 0)} uL</span>
                          </div>
                          {location.occupancy_type === "plate" && plateId != null ? (
                            <button
                              className="button-ghost"
                              onClick={() => {
                                void inspectPlateById(plateId);
                              }}
                              type="button"
                            >
                              {inspectBusy && selectedEntityType === "plate" && selectedEntityId === String(plateId)
                                ? "Loading..."
                                : "Inspect plate"}
                            </button>
                          ) : null}
                          {location.occupancy_type === "tip_rack" && tipRackId != null ? (
                            <button
                              className="button-ghost"
                              onClick={() => {
                                void inspectTipRackById(tipRackId);
                              }}
                              type="button"
                            >
                              {inspectBusy && selectedEntityType === "tip_rack" && selectedEntityId === String(tipRackId)
                                ? "Loading..."
                                : "Inspect tip rack"}
                            </button>
                          ) : null}
                          {location.occupancy_type === "conflict" ? (
                            <div className="deck-location-card__actions">
                              {plateId != null ? (
                                <button
                                  className="button-ghost"
                                  onClick={() => {
                                    void inspectPlateById(plateId);
                                  }}
                                  type="button"
                                >
                                  Inspect plate
                                </button>
                              ) : null}
                              {tipRackId != null ? (
                                <button
                                  className="button-ghost"
                                  onClick={() => {
                                    void inspectTipRackById(tipRackId);
                                  }}
                                  type="button"
                                >
                                  Inspect tip rack
                                </button>
                              ) : null}
                            </div>
                          ) : null}
                        </article>
                      );
                    })()
                  ))}
                </div>

                {selectedPlate ? (
                  <section className="deck-inspector">
                    <div className="deck-inspector__header">
                      <div>
                        <p className="eyebrow">Active editor</p>
                        <h3>{selectedPlate.barcode ? `Plate ${selectedPlate.barcode}` : `Plate ${selectedPlate.plate_id}`}</h3>
                      </div>
                      <StatusBadge value="plate" />
                    </div>
                    <div className="deck-inspector__summary">
                      <span>{selectedPlate.deck_location}</span>
                      <span>{selectedPlate.empty_well_count}/{selectedPlate.well_count} wells empty</span>
                      <span>{selectedPlate.stock_well_count} stock wells</span>
                      <span>{formatRelativeNumber(selectedPlate.total_volume_ul, 0)} uL total</span>
                    </div>
                    <div className="deck-inspector__layout deck-inspector__layout--stacked">
                      <form className="stack deck-action-card deck-action-card--wide" onSubmit={onPlateInspectorSubmit}>
                        <strong>Plate settings</strong>
                        <div className="field-grid">
                          <div className="field">
                            <label>Location</label>
                            <DeckLocationPicker onChange={setPlateInspectorLocation} options={locationOptions} snapshot={snapshot} value={plateInspectorLocation} />
                            <small className="muted">{locationHint(snapshot, plateInspectorLocation)}</small>
                          </div>
                          <div className="field">
                            <label>Barcode</label>
                            <input onChange={(event) => setPlateInspectorBarcode(event.target.value)} value={plateInspectorBarcode} />
                          </div>
                        </div>
                        <button className="button-ghost" disabled={busyAction !== null} type="submit">
                          Save plate settings
                        </button>
                      </form>
                      <div className="deck-plate-editor deck-plate-editor--stacked">
                        <div className={`deck-plate-grid deck-plate-grid--${selectedPlate.layout_name}`}>
                          {selectedPlate.wells.map((well) => (
                            <button
                              className={`deck-well-button ${well.well_code === selectedWellCode ? "is-selected" : ""} ${well.is_stock ? "is-stock" : ""} ${well.volume_ul > 0 ? "is-filled" : "is-empty"}`}
                              key={well.well_code}
                              onClick={() => setSelectedWellCode(well.well_code)}
                              type="button"
                            >
                              <span>{well.well_code}</span>
                              <small>{formatRelativeNumber(well.volume_ul, 0)} uL</small>
                            </button>
                          ))}
                        </div>
                        <form className="stack deck-action-card" onSubmit={onWellEditSubmit}>
                          <strong>{selectedWell ? `Edit well ${selectedWell.well_code}` : "Select a well"}</strong>
                          <div className="field-grid">
                            <div className="field">
                              <label>Volume (uL)</label>
                              <input onChange={(event) => setWellInspectorVolume(event.target.value)} type="number" min="0" step="0.1" value={wellInspectorVolume} />
                            </div>
                            <div className="field">
                              <label>Absorbance</label>
                              <input onChange={(event) => setWellInspectorAbsorbance(event.target.value)} type="number" step="0.001" value={wellInspectorAbsorbance} />
                            </div>
                            <label className="field field--checkbox">
                              <span>Stock well</span>
                              <input checked={wellInspectorIsStock} onChange={(event) => setWellInspectorIsStock(event.target.checked)} type="checkbox" />
                            </label>
                          </div>
                          <button className="button" disabled={busyAction !== null || !selectedWell} type="submit">
                            Save well
                          </button>
                        </form>
                      </div>
                    </div>
                  </section>
                ) : null}

                {selectedTipRack ? (
                  <section className="deck-inspector">
                    <div className="deck-inspector__header">
                      <div>
                        <p className="eyebrow">Active editor</p>
                        <h3>{selectedTipRack.rack_type ? `${titleCase(selectedTipRack.rack_type)} tip rack` : `Tip rack ${selectedTipRack.tip_rack_id}`}</h3>
                      </div>
                      <StatusBadge value="tip_rack" />
                    </div>
                    <div className="deck-inspector__summary">
                      <span>{selectedTipRack.deck_location}</span>
                      <span>{selectedTipRack.used_tip_count}/{selectedTipRack.tip_count} tips used</span>
                    </div>
                    <div className="deck-inspector__layout deck-inspector__layout--stacked">
                      <form className="stack deck-action-card deck-action-card--wide" onSubmit={onTipRackInspectorSubmit}>
                        <strong>Tip rack settings</strong>
                        <div className="field-grid">
                          <div className="field">
                            <label>Location</label>
                            <DeckLocationPicker onChange={setTipRackInspectorLocation} options={locationOptions} snapshot={snapshot} value={tipRackInspectorLocation} />
                            <small className="muted">{locationHint(snapshot, tipRackInspectorLocation)}</small>
                          </div>
                          <div className="field">
                            <label>Kind</label>
                            <input onChange={(event) => setTipRackInspectorKind(event.target.value)} value={tipRackInspectorKind} />
                          </div>
                        </div>
                        <button className="button-ghost" disabled={busyAction !== null} type="submit">
                          Save tip rack settings
                        </button>
                      </form>
                      <div className="deck-tip-editor deck-plate-editor--stacked">
                        <div className={`deck-plate-grid deck-plate-grid--${selectedTipRack.layout_name}`}>
                          {selectedTipRack.tips.map((tip) => (
                            <button
                              className={`deck-well-button deck-well-button--tip ${tip.tip_code === selectedTipCode ? "is-selected" : ""} ${tip.used ? "is-used" : "is-ready"}`}
                              key={tip.tip_code}
                              onClick={() => {
                                setSelectedTipCode(tip.tip_code);
                                void onTipToggleSubmit(tip.tip_code, !tip.used);
                              }}
                              type="button"
                            >
                              <span>{tip.tip_code}</span>
                              <small>{tip.used ? "Used" : "Ready"}</small>
                            </button>
                          ))}
                        </div>
                        <div className="deck-action-card deck-tip-editor__help">
                          <strong>{selectedTipCode ? `Tip ${selectedTipCode}` : "Click a tip"}</strong>
                          <p className="muted">Click any tip in the rack map to toggle it between ready and used.</p>
                        </div>
                      </div>
                    </div>
                  </section>
                ) : null}
              </SectionCard>
            </section>

            <section className="deck-surface-grid deck-surface-grid--controls">
              <SectionCard eyebrow="Mutations" title="Create and remove inventory">
                <div className="deck-action-grid">
                  <form className="stack deck-action-card" onSubmit={onCreatePlateSubmit}>
                    <strong>Create plate</strong>
                    <div className="field-grid">
                      <div className="field">
                        <label>Location</label>
                        <DeckLocationPicker onChange={setCreatePlateLocation} options={locationOptions} snapshot={snapshot} value={createPlateLocation} />
                        <small className="muted">{locationHint(snapshot, createPlateLocation)}</small>
                      </div>
                      <div className="field">
                        <label>Layout</label>
                        <DeckSelect
                          onChange={(value) => {
                            const layout = value as "96" | "12" | "6" | "8trough";
                            setCreatePlateLayout(layout);
                            if (layout === "8trough" && createPlateInitialVolume === "0") {
                              setCreatePlateInitialVolume("19000");
                              setCreatePlateIsStock(true);
                              setCreatePlateFilledWells("A1, A2, A3");
                            }
                          }}
                          options={[
                            { value: "96", label: "96 wells" },
                            { value: "12", label: "12 wells" },
                            { value: "6", label: "6 wells" },
                            { value: "8trough", label: "8-trough reservoir (A1–A8)" },
                          ]}
                          value={createPlateLayout}
                        />
                      </div>
                      <div className="field">
                        <label>Initial volume (uL)</label>
                        <input onChange={(event) => setCreatePlateInitialVolume(event.target.value)} type="number" min="0" step="0.1" value={createPlateInitialVolume} />
                      </div>
                      <div className="field">
                        <label>Barcode</label>
                        <input onChange={(event) => setCreatePlateBarcode(event.target.value)} value={createPlateBarcode} />
                      </div>
                      <div className="field field--wide">
                        <label>Filled wells</label>
                        <input onChange={(event) => setCreatePlateFilledWells(event.target.value)} placeholder="A1, A2, B1" value={createPlateFilledWells} />
                        <small className="muted">Leave blank to seed the full layout. Add codes to limit the initial filled wells.</small>
                      </div>
                      <label className="field field--checkbox">
                        <span>Mark filled wells as stock</span>
                        <input checked={createPlateIsStock} onChange={(event) => setCreatePlateIsStock(event.target.checked)} type="checkbox" />
                      </label>
                    </div>
                    <button className="button" disabled={busyAction !== null} type="submit">
                      Create plate
                    </button>
                  </form>

                  <form className="stack deck-action-card" onSubmit={onCreateTipRackSubmit}>
                    <strong>Create tip rack</strong>
                    <div className="field-grid">
                      <div className="field">
                        <label>Location</label>
                        <DeckLocationPicker onChange={setCreateTipRackLocation} options={locationOptions} snapshot={snapshot} value={createTipRackLocation} />
                        <small className="muted">{locationHint(snapshot, createTipRackLocation)}</small>
                      </div>
                      <div className="field">
                        <label>Kind</label>
                        <input onChange={(event) => setCreateTipRackKind(event.target.value)} value={createTipRackKind} />
                      </div>
                      <div className="field">
                        <label>Layout</label>
                        <DeckSelect
                          onChange={(value) => setCreateTipRackLayout(value as "96" | "12")}
                          options={[
                            { value: "96", label: "96 tips" },
                            { value: "12", label: "12 tips" },
                          ]}
                          value={createTipRackLayout}
                        />
                      </div>
                    </div>
                    <button className="button" disabled={busyAction !== null} type="submit">
                      Create tip rack
                    </button>
                  </form>

                  <form className="stack deck-action-card deck-action-card--danger" onSubmit={onRemovePlateSubmit}>
                    <strong>Remove plate</strong>
                    <div className="field">
                      <label>Plate</label>
                      <DeckSelect onChange={setRemovePlateId} options={plateOptions} placeholder="Choose plate" value={removePlateId} />
                    </div>
                    <button className="button-danger" disabled={busyAction !== null} type="submit">
                      Remove plate
                    </button>
                  </form>

                  <form className="stack deck-action-card deck-action-card--danger" onSubmit={onRemoveTipRackSubmit}>
                    <strong>Remove tip rack</strong>
                    <div className="field">
                      <label>Tip rack</label>
                      <DeckSelect onChange={setRemoveTipRackId} options={tipRackOptions} placeholder="Choose tip rack" value={removeTipRackId} />
                    </div>
                    <button className="button-danger" disabled={busyAction !== null} type="submit">
                      Remove tip rack
                    </button>
                  </form>
                </div>
              </SectionCard>
            </section>

            <section className="deck-surface-grid deck-surface-grid--controls">
              <SectionCard eyebrow="Audit" title="Action feed">
                <AuditFeed items={snapshot.activity_feed ?? []} />
              </SectionCard>
            </section>

            {error ? <div className="state-banner state-banner--error">{error}</div> : null}
            {feedback ? <div className="state-banner">{feedback}</div> : null}
          </>
        ) : null}
      </DataState>
    </div>
  );
}
