import { ScatterplotLayer, PathLayer, TextLayer, PolygonLayer } from '@deck.gl/layers';
import type { Layer } from '@deck.gl/core';
import type { MeshNode } from './types';
import type {
  AnchorInfo,
  BlackoutResponse,
  CandidateGraph,
  ClusterInfo,
  CoverageResult,
  EcoPoi,
  OptimizeResponse,
  PriorityZone,
  TrafficResponse,
} from './api';

type RGBA = [number, number, number, number];

const EMERALD: RGBA = [16, 185, 129, 255];
const CYAN: RGBA = [34, 211, 238, 255];
const AMBER: RGBA = [245, 158, 11, 255];
const RED: RGBA = [239, 68, 68, 255];
const GRAY: RGBA = [139, 152, 165, 200];
const LINK_IDLE: RGBA = [34, 48, 64, 160];

const M_PER_DEG_LAT = 111320;

function degPerLonM(lat: number): number {
  return M_PER_DEG_LAT / Math.max(0.2, Math.cos((lat * Math.PI) / 180));
}

/** Grid point position from coverage origin + res_m, row-major index. */
function coveragePosition(
  cov: CoverageResult,
  idx: number,
): [number, number] {
  const row = Math.floor(idx / cov.n);
  const col = idx % cov.n;
  const lat = cov.origin.lat + ((row - (cov.n - 1) / 2) * cov.res_m) / M_PER_DEG_LAT;
  const lon = cov.origin.lon + ((col - (cov.n - 1) / 2) * cov.res_m) / degPerLonM(lat);
  return [lon, lat];
}

/** dBm → display color per coverage legend. -999 → transparent. */
export function coverageColor(dbm: number): RGBA | null {
  if (dbm <= -999) return null;
  if (dbm >= -67) return [...EMERALD.slice(0, 3), 235] as RGBA;
  if (dbm >= -75) return [...CYAN.slice(0, 3), 225] as RGBA;
  if (dbm >= -82) return [...AMBER.slice(0, 3), 215] as RGBA;
  if (dbm >= -94) return [...AMBER.slice(0, 3), 120] as RGBA;
  return [...RED.slice(0, 3), 90] as RGBA;
}

function coverageLayer(cov: CoverageResult): Layer {
  const points = cov.values
    .map((dbm, i) => ({ dbm, pos: coveragePosition(cov, i) }))
    .filter((p) => p.dbm > -998);
  return new ScatterplotLayer({
    id: 'coverage-grid',
    data: points,
    getPosition: (d) => d.pos,
    getRadius: Math.max(2, cov.res_m * 0.7),
    radiusUnits: 'meters',
    radiusMinPixels: 2,
    stroked: false,
    getFillColor: (d) => coverageColor(d.dbm) ?? [0, 0, 0, 0],
    opacity: 0.55,
    pickable: false,
    updateTriggers: { getRadius: [cov.res_m] },
  });
}

function coordIndex(nodes: MeshNode[], graph: CandidateGraph | null): Map<string, [number, number]> {
  const m = new Map<string, [number, number]>();
  for (const n of nodes) m.set(n.id, [n.lon, n.lat]);
  if (graph) for (const c of graph.candidates) m.set(c.id, [c.lon, c.lat]);
  return m;
}

function candidateLayers(nodes: MeshNode[], graph: CandidateGraph): Layer[] {
  const layers: Layer[] = [];
  if (graph.edges.length > 0) {
    const coords = coordIndex(nodes, graph);
    layers.push(
      new PathLayer({
        id: 'candidate-edges',
        data: graph.edges.filter((e) => e.passes && e.fresnel_ok),
        getPath: (e) => {
          const a = coords.get(e.a);
          const b = coords.get(e.b);
          return a && b ? [a, b] : [];
        },
        getColor: EMERALD,
        getWidth: 1,
        widthUnits: 'pixels',
        opacity: 0.35,
        pickable: false,
      }),
    );
  }
  layers.push(
    new ScatterplotLayer({
      id: 'candidate-nodes',
      data: graph.candidates,
      getPosition: (c) => [c.lon, c.lat],
      getRadius: 40,
      radiusUnits: 'pixels',
      stroked: true,
      filled: false,
      getLineColor: (c) => (c.score > 0.7 ? EMERALD : AMBER),
      lineWidthUnits: 'pixels',
      getLineWidth: 1.5,
      pickable: false,
    }),
  );
  return layers;
}

