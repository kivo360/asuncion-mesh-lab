export type MeshNodeType =
  | 'rooftop-relay'
  | 'tower'
  | 'directional'
  | 'omni'
  | 'sector'
  | 'wifi-ap'
  | 'lora-gateway'
  | 'internet-gateway'
  | 'solar-repeater'
  | 'battery-router';

export interface MeshParams {
  frequencyMHz: number;
  txPowerDbm: number;
  antennaGainDbi: number;
  azimuthDeg: number;
  beamwidthDeg: number;
  rxSensitivityDbm: number;
  channelBandwidthMHz: number;
  powerWatts: number;
  batteryWh: number;
  solarWatts: number;
  hardwareFailureProb: number;
  costUsd: number;
}

export interface MeshNode {
  id: string;
  name: string;
  type: MeshNodeType;
  lat: number;
  lon: number;
  elevationM: number;
  mastHeightM: number;
  params: MeshParams;
  hypothetical: true;
}

export interface RelaySuitability {
  score: number;
  reasons: string[];
}

export interface BuildingInfo {
  id: string;
  height?: number;
  heightMethod?: 'measured' | 'floors' | 'default';
  heightConfidence?: number;
  numFloors?: number;
  class?: string;
  subtype?: string;
  source?: string;
  sourceDate?: string;
  name?: string;
  areaM2?: number;
  groundElevM?: number;
  relaySuitability?: RelaySuitability;
  /** lngLat of the click that selected this building, for relay placement */
  centroid?: [number, number];
}

export interface CameraPreset {
  name: string;
  lon: number;
  lat: number;
  zoom: number;
  pitch: number;
  bearing: number;
}

/** Great-circle distance between two lng/lat points, meters. */
export function haversineDistanceM(
  a: [number, number],
  b: [number, number],
): number {
  const R = 6371008.8;
  const toRad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * toRad;
  const dLon = (b[0] - a[0]) * toRad;
  const lat1 = a[1] * toRad;
  const lat2 = b[1] * toRad;
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** Total length of a polyline given as [lon,lat] vertices, meters. */
export function pathDistanceM(points: [number, number][]): number {
  let total = 0;
  for (let i = 1; i < points.length; i++) {
    total += haversineDistanceM(points[i - 1], points[i]);
  }
  return total;
}

export function formatDistance(m: number): string {
  if (m < 1000) return `${m.toFixed(0)} m`;
  return `${(m / 1000).toFixed(2)} km`;
}

export function formatArea(m2: number): string {
  if (m2 < 10000) return `${m2.toFixed(0)} m²`;
  return `${(m2 / 10000).toFixed(2)} ha`;
}

export function formatUsd(v: number): string {
  if (v >= 1_000_000) return `$${(v / 1_000_000).toFixed(2)}M`;
  if (v >= 1000) return `$${(v / 1000).toFixed(1)}k`;
  return `$${v.toFixed(0)}`;
}
