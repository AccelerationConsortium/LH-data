import {
  DeckBulkTipUpdatePayload,
  DeckBulkWellUpdatePayload,
  DeckCreatePlatePayload,
  DeckCreateTipRackPayload,
  DeckDeviceDetailResponse,
  DeckDeviceListResponse,
  DeckMovePlatePayload,
  DeckMoveTipRackPayload,
  DeckPlateStatus,
  DeckTipRackStatus,
  DeckUpdatePlatePayload,
  DeckUpdateTipRackPayload,
  AnalysisMethodListResponse,
  AnalysisProfileListResponse,
  CampaignDetail,
  CampaignListResponse,
  CampaignResultsSummaryResponse,
  CampaignStateResponse,
  CampaignSuggestionsResponse,
  CampaignTimelineResponse,
  DeviceListResponse,
  DeviceLogListResponse,
  DeviceResponse,
  LiquidListResponse,
  LiquidResponse,
  OptimizerListResponse,
  StrategyListResponse,
  SuggestionDetail,
} from "@/lib/types";

const API_ROOT = "/api/suggestion";
const DECK_API_ROOT = "/api/deck";

async function parseError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: string };
    if (payload?.detail) {
      return payload.detail;
    }
  } catch {
    // fall through
  }
  return `${response.status} ${response.statusText}`;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_ROOT}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function listCampaigns(searchParams?: URLSearchParams) {
  const suffix = searchParams?.toString() ? `?${searchParams.toString()}` : "";
  return apiRequest<CampaignListResponse>(`/v1/campaigns${suffix}`);
}

export function getCampaign(campaignId: number | string) {
  return apiRequest<CampaignDetail>(`/v1/campaigns/${campaignId}`);
}

export function getCampaignState(campaignId: number | string) {
  return apiRequest<CampaignStateResponse>(`/v1/campaigns/${campaignId}/state`);
}

export function getCampaignTimeline(campaignId: number | string) {
  return apiRequest<CampaignTimelineResponse>(`/v1/campaigns/${campaignId}/timeline`);
}

export function getCampaignResultsSummary(campaignId: number | string) {
  return apiRequest<CampaignResultsSummaryResponse>(`/v1/campaigns/${campaignId}/results-summary`);
}

export function listCampaignSuggestions(campaignId: number | string, searchParams?: URLSearchParams) {
  const suffix = searchParams?.toString() ? `?${searchParams.toString()}` : "";
  return apiRequest<CampaignSuggestionsResponse>(`/v1/campaigns/${campaignId}/suggestions${suffix}`);
}

export function getSuggestionDetail(suggestionId: number | string) {
  return apiRequest<SuggestionDetail>(`/v1/suggestions/${suggestionId}`);
}