function optimizeLayers(
  nodes: MeshNode[],
  graph: CandidateGraph | null,
  result: OptimizeResponse,
): Layer[] {
  const coords = coordIndex(nodes, graph);
  const layers: Layer[] = [];

  const edgePath = (a: string, b: string) => {
    const pa = coords.get(a);
    const pb = coords.get(b);
    return pa && pb ? [pa, pb] : null;
  };

  const capById = new Map<string, number>();
  if (graph) {
    for (const e of graph.edges) {
      capById.set(`${e.a}|${e.b}`, e.capacity_mbps);
      capById.set(`${e.b}|${e.a}`, e.capacity_mbps);
    }
  }

  // NOTE: baseline_comparison carries no edge geometry — only the chosen
  // solution's edges are drawn. No fabricated baseline overlay.
  layers.push(
    new PathLayer({
      id: 'optimize-selected-edges',
      data: result.result.selected_edges,
      getPath: (e) => edgePath(e.a, e.b) ?? [],
      getColor: EMERALD,
      getWidth: 2.5,
      widthUnits: 'pixels',
      opacity: 0.85,
      pickable: false,
    }),
  );

  const labels = result.result.selected_edges
    .map((e) => {
      const pa = coords.get(e.a);
      const pb = coords.get(e.b);
      if (!pa || !pb) return null;
      const cap = capById.get(`${e.a}|${e.b}`);
      const mid: [number, number] = [(pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2];
      return { pos: mid, text: cap != null ? `${Math.round(cap)} Mb/s` : '' };
    })
    .filter((l): l is { pos: [number, number]; text: string } => l !== null && l.text !== '');

  if (labels.length > 0) {
    layers.push(
      new TextLayer({
        id: 'optimize-capacity-labels',
        data: labels,
        getPosition: (d) => d.pos,
        getText: (d) => d.text,
        getSize: 10,
        getColor: [34, 211, 238, 230],
        getPixelOffset: [0, -10],
        fontFamily: 'JetBrains Mono, monospace',
        fontWeight: 500,
        pickable: false,
        background: true,
        backgroundColor: [10, 20, 32, 190],
        backgroundPadding: [3, 2],
      }),
    );
  }
  return layers;
}

function trafficLayers(
  nodes: MeshNode[],
  graph: CandidateGraph | null,
  sim: TrafficResponse,
  sliceIdx: number,
): Layer[] {
  const slice = sim.time_series[Math.min(sliceIdx, sim.time_series.length - 1)];
  if (!slice) return [];
  const coords = coordIndex(nodes, graph);

  const failedNodes = new Set<string>();
  // events may be per-slice deltas — accumulate everything up to the current
  // slice so a node failed earlier stays failed
  for (let i = 0; i <= sliceIdx && i < sim.time_series.length; i++) {
    for (const ev of sim.time_series[i].events) {
      const m = /\[([^\]]+)\]/.exec(ev);
      if (m) failedNodes.add(m[1]);
    }
  }
  const isolated = new Set<string>();
  for (const part of sim.partitions) {
    if (!part.has_gateway) for (const id of part.nodes) isolated.add(id);
  }

  const layers: Layer[] = [];

  const links = Object.entries(slice.utilization)
    .map(([key, util]) => {
      const [a, b] = key.split('|');
      const pa = coords.get(a);
      const pb = coords.get(b);
      if (!pa || !pb) return null;
      return { path: [pa, pb] as [number, number][], util };
    })
    .filter((l): l is { path: [number, number][]; util: number } => l !== null);

  if (links.length > 0) {
    layers.push(
      new PathLayer({
        id: 'traffic-links',
        data: links,
        getPath: (d) => d.path,
        getColor: (d) =>
          d.util <= 0.01
            ? LINK_IDLE
            : [Math.round(34 + (239 - 34) * Math.min(1, d.util * 1.4)), 211, 238, 220] as RGBA,
        getWidth: (d) => 1 + 3 * Math.min(1, d.util),
        widthUnits: 'pixels',
        pickable: false,
        updateTriggers: { getColor: [sliceIdx], getWidth: [sliceIdx] },
      }),
    );
  }

  // partition rings (red for gateway-less partitions)
  const ringNodes = [...isolated].map((id) => ({ id, pos: coords.get(id) }))
    .filter((d): d is { id: string; pos: [number, number] } => d.pos != null);
  if (ringNodes.length > 0) {
    layers.push(
      new ScatterplotLayer({
        id: 'traffic-partition-rings',
        data: ringNodes,
        getPosition: (d) => d.pos,
        getRadius: 14,
        radiusUnits: 'pixels',
        stroked: true,
        filled: false,
        getLineColor: RED,
        lineWidthUnits: 'pixels',
        getLineWidth: 1.5,
        opacity: 0.7,
        pickable: false,
      }),
    );
  }

  layers.push(
    new ScatterplotLayer({
      id: 'traffic-nodes',
      data: nodes,
      getPosition: (d) => [d.lon, d.lat],
      getRadius: 8,
      radiusUnits: 'pixels',
      stroked: true,
      getLineColor: (d) => (failedNodes.has(d.id) ? RED : isolated.has(d.id) ? GRAY : [0, 0, 0, 180]),
      lineWidthUnits: 'pixels',
      getLineWidth: 2,
      getFillColor: (d) => {
        if (failedNodes.has(d.id)) return [...RED.slice(0, 3), 200] as RGBA;
        if (isolated.has(d.id)) return [60, 72, 86, 180] as RGBA;
        return [...EMERALD.slice(0, 3), 235] as RGBA;
      },
      pickable: false,
      updateTriggers: {
        getFillColor: [sliceIdx],
        getLineColor: [sliceIdx],
      },
    }),
  );
  return layers;
}

