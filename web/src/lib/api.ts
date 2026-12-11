import type { BuildingInfo, MeshNode } from './types';

async function safeJson<T>(url: string, init?: RequestInit): Promise<T | null> {
  try {
    const res = await fetch(url, init);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

async function postJson<T>(url: string, body: unknown, signal?: AbortSignal): Promise<T | null> {
  return safeJson<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
}

async function fetchText(url: string): Promise<string | null> {
  try {
    const res = await fetch(url);
    if (!res.ok) return null;
    return await res.text();
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// RF contract types
// ---------------------------------------------------------------------------

export interface RfEndpoint {
  lat: number;
  lon: number;
  ant_h_m: number;
}

export interface ProfileSample {
  d_m: number;
  ground_m: number;
  object_m: number;
  is_building: boolean;
}

export interface ProfileResult {
  distance_m: number;
  samples: ProfileSample[];
  los: { clear: boolean; min_clearance_m: number; worst_d_m: number };
}

export interface LinkParams {
  frequency_hz: number;
  tx_power_dbm: number;
  tx_gain_dbi: number;
  rx_gain_dbi: number;
  bandwidth_hz: number;
  rx_sensitivity_dbm: number;
  noise_figure_db: number;
  target_margin_db: number;
}

export interface LinkBudget {
  distance_m: number;
  fspl_db: number;
  eirp_dbm: number;
  received_dbm: number;
  noise_dbm: number;
  snr_db: number;
  margin_db: number;
  passes: boolean;
  mcs: string;
  throughput_mbps: number;
  reasons: string[];
}

export interface FresnelPoint {
  d_m: number;
  radius_m: number;
  clearance_m: number;
  passes: boolean;
}

export interface BuildingHit {
  building_id: string;
  d_m: number;
  object_m: number;
}

export interface LinkSuggestion {
  a_ant_h_m: number;
  b_ant_h_m: number;
  margin_db: number;
  passes: boolean;
}

export interface LinkResult {
  result: LinkBudget;
  los: { clear: boolean; min_clearance_m: number; worst_d_m: number };
  fresnel: FresnelPoint[];
  building_hits: BuildingHit[];
  suggestions: LinkSuggestion[];
}

export interface CoverageParams {
  frequency_hz: number;
  tx_power_dbm: number;
  tx_gain_dbi: number;
  rx_sensitivity_dbm: number;
  beam_azimuth_deg: number;
  beamwidth_deg: number;
}

export interface CoverageResult {
  origin: { lat: number; lon: number };
  res_m: number;
  n: number;
  values: number[]; // row-major dBm, -999 = no signal
  min_dbm: number;
  max_dbm: number;
}

export interface Candidate {
  id: string;
  lat: number;
  lon: number;
  ground_elev_m: number;
  roof_height_m: number;
  antenna_h_m: number;
  score: number;
  height_confidence: number;
  hypothetical: true;
}

export interface CandidateEdge {
  a: string;
  b: string;
  distance_m: number;
  rssi_dbm: number;
  snr_db: number;
  margin_db: number;
  passes: boolean;
  fresnel_ok: boolean;
  capacity_mbps: number;
  latency_ms: number;
  install_cost_usd: number;
  failure_prob: number;
}

export interface CandidateGraph {
  candidates: Candidate[];
  edges: CandidateEdge[];
  stats?: Record<string, number>;
}

export type OptimizeStrategy = 'greedy' | 'mst' | 'set_cover' | 'mip';

export interface OptimizeRequest {
  strategy: OptimizeStrategy;
  budget_usd: number;
  gateway_count: number;
  min_link_margin_db: number;
  max_relays: number;
  required_redundancy: number;
  seed: number;
}

export interface OptimizeResponse {
  result: {
    selected_nodes: string[];
    selected_edges: { a: string; b: string }[];
    objective_values: Record<string, number>;
    method: string;
    runtime_s: number;
    baseline_comparison: { name: string; objective_values: Record<string, number>; cost_usd: number }[];
    notes: string[];
  };
}

export interface TrafficRequest {
  gateway_ids: string[];
  demands: 'auto' | { node_id: string; demand_mbps: number }[];
  seed: number;
  duration_s: number;
  failure?: {
    kind: 'single_node' | 'multi_node' | 'random_nodes' | 'gateway' | 'geo_correlated' | 'city_power' | 'weather';
    node_id?: string;
    radius_m?: number;
    epicenter?: { lat: number; lon: number };
    p?: number;
    degradation_db?: number;
  };
}

export interface TrafficSlice {
  t_s: number;
  routed_mbps: number;
  dropped_mbps: number;
  latency_ms_p50: number;
  latency_ms_p95: number;
  active_nodes: number;
  active_links: number;
  utilization: Record<string, number>; // "a|b" -> 0..1
  events: string[];
}

export interface TrafficPartition {
  nodes: string[];
  has_gateway: boolean;
}

export interface TrafficSummary {
  routed_mbps?: number;
  dropped_mbps?: number;
  [k: string]: unknown;
}

export interface TrafficResponse {
  summary: TrafficSummary;
  time_series: TrafficSlice[];
  partitions: TrafficPartition[];
}

export interface BlackoutRequest {
  hours: number;
  grid_restore_hour: number;
  cloud: 'clear' | 'overcast' | 'storm';
  seed: number;
  nodes: 'auto' | { id: string; power_watts: number; battery_wh: number; solar_watts: number }[];
}

export interface BlackoutNodeHour {
  hour: number;
  soc_fraction: number;
  grid_powered: boolean;
  shutdown_hour?: number;
  recovered_hour?: number;
}

export interface BlackoutAvailability {
  hour: number;
  availability_frac: number;
  coverage_pct: number;
}

export interface BlackoutResponse {
  node_timelines: Record<string, BlackoutNodeHour[]>;
  availability: BlackoutAvailability[];
  recommendations: string[];
}

export interface CostPerNode {
  node_id: string;
  name: string;
  total_first_year_usd: number;
  total_pyg: number;
}

export interface CostBomLine {
  category?: string;
  kind?: string;
  description?: string;
  qty?: number;
  unit_usd?: number;
  total_usd?: number;
  [k: string]: unknown;
}

export interface CostsSummary {
  per_node: CostPerNode[];
  project_total_usd: number;
  project_total_pyg: number;
  bom_lines: CostBomLine[];
}

// ---------------------------------------------------------------------------
// Endpoint methods (all fail-soft: null / [] on any failure)
// ---------------------------------------------------------------------------

function nodeToEndpoint(n: MeshNode): RfEndpoint {
  return { lat: n.lat, lon: n.lon, ant_h_m: n.mastHeightM };
}

export const api = {
  search: async (q: string): Promise<SearchResult[]> => {
    if (q.trim().length === 0) return [];
    return (await safeJson<SearchResult[]>(`/api/search?q=${encodeURIComponent(q)}`)) ?? [];
  },
  getBuilding: (id: string) =>
    safeJson<BuildingInfo>(`/api/buildings/${encodeURIComponent(id)}`),
  listProjects: () => safeJson<MeshProject[]>('/api/projects'),
  createProject: (name: string, note?: string) =>
    safeJson<MeshProject>('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      // ProjectCreate takes note/config, not description
      body: JSON.stringify(note ? { name, note } : { name }),
    }),

  // --- RF analysis -------------------------------------------------------
  rfProfile: (a: RfEndpoint, b: RfEndpoint, kFactor?: number) =>
    postJson<ProfileResult>('/api/rf/profile', kFactor != null ? { a, b, k_factor: kFactor } : { a, b }),
  rfLink: (a: RfEndpoint, b: RfEndpoint, params: LinkParams) =>
    postJson<LinkResult>('/api/rf/link', { a, b, params }),

  // --- Coverage (cached per node+params) ---------------------------------
  coverage: (node: MeshNode): Promise<CoverageResult | null> =>
    postJson<CoverageResult>('/api/rf/coverage', {
      node: { lat: node.lat, lon: node.lon, ant_h_m: node.mastHeightM },
      params: {
        frequency_hz: node.params.frequencyMHz * 1e6,
        tx_power_dbm: node.params.txPowerDbm,
        tx_gain_dbi: node.params.antennaGainDbi,
        rx_sensitivity_dbm: node.params.rxSensitivityDbm,
        beam_azimuth_deg: node.params.azimuthDeg,
        beamwidth_deg: node.params.beamwidthDeg,
      },
    }),

  // --- Candidates / optimization -----------------------------------------
  candidates: (maxCandidates?: number, minMarginDb?: number) => {
    const q = new URLSearchParams();
    if (maxCandidates != null) q.set('max_candidates', String(maxCandidates));
    if (minMarginDb != null) q.set('min_margin_db', String(minMarginDb));
    const qs = q.toString();
    return safeJson<CandidateGraph>(`/api/candidates${qs ? `?${qs}` : ''}`);
  },
  optimize: (req: OptimizeRequest) => postJson<OptimizeResponse>('/api/optimize', req),

  // --- Simulation ---------------------------------------------------------
  traffic: (req: TrafficRequest) => postJson<TrafficResponse>('/api/simulate/traffic', req),
  blackout: (req: BlackoutRequest) => postJson<BlackoutResponse>('/api/simulate/blackout', req),

  // --- Costs / exports ----------------------------------------------------
  costsSummary: (projectId: string) => safeJson<CostsSummary>(`/api/costs/summary?project_id=${encodeURIComponent(projectId)}`),
  exportPlan: (projectId: string) => fetchText(`/api/export/${encodeURIComponent(projectId)}/plan.geojson`),
  exportBom: (projectId: string) => fetchText(`/api/export/${encodeURIComponent(projectId)}/bom.csv`),
  exportSummary: (projectId: string) => fetchText(`/api/export/${encodeURIComponent(projectId)}/summary.md`),

  // --- Project store -------------------------------------------------------
  saveProjectNodes: (projectId: string, nodes: MeshNode[]) =>
    Promise.all(
      nodes.map((n) =>
        postJson<{ ok?: boolean }>(`/api/projects/${encodeURIComponent(projectId)}/nodes`, {
          name: n.name,
          type: n.type,
          lat: n.lat,
          lon: n.lon,
          elevation_m: n.elevationM,
          mast_height_m: n.mastHeightM,
          params: n.params,
        }),
      ),
    ),
};

export interface SearchResult {
  id: string;
  name: string;
  type: string;
  lon: number;
  lat: number;
}

export interface MeshProject {
  id: string;
  name: string;
  description?: string;
}

// ---------------------------------------------------------------------------
// Coverage cache (per node id + params snapshot)
// ---------------------------------------------------------------------------

const coverageCache = new Map<string, CoverageResult>();

export function coverageCacheKey(node: MeshNode): string {
  const p = node.params;
  return [
    node.id,
    node.lat.toFixed(6),
    node.lon.toFixed(6),
    node.mastHeightM,
    p.frequencyMHz,
    p.txPowerDbm,
    p.antennaGainDbi,
    p.rxSensitivityDbm,
    p.azimuthDeg,
    p.beamwidthDeg,
  ].join('|');
}

export async function fetchCoverageCached(node: MeshNode): Promise<CoverageResult | null> {
  const key = coverageCacheKey(node);
  const hit = coverageCache.get(key);
  if (hit) return hit;
  const res = await api.coverage(node);
  if (res) coverageCache.set(key, res);
  return res;
}

export function downloadText(filename: string, text: string, mime = 'text/plain'): void {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