export function createCampaign(payload: Record<string, unknown>) {
  return apiRequest<{ campaign_id: number; status: string }>(`/v1/campaigns`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function campaignAction(campaignId: number | string, action: "start" | "pause" | "resume") {
  return apiRequest(`/v1/campaigns/${campaignId}/${action}`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function stopCampaign(campaignId: number | string, reason: string) {
  return apiRequest(`/v1/campaigns/${campaignId}/stop`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function listDevices(includeActiveCampaignSummary = false) {
  // Deck data now comes from the dedicated deck surface, not the device registry.
  const searchParams = new URLSearchParams();
  if (includeActiveCampaignSummary) {
    searchParams.set("include_active_campaign_summary", "true");
  }
  const search = searchParams.toString() ? `?${searchParams.toString()}` : "";
  return apiRequest<DeviceListResponse>(`/v1/devices${search}`);
}

export function createDevice(payload: Record<string, unknown>) {
  return apiRequest<DeviceResponse>(`/v1/devices`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateDevice(deviceId: number | string, payload: Record<string, unknown>) {
  return apiRequest<DeviceResponse>(`/v1/devices/${deviceId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function listLiquids() {
  return apiRequest<LiquidListResponse>(`/v1/liquids`);
}

export function getLiquid(liquidId: number | string) {
  return apiRequest<LiquidResponse>(`/v1/liquids/${liquidId}`);
}

export function createLiquid(payload: Record<string, unknown>) {
  return apiRequest(`/v1/liquids`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateLiquid(liquidId: number | string, payload: Record<string, unknown>) {
  return apiRequest(`/v1/liquids/${liquidId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function listAnalysisProfiles() {
  return apiRequest<AnalysisProfileListResponse>(`/v1/analysis-profiles`);
}

export function createAnalysisProfile(payload: Record<string, unknown>) {
  return apiRequest(`/v1/analysis-profiles`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAnalysisProfile(profileId: number | string, payload: Record<string, unknown>) {
  return apiRequest(`/v1/analysis-profiles/${profileId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function listStrategies() {
  return apiRequest<StrategyListResponse>(`/v1/strategies`);
}

export function listOptimizers() {
  return apiRequest<OptimizerListResponse>(`/v1/optimizers`);
}

export function listDeviceLogs(deviceId: number | string, limit = 200) {
  return apiRequest<DeviceLogListResponse>(`/v1/devices/${deviceId}/logs?limit=${limit}`);
}

export function createDeviceLog(deviceId: number | string, payload: Record<string, unknown>) {
  return apiRequest(`/v1/devices/${deviceId}/logs`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listAnalysisMethods() {
  return apiRequest<AnalysisMethodListResponse>(`/v1/analysis-methods`);
}

async function deckRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${DECK_API_ROOT}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function listDeckDevices() {
  return deckRequest<DeckDeviceListResponse>(`/v1/deck/devices`);
}

export function getDeckDevice(deviceId: number | string) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}`);
}

export function getDeckPlate(deviceId: number | string, plateId: number | string) {
  return deckRequest<DeckPlateStatus>(`/v1/deck/devices/${deviceId}/plates/${plateId}`);
}

export function getDeckTipRack(deviceId: number | string, tipRackId: number | string) {
  return deckRequest<DeckTipRackStatus>(`/v1/deck/devices/${deviceId}/tip-racks/${tipRackId}`);
}

export function createDeckPlate(deviceId: number | string, payload: DeckCreatePlatePayload) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/plates`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateDeckPlate(deviceId: number | string, plateId: number | string, payload: DeckUpdatePlatePayload) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/plates/${plateId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function moveDeckPlate(deviceId: number | string, plateId: number | string, payload: DeckMovePlatePayload) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/plates/${plateId}/move`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function removeDeckPlate(deviceId: number | string, plateId: number | string, payload: Record<string, unknown>) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/plates/${plateId}`, {
    method: "DELETE",
    body: JSON.stringify(payload),
  });
}

export function createDeckTipRack(deviceId: number | string, payload: DeckCreateTipRackPayload) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/tip-racks`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateDeckTipRack(
  deviceId: number | string,
  tipRackId: number | string,
  payload: DeckUpdateTipRackPayload,
) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/tip-racks/${tipRackId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function moveDeckTipRack(
  deviceId: number | string,
  tipRackId: number | string,
  payload: DeckMoveTipRackPayload,
) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/tip-racks/${tipRackId}/move`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function removeDeckTipRack(deviceId: number | string, tipRackId: number | string, payload: Record<string, unknown>) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/tip-racks/${tipRackId}`, {
    method: "DELETE",
    body: JSON.stringify(payload),
  });
}

export function bulkUpdateDeckWells(
  deviceId: number | string,
  plateId: number | string,
  payload: DeckBulkWellUpdatePayload,
) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/plates/${plateId}/wells`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function updateDeckWell(
  deviceId: number | string,
  plateId: number | string,
  update: DeckBulkWellUpdatePayload["updates"][number],
) {
  const { well_code } = update;
  if (!well_code) {
    throw new Error("updateDeckWell requires well_code");
  }
  const payload = { ...update };
  delete payload.well_code;
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/plates/${plateId}/wells/${well_code}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function bulkUpdateDeckTips(
  deviceId: number | string,
  tipRackId: number | string,
  payload: DeckBulkTipUpdatePayload,
) {
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/tip-racks/${tipRackId}/tips`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function updateDeckTip(
  deviceId: number | string,
  tipRackId: number | string,
  update: DeckBulkTipUpdatePayload["updates"][number],
) {
  const { tip_code } = update;
  if (!tip_code) {
    throw new Error("updateDeckTip requires tip_code");
  }
  const payload = { ...update };
  delete payload.tip_code;
  return deckRequest<DeckDeviceDetailResponse>(`/v1/deck/devices/${deviceId}/tip-racks/${tipRackId}/tips/${tip_code}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}