function blackoutLayers(
  nodes: MeshNode[],
  blackout: BlackoutResponse,
  idx: number,
): Layer[] {
  const layers: Layer[] = [];

  const socById = new Map<string, { soc: number; grid: boolean; dead: boolean }>();
  for (const [id, timeline] of Object.entries(blackout.node_timelines)) {
    const h = timeline[Math.min(idx, timeline.length - 1)];
    if (!h) continue;
    socById.set(id, { soc: h.soc_fraction, grid: h.grid_powered, dead: h.soc_fraction <= 0.001 });
  }

  const simNodes = nodes
    .filter((n) => socById.has(n.id))
    .map((n) => ({ node: n, st: socById.get(n.id)! }));

  const socColor = (soc: number): RGBA => {
    if (soc <= 0.001) return [90, 100, 112, 190];
    if (soc < 0.15) return [...RED.slice(0, 3), 220] as RGBA;
    if (soc < 0.5) return [...AMBER.slice(0, 3), 235] as RGBA;
    return [...EMERALD.slice(0, 3), 240] as RGBA;
  };

  layers.push(
    new ScatterplotLayer({
      id: 'blackout-nodes',
      data: simNodes,
      getPosition: (d) => [d.node.lon, d.node.lat],
      getRadius: (d) => (d.st.dead ? 6 : 8),
      radiusUnits: 'pixels',
      stroked: true,
      getLineColor: (d) =>
        d.st.dead ? [139, 152, 165, 255] : d.st.grid ? [...CYAN.slice(0, 3), 255] as RGBA : [0, 0, 0, 180],
      lineWidthUnits: 'pixels',
      getLineWidth: (d) => (d.st.grid || d.st.dead ? 2 : 1.5),
      getFillColor: (d) => socColor(d.st.soc),
      pickable: false,
      updateTriggers: { getFillColor: [idx], getLineColor: [idx], getRadius: [idx] },
    }),
  );

  // grid-powered marker: small cyan inner dot (bolt stand-in glyph)
  const gridNodes = simNodes.filter((d) => d.st.grid && !d.st.dead);
  if (gridNodes.length > 0) {
    layers.push(
      new ScatterplotLayer({
        id: 'blackout-grid-dot',
        data: gridNodes,
        getPosition: (d) => [d.node.lon, d.node.lat],
        getRadius: 2.5,
        radiusUnits: 'pixels',
        stroked: false,
        getFillColor: CYAN,
        pickable: false,
        updateTriggers: { data: [idx] },
      }),
    );
  }
  return layers;
}

