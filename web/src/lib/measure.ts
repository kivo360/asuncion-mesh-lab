export type MeasureMode = 'distance' | 'area' | null;

/**
 * Spherical polygon area via the spherical-excess approximation on
 * lat/lon (small polygons on a sphere). Returns absolute m².
 * Ring is [lon,lat] vertices, open (no repeated closing vertex needed).
 */
export function sphericalAreaM2(ring: [number, number][]): number {
  if (ring.length < 3) return 0;
  const R = 6371008.8;
  const toRad = Math.PI / 180;
  let total = 0;
  for (let i = 0; i < ring.length; i++) {
    const p1 = ring[i];
    const p2 = ring[(i + 1) % ring.length];
    total += (p2[0] - p1[0]) * toRad * (2 + Math.sin(p1[1] * toRad) + Math.sin(p2[1] * toRad));
  }
  return Math.abs((total * R * R) / 2);
}

export { haversineDistanceM, pathDistanceM, formatDistance, formatArea } from './types';
