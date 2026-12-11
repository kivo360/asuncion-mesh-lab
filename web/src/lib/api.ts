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

  // --- Economy: presets, demand, comparison, budget sweep ------------------
  presets: () => safeJson<PresetInfo[]>('/api/presets'),
  presetDemand: (presetId: string, curve: DemandCurveKind) => {
    // UI curve ids → backend TimeProfile keys (business→business_hours, tourism→tourism_season)
    const backendCurve = curve === 'business' ? 'business_hours' : curve === 'tourism' ? 'tourism_season' : curve;
    return safeJson<DemandResponse>(
      `/api/presets/${encodeURIComponent(presetId)}/demand?curve=${encodeURIComponent(backendCurve)}`,
    );
  },
  optimizeCompare: (budgetUsd: number) =>
    postJson<CompareResponse>('/api/optimize/compare', { budget_usd: budgetUsd }),
  optimizeSweep: (budgets: number[]) =>
    postJson<SweepResponse>('/api/optimize/sweep', { budgets }),

  // --- Geo expansion (fail-soft; lazy tiers may return empty arrays) -------
  geoNeighborhoods: () =>
    safeJson<Array<NeighborhoodInfo | Record<string, unknown>>>('/api/geo/neighborhoods'),
  geoTiers: () => safeJson<unknown>('/api/geo/tiers'),
  geoEco: (ecoClass?: string) =>
    safeJson<unknown>(`/api/geo/eco${ecoClass ? `?class=${encodeURIComponent(ecoClass)}` : ''}`),
  geoClusters: () => safeJson<unknown>('/api/geo/clusters'),
  geoAnchors: () => safeJson<unknown>('/api/geo/anchors'),
  geoPriorityZones: () => safeJson<unknown>('/api/geo/priority-zones'),
  geoCompleteness: () => safeJson<unknown>('/api/geo/completeness'),

  // --- Hardware -------------------------------------------------------------
  listHardware: () => safeJson<HardwareProfile[]>('/api/hardware'),
  hardwareImport: (rows: HardwareImportRow[]) =>
    postJson<HardwareImportResponse>('/api/hardware/import', { rows }),

  // --- Area-scoped planning -------------------------------------------------
  optimizeArea: (req: OptimizeRequest & { bbox: [number, number, number, number] }) =>
    postJson<AreaPlanResponse>('/api/optimize', req),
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

export interface HardwareProfile {
  id: string;
  name: string;
  category: string;
  vendor?: string;
  source_url?: string;
  verified: boolean;
  specs: Record<string, unknown>;
  cost_usd: number | null;
  created_at?: string;
}

export interface SearchResult {
  id: string;
  name: string;
  type: string;
  lon: number;
  lat: number;
}

// ---------------------------------------------------------------------------
// Economy / hardware / geo expansion contract types
// ---------------------------------------------------------------------------

export type DemandCurveKind = 'business' | 'evening' | 'weekend' | 'tourism';

export interface PresetInfo {
  id: string;
  name: string;
  description?: string;
}

export interface DemandClusterSeries {
  id: string;
  name?: string;
  peak_mbps?: number;
  values: number[];
}

export interface DemandResponse {
  preset_id?: string;
  curve: DemandCurveKind | string;
  /** honest demand basis label: tech_ecosystem | population | uniform */
  basis?: string;
  hours: number[];
  total_mbps: number[];
  clusters?: DemandClusterSeries[];
}

export interface CompareRow {
  preset_id: string;
  name: string;
  coverage_pct: number;
  throughput_mbps: number;
  resilience_pct: number;
  fairness: number;
  cost_usd: number;
}

export interface CompareResponse {
  rows: CompareRow[];
  assumptions?: string[];
}

export interface SweepPoint {
  budget_usd: number;
  coverage_pct: number;
}

export interface SweepResponse {
  points: SweepPoint[];
  knee_budget_usd?: number | null;
  /** true when derived client-side from per-budget POST /api/optimize runs */
  derived?: boolean;
}

export interface NeighborhoodInfo {
  id: string;
  name: string;
  bbox?: [number, number, number, number]; // [w, s, e, n]
}