// ---------------------------------------------------------------------------
// Economy & hardware overlays (econ mode) — demand locations vs install sites
// ---------------------------------------------------------------------------

const VIOLET: RGBA = [139, 92, 246, 255];
const DEMAND_CYAN: RGBA = [34, 211, 238, 90];

const ECO_CLASS_COLORS: Record<string, RGBA> = {
  software: CYAN,
  coworking: [139, 92, 246, 255],
  university: AMBER,
  mall: [236, 72, 153, 255],
  office: [100, 116, 139, 255],
  other: [100, 116, 139, 90],
};

export interface EconLayerInput {
  ecoPois: EcoPoi[];
  ecoOn: boolean;
  clusters: ClusterInfo[];
  clustersOn: boolean;
  anchors: AnchorInfo[];
  anchorsOn: boolean;
  /** current map zoom; anchor name labels render above this */
  zoom: number;
  priorityZones: PriorityZone[];
  priorityZonesOn: boolean;
}

// deck.gl typings type getLineDashArray as a scalar accessor but the runtime
// forwards it to the internal stroke PathLayer's getDashArray (number[]).
const ZONE_DASH = [5, 4] as unknown as number;

function centroid(c: ClusterInfo): [number, number] {
  if (c.centroid) return [c.centroid.lon, c.centroid.lat];
  let sx = 0;
  let sy = 0;
  for (const [lon, lat] of c.polygon) {
    sx += lon;
    sy += lat;
  }
  const n = Math.max(1, c.polygon.length);
  return [sx / n, sy / n];
}

export function buildEconLayers(input: EconLayerInput): Layer[] {
  const layers: Layer[] = [];

  if (input.priorityZonesOn && input.priorityZones.length > 0) {
    const shown = input.priorityZones.slice(0, 5000);
    layers.push(
      new PolygonLayer<PriorityZone>({
        id: 'econ-priority-zones',
        data: shown,
        getPolygon: (d) => d.polygon,
        getLineColor: AMBER,
        getFillColor: [245, 158, 11, 13],
        stroked: true,
        filled: true,
        lineWidthUnits: 'pixels',
        getLineWidth: 1.5,
        getLineDashArray: ZONE_DASH,
        pickable: false,
      }),
    );
  }

  if (input.clustersOn && input.clusters.length > 0) {
    const shown = input.clusters.slice(0, 5000);
    layers.push(
      new PolygonLayer<ClusterInfo>({
        id: 'econ-clusters',
        data: shown,
        getPolygon: (d) => d.polygon,
        getLineColor: VIOLET,
        getFillColor: [139, 92, 246, 20],
        stroked: true,
        filled: true,
        extruded: false,
        lineWidthUnits: 'pixels',
        getLineWidth: 1.5,
        pickable: false,
      }),
      new TextLayer<ClusterInfo>({
        id: 'econ-cluster-labels',
        data: shown,
        getPosition: (d) => centroid(d),
        getText: (d) => d.name ?? d.id,
        getSize: 11,
        getColor: [196, 181, 253, 255],
        fontWeight: 500,
        pickable: false,
      }),
    );
  }

  if (input.anchorsOn && input.anchors.length > 0) {
    const shown = input.anchors.slice(0, 5000);
    layers.push(
      new ScatterplotLayer<AnchorInfo>({
        id: 'econ-anchors',
        data: shown,
        getPosition: (d) => [d.lon, d.lat],
        getRadius: 7,
        radiusUnits: 'pixels',
        stroked: true,
        filled: false,
        getLineColor: EMERALD,
        lineWidthUnits: 'pixels',
        getLineWidth: 2,
        pickable: false,
      }),
    );
    if (input.zoom > 13) {
      layers.push(
        new TextLayer<AnchorInfo>({
          id: 'econ-anchor-labels',
          data: shown,
          getPosition: (d) => [d.lon, d.lat],
          getText: (d) => d.name ?? d.id,
          getSize: 11,
          getColor: [167, 243, 208, 255],
          getPixelOffset: [0, -14],
          fontWeight: 500,
          pickable: false,
        }),
      );
    }
  }

  if (input.ecoOn && input.ecoPois.length > 0) {
    const shown = input.ecoPois.slice(0, 5000);
    layers.push(
      new ScatterplotLayer<EcoPoi>({
        id: 'econ-eco-pois',
        data: shown,
        getPosition: (d) => [d.lon, d.lat],
        getRadius: 4,
        radiusUnits: 'pixels',
        stroked: false,
        getFillColor: (d) => ECO_CLASS_COLORS[d.class] ?? ECO_CLASS_COLORS.other,
        pickable: false,
      }),
    );
  }

  return layers;
}

/**
 * Demand-site dots: soft cyan dots for demand locations (cluster centroids /
 * eco POIs), visually distinct from install candidate rings. Caller decides
 * what counts as demand; positions are lon/lat pairs.
 */
export function demandSitesLayer(sites: [number, number][], key: string): Layer[] {
  if (sites.length === 0) return [];
  return [
    new ScatterplotLayer<[number, number]>({
      id: `econ-demand-sites-${key}`,
      data: sites.slice(0, 5000),
      getPosition: (d) => d,
      getRadius: 3,
      radiusUnits: 'pixels',
      stroked: false,
      getFillColor: DEMAND_CYAN,
      opacity: 0.55,
      pickable: false,
    }),
  ];
}

export interface AnalysisLayerInput {
  coverage: CoverageResult | null;
  showCoverage: boolean;
  candidateGraph: CandidateGraph | null;
  candidatesVisible: boolean;
  optimizeResult: OptimizeResponse | null;
  simResult: TrafficResponse | null;
  simTimeIndex: number;
  blackoutResult: BlackoutResponse | null;
  blackIndex: number;
  nodes: MeshNode[];
}

/** All analysis deck layers, ordered under the node marker layer. */
export function buildAnalysisLayers(input: AnalysisLayerInput): {
  layers: Layer[];
  /** true when a sim layer replaces the default node markers */
  overrideNodeMarkers: boolean;
} {
  const layers: Layer[] = [];
  let overrideNodeMarkers = false;

  if (input.showCoverage && input.coverage) layers.push(coverageLayer(input.coverage));
  if (input.candidatesVisible && input.candidateGraph) {
    layers.push(...candidateLayers(input.nodes, input.candidateGraph));
  }
  if (input.optimizeResult) {
    layers.push(...optimizeLayers(input.nodes, input.candidateGraph, input.optimizeResult));
  }
  if (input.simResult && input.simResult.time_series.length > 0) {
    layers.push(...trafficLayers(input.nodes, input.candidateGraph, input.simResult, input.simTimeIndex));
    overrideNodeMarkers = true;
  }
  if (input.blackoutResult && Object.keys(input.blackoutResult.node_timelines).length > 0) {
    layers.push(...blackoutLayers(input.nodes, input.blackoutResult, input.blackIndex));
    overrideNodeMarkers = true;
  }
  return { layers, overrideNodeMarkers };
}