export interface TierInfo {
  id: string;
  name: string;
  description?: string;
  bbox?: [number, number, number, number];
}

export interface EcoPoi {
  id: string;
  name?: string;
  class: string;
  lat: number;
  lon: number;
}

export interface ClusterInfo {
  id: string;
  name?: string;
  polygon: [number, number][];
  centroid?: { lat: number; lon: number };
}

export interface AnchorInfo {
  id: string;
  name?: string;
  lat: number;
  lon: number;
}

export interface PriorityZone {
  id: string;
  name?: string;
  polygon: [number, number][];
}

export interface CompletenessNeighborhood {
  name: string;
  buildings: number;
  measured_pct: number;
  places: number;
}

export interface CompletenessResponse {
  neighborhoods: CompletenessNeighborhood[];
  unresolved_barrios?: string[];
  unresolved_anchors?: string[];
}

export interface HardwareImportRow {
  name: string;
  category: string;
  cost_usd: number;
  power_watts?: number;
  antenna_gain_dbi?: number;
  beamwidth_deg?: number;
  source_url?: string;
  verified?: boolean;
}

export interface HardwareImportResponse {
  imported: number;
  rejected: { name?: string; reason: string }[];
}

export interface AreaPlanResponse {
  result: {
    coverage_pct?: number;
    cost_usd?: number;
    selected_nodes: string[];
    selected_edges: { a: string; b: string }[];
    bom_summary?: { item: string; qty: number; unit_usd: number; subtotal_usd: number; category?: string }[];
    bom_total_usd?: number;
    [k: string]: unknown;
  };
}

/** Extract a lon/lat ring from either a bare ring or GeoJSON Polygon coordinates. */
function ringFrom(raw: unknown): [number, number][] | null {
  if (!Array.isArray(raw)) return null;
  let ring = raw as unknown[];
  if (ring.length > 0 && Array.isArray(ring[0]) && Array.isArray((ring[0] as unknown[])[0])) {
    ring = ring[0] as unknown[]; // GeoJSON polygon
  }
  const out: [number, number][] = [];
  for (const pt of ring) {
    if (Array.isArray(pt) && typeof pt[0] === 'number' && typeof pt[1] === 'number') {
      out.push([pt[0], pt[1]]);
    }
  }
  return out.length >= 3 ? out : null;
}

/** Accept a JSON array of POIs or a GeoJSON FeatureCollection of points. */
export function poisFrom(raw: unknown, fallbackClass: string): EcoPoi[] {
  let arr: unknown[] = [];
  if (Array.isArray(raw)) {
    arr = raw;
  } else if (raw !== null && typeof raw === 'object' && 'features' in raw) {
    const features: unknown = (raw as Record<string, unknown>).features;
    if (Array.isArray(features)) arr = features;
  }
  const out: EcoPoi[] = [];
  for (const entry of arr.slice(0, 5000)) {
    if (entry === null || typeof entry !== 'object') continue;
    const f = entry as Record<string, unknown>;
    let lat: number | null = typeof f.lat === 'number' ? f.lat : null;
    let lon: number | null = typeof f.lon === 'number' ? f.lon : null;
    if (lat == null && f.geometry !== null && typeof f.geometry === 'object' && 'coordinates' in f.geometry) {
      const coords: unknown = (f.geometry as Record<string, unknown>).coordinates;
      if (Array.isArray(coords) && typeof coords[0] === 'number' && typeof coords[1] === 'number') {
        lon = coords[0];
        lat = coords[1];
      }
    }
    const propsSource: unknown = f.properties ?? f;
    const props: Record<string, unknown> =
      propsSource !== null && typeof propsSource === 'object' ? (propsSource as Record<string, unknown>) : {};
    if (lat == null || lon == null) continue;
    out.push({
      id: String(props.id ?? props.osm_id ?? `${lat},${lon}`),
      name: typeof props.name === 'string' ? props.name : undefined,
      class: String(props.class ?? props.category ?? fallbackClass),
      lat,
      lon,
    });
  }
  return out;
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
