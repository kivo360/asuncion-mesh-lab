'use client';

import { useEffect, useRef, useState } from 'react';
import maplibregl, { type Map as MLMap, type StyleSpecification } from 'maplibre-gl';
import { MapboxOverlay } from '@deck.gl/mapbox';
import { ScatterplotLayer, PathLayer } from '@deck.gl/layers';
import type { Layer } from '@deck.gl/core';
import { useMeshStore } from '../state/store';
import { DEFAULT_PARAMS, nextNodeId } from '../state/store';
import { buildAnalysisLayers } from '../lib/analysis-layers';
import type { BuildingInfo, MeshNode, MeshNodeType } from '../lib/types';
import { pathDistanceM, sphericalAreaM2, formatDistance, formatArea } from '../lib/measure';
import 'maplibre-gl/dist/maplibre-gl.css';

const BUILDINGS_FILL = 'buildings-extrusion';
const BUILDINGS_OUTLINE = 'buildings-fill';

function buildStyle(): StyleSpecification {
  return {
    version: 8,
    sky: {
      'sky-color': '#0a1420',
      'horizon-color': '#233547',
      'fog-color': '#0d141c',
      'fog-ground-blend': 0.55,
      'sky-horizon-blend': 0.6,
      'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 0, 10, 0.55, 12, 0.25],
    },
    sources: {
      terrain: {
        type: 'raster-dem',
        encoding: 'terrarium',
        tiles: [`${window.location.origin}/tiles/terrain/{z}/{x}/{y}.png`],
        maxzoom: 15,
        tileSize: 256,
      },
      buildings: {
        type: 'vector',
        tiles: [`${window.location.origin}/tiles/vector/buildings/{z}/{x}/{y}.pbf`],
        maxzoom: 15,
      },
      context: {
        type: 'vector',
        tiles: [`${window.location.origin}/tiles/vector/context/{z}/{x}/{y}.pbf`],
        maxzoom: 15,
      },
    },
    layers: [
      { id: 'bg', type: 'background', paint: { 'background-color': '#0d141c' } },
      {
        id: 'hillshade',
        type: 'hillshade',
        source: 'terrain',
        paint: {
          'hillshade-shadow-color': '#060f18',
          'hillshade-highlight-color': '#4a6b5c',
          'hillshade-accent-color': '#12d39c',
          'hillshade-exaggeration': 0.5,
        },
      },
      {
        id: 'water',
        type: 'fill',
        source: 'context',
        'source-layer': 'water',
        paint: { 'fill-color': '#14375c', 'fill-opacity': 1 },
      },
      {
        id: 'roads-casing',
        type: 'line',
        source: 'context',
        'source-layer': 'roads',
        paint: { 'line-color': '#0e161f', 'line-width': ['interpolate', ['linear'], ['zoom'], 12, 0.8, 16, 3.6] },
        layout: { 'line-cap': 'round' },
      },
      {
        id: 'roads-fill',
        type: 'line',
        source: 'context',
        'source-layer': 'roads',
        paint: {
          'line-color': '#516a85',
          'line-width': [
            'interpolate', ['linear'], ['zoom'],
            12, ['case', ['>=', ['coalesce', ['get', 'class'], 0], 2], 1.2, 0.5],
            16, ['case', ['>=', ['coalesce', ['get', 'class'], 0], 2], 3.5, 1.6],
          ],
        },
      },
      {
        id: 'boundaries',
        type: 'line',
        source: 'context',
        'source-layer': 'boundaries',
        paint: {
          'line-color': '#4a6382',
          'line-width': 1.2,
          'line-dasharray': [3, 2],
        },
      },
      {
        id: BUILDINGS_OUTLINE,
        type: 'fill',
        source: 'buildings',
        'source-layer': 'buildings',
        minzoom: 12,
        paint: { 'fill-color': '#1d2a3a', 'fill-opacity': ['interpolate', ['linear'], ['zoom'], 12, 0.5, 13.5, 0] },
      },
      {
        id: BUILDINGS_FILL,
        type: 'fill-extrusion',
        source: 'buildings',
        'source-layer': 'buildings',
        minzoom: 13.5,
        paint: {
          'fill-extrusion-height': ['coalesce', ['get', 'height'], 6],
          'fill-extrusion-base': 0,
          'fill-extrusion-color': [
            'case',
            ['==', ['get', 'height_method'], 'measured'], [
              'interpolate', ['linear'], ['coalesce', ['get', 'height'], 6],
              0, '#2f5a64',
              15, '#3b7482',
              40, '#4a919f',
              100, '#59aec0',
            ],
            ['==', ['get', 'height_method'], 'floors_estimate'], [
              'interpolate', ['linear'], ['coalesce', ['get', 'height'], 6],
              0, '#2a4438',
              15, '#365446',
              40, '#456a56',
              100, '#568269',
            ],
            [
              'interpolate', ['linear'], ['coalesce', ['get', 'height'], 6],
              0, '#222c38',
              15, '#2a3846',
              40, '#35465a',
              100, '#43566e',
            ],
          ],
          'fill-extrusion-opacity': 0.94,
        },
      },
    ],
  };
}

function typeColor(type: MeshNodeType): [number, number, number] {
  if (type === 'internet-gateway' || type === 'lora-gateway') return [34, 211, 238]; // cyan
  if (type === 'solar-repeater') return [245, 158, 11]; // amber
  if (type === 'wifi-ap') return [139, 92, 246]; // violet
  return [16, 185, 129]; // emerald relays
}

export default function MapView() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MLMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [dataReady, setDataReady] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);

  // init map once
  useEffect(() => {
    (window as unknown as { __probe?: string[] }).__probe = ['effect-start'];
    if (!containerRef.current) {
      (window as unknown as { __probe?: string[] }).__probe!.push('no-container');
      return;
    }
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: buildStyle(),
      center: [-57.635, -25.284],
      zoom: 13.2,
      pitch: 55,
      bearing: -15,
      attributionControl: false,
      maxPitch: 80,
      // headless screenshot capture (CDP) needs the draw buffer retained; the
      // option exists at runtime but maplibre's MapOptions typing omits it
      preserveDrawingBuffer: true,
    } as ConstructorParameters<typeof maplibregl.Map>[0]);
    mapRef.current = map;
    (window as unknown as { __meshMap?: unknown }).__meshMap = map;
    // surface tile/style errors to the console probe; UI must still render gracefully
    const errWindow = window as Window & { __mapErrs?: string[] };
    errWindow.__mapErrs = [];
    map.on('error', (e) => {
      const status = 'errorStatus' in e ? String((e as { errorStatus?: unknown }).errorStatus) : undefined;
      errWindow.__mapErrs!.push(String(e.error?.message ?? status ?? 'unknown'));
    });
    map.on('load', () => {
      const overlay = new MapboxOverlay({ interleaved: false, layers: [] });
      map.addControl(overlay);
      overlayRef.current = overlay;
      setMapReady(true);
      // first 'idle' fires once style + any available tiles settle; robust
      // whether tiles 404 (fires with 0 sources loaded) or exist
      map.once('idle', () => setDataReady(true));
    });

    const ro = new ResizeObserver(() => map.resize());
    ro.observe(containerRef.current);
    const onFs = () => setFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', onFs);
    return () => {
      ro.disconnect();
      document.removeEventListener('fullscreenchange', onFs);
      map.remove();
      mapRef.current = null;
      overlayRef.current = null;
    };
  }, []);

  // reactive layer visibility / terrain
  const layers = useMeshStore((s) => s.layers);
  const exaggeration = useMeshStore((s) => s.terrainExaggeration);
  const buildingOpacity = useMeshStore((s) => s.layerOpacity.buildings ?? 0.92);
  const roadsOpacity = useMeshStore((s) => s.layerOpacity.roads ?? 0.8);
  const waterOpacity = useMeshStore((s) => s.layerOpacity.water ?? 1);
  const boundariesOpacity = useMeshStore((s) => s.layerOpacity.boundaries ?? 0.7);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const setVis = (id: string, on: boolean) => {
      if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
    };
    setVis('hillshade', layers.hillshade);
    setVis('water', layers.water);
    setVis('roads-casing', layers.roads);
    setVis('roads-fill', layers.roads);
    setVis('boundaries', layers.boundaries);
    setVis(BUILDINGS_OUTLINE, layers.buildings);
    setVis(BUILDINGS_FILL, layers.buildings);
    map.setPaintProperty(BUILDINGS_FILL, 'fill-extrusion-opacity', buildingOpacity);
    if (map.getLayer('roads-fill')) map.setPaintProperty('roads-fill', 'line-opacity', roadsOpacity);
    if (map.getLayer('roads-casing')) map.setPaintProperty('roads-casing', 'line-opacity', roadsOpacity * 0.8);
    if (map.getLayer('water')) map.setPaintProperty('water', 'fill-opacity', waterOpacity);
    if (map.getLayer('boundaries')) map.setPaintProperty('boundaries', 'line-opacity', boundariesOpacity);
    if (layers.terrain3d) {
      const src = map.getSource('terrain');
      if (src) map.setTerrain({ source: 'terrain', exaggeration });
    } else {
      map.setTerrain(null);
    }
  }, [mapReady, layers, exaggeration, buildingOpacity, roadsOpacity, waterOpacity, boundariesOpacity]);

  // interaction handlers re-bound whenever relevant state changes
  const store = useMeshStore;
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const pickBuilding = (e: maplibregl.MapMouseEvent): BuildingInfo | null => {
      const feats = map.queryRenderedFeatures(e.point, { layers: [BUILDINGS_FILL, BUILDINGS_OUTLINE] });
      const f = feats[0];
      if (!f) return null;
      const elev = map.queryTerrainElevation(e.lngLat) ?? null;
      return {
        id: String(f.properties?.id ?? f.properties?._id ?? `b-${Math.round(e.lngLat.lng * 1e5)}-${Math.round(e.lngLat.lat * 1e5)}`),
        height: typeof f.properties?.height === 'number' ? f.properties.height : Number(f.properties?.height) || undefined,
        heightMethod: (f.properties?.height_method as BuildingInfo['heightMethod']) ?? 'default',
        numFloors: f.properties?.num_floors != null ? Number(f.properties.num_floors) : undefined,
        class: f.properties?.class != null ? String(f.properties.class) : undefined,
        name: f.properties?.name != null ? String(f.properties.name) : undefined,
        groundElevM: elev ?? undefined,
        centroid: [e.lngLat.lng, e.lngLat.lat],
      };
    };

    const onClick = (e: maplibregl.MapMouseEvent) => {
      const s = store.getState();
      if (s.measureMode) {
        s.addMeasurePoint([e.lngLat.lng, e.lngLat.lat]);
        return;
      }
      if (s.mode === 'build') {
        const elev = map.queryTerrainElevation(e.lngLat);
        const node: MeshNode = {
          id: nextNodeId(s.buildType),
          name: `${s.buildType.replace(/-/g, ' ')} ${s.nodes.length + 1}`,
          type: s.buildType,
          lat: e.lngLat.lat,
          lon: e.lngLat.lng,
          elevationM: elev ?? 40,
          mastHeightM: 6,
          params: { ...DEFAULT_PARAMS[s.buildType] },
          hypothetical: true,
        };
        s.addNode(node);
        s.selectNode(node.id);
      } else if (s.mode === 'link') {
        const feats = map.queryRenderedFeatures(e.point);
        void feats; // node picking is via deck layer clicks
      } else if (s.mode === 'traffic' && s.geoPickMode) {
        s.setSimEpicenter({ lat: e.lngLat.lat, lon: e.lngLat.lng });
        s.setGeoPickMode(false);
      } else {
        s.setBuilding(pickBuilding(e));
      }
    };

    const onMove = (e: maplibregl.MapMouseEvent) => {
      const s = store.getState();
      if (s.mode === 'explore') {
        const feats = map.queryRenderedFeatures(e.point, { layers: [BUILDINGS_FILL, BUILDINGS_OUTLINE] });
        map.getCanvas().style.cursor = feats.length > 0 ? 'pointer' : '';
        if (feats.length > 0 && feats[0].properties) {
          s.setBuildingUnderCursor({
            id: String(feats[0].properties.id ?? 'b'),
            name: feats[0].properties.name != null ? String(feats[0].properties.name) : undefined,
            height: feats[0].properties.height != null ? Number(feats[0].properties.height) : undefined,
          });
        } else if (s.buildingUnderCursor) {
          s.setBuildingUnderCursor(null);
        }
      } else {
        map.getCanvas().style.cursor = '';
      }
    };

    map.on('click', onClick);
    map.on('mousemove', onMove);
    return () => {
      map.off('click', onClick);
      map.off('mousemove', onMove);
    };
  }, [mapReady, store]);

  // deck layers follow store state
  const nodes = useMeshStore((s) => s.nodes);
  const showNodes = useMeshStore((s) => s.layers.nodes);
  const selectedNodeId = useMeshStore((s) => s.selectedNodeId);
  const linkPair = useMeshStore((s) => s.linkPair);
  const measureMode = useMeshStore((s) => s.measureMode);
  const measurePoints = useMeshStore((s) => s.measurePoints);
  const coverageResult = useMeshStore((s) => s.coverageResult);
  const candidateGraph = useMeshStore((s) => s.candidateGraph);
  const candidatesVisible = useMeshStore((s) => s.candidatesVisible);
  const optimizeResult = useMeshStore((s) => s.optimizeResult);
  const simResult = useMeshStore((s) => s.simResult);
  const simTimeIndex = useMeshStore((s) => s.simTimeIndex);
  const blackoutResult = useMeshStore((s) => s.blackoutResult);
  const blackIndex = useMeshStore((s) => s.blackIndex);
  const onNodeClick = useMeshStore((s) => s.selectNode);
  const onLinkSlot = useMeshStore((s) => s.setLinkSlot);

  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay || !mapReady) return;
    const analysis = buildAnalysisLayers({
      coverage: coverageResult?.data ?? null,
      showCoverage: layers.coverage,
      candidateGraph,
      candidatesVisible,
      optimizeResult,
      simResult,
      simTimeIndex,
      blackoutResult,
      blackIndex,
      nodes,
    });
    const nodeLayers: ScatterplotLayer<MeshNode>[] = [];
    if (showNodes && !analysis.overrideNodeMarkers) {
      nodeLayers.push(
        new ScatterplotLayer<MeshNode>({
          id: 'nodes',
          data: nodes,
          getPosition: (d) => [d.lon, d.lat],
          getRadius: (d) => (d.id === selectedNodeId ? 10 : 7),
          radiusUnits: 'pixels',
          stroked: true,
          getLineColor: (d) =>
            d.id === selectedNodeId ? [230, 237, 243, 255] : [0, 0, 0, 180],
          lineWidthUnits: 'pixels',
          getLineWidth: (d) => (d.id === selectedNodeId ? 2 : 1.5),
          getFillColor: (d) => [...typeColor(d.type), 235] as [number, number, number, number],
          pickable: true,
          onClick: (_info, ev) => {
            const src = ev?.srcEvent as Event | undefined;
            src?.stopPropagation?.();
            const s = store.getState();
            if (s.mode === 'link') onLinkSlot(_info.object.id);
            else onNodeClick(_info.object.id);
            return true;
          },
          transitions: { getRadius: 150 },
        }),
      );
    }
    const linkNodes = linkPair
      .map((id) => nodes.find((n) => n.id === id))
      .filter((n): n is MeshNode => n != null);
    const extra: Layer[] = [];
    if (linkNodes.length === 2) {
      extra.push(
        new PathLayer({
          id: 'link-line',
          data: [{ path: linkNodes.map((n) => [n.lon, n.lat]) as [number, number][] }],
          getPath: (d) => d.path,
          getColor: [34, 211, 238, 220],
          getWidth: 2,
          widthUnits: 'pixels',
        }),
      );
    }
    if (measureMode && measurePoints.length > 0) {
      extra.push(
        new PathLayer({
          id: 'measure-line',
          data: [
            {
              path:
                measureMode === 'area' && measurePoints.length >= 3
                  ? ([...measurePoints, measurePoints[0]] as [number, number][])
                  : measurePoints,
            },
          ],
          getPath: (d) => d.path,
          getColor: measureMode === 'area' ? [245, 158, 11, 220] : [16, 185, 129, 230],
          getWidth: 2,
          widthUnits: 'pixels',
        }),
      );
      extra.push(
        new ScatterplotLayer<[number, number]>({
          id: 'measure-points',
          data: measurePoints,
          getPosition: (d) => d,
          getRadius: 4,
          radiusUnits: 'pixels',
          getFillColor: measureMode === 'area' ? [245, 158, 11] : [16, 185, 129],
          stroked: false,
        }),
      );
    }
    overlay.setProps({ layers: [...analysis.layers, ...nodeLayers, ...extra] });
  }, [mapReady, nodes, showNodes, selectedNodeId, linkPair, measureMode, measurePoints, onNodeClick, onLinkSlot, store, layers.coverage, coverageResult, candidateGraph, candidatesVisible, optimizeResult, simResult, simTimeIndex, blackoutResult, blackIndex]);

  // camera preset flights
  const flyToPreset = useMeshStore((s) => s.flyToPreset);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !flyToPreset) return;
    map.flyTo({
      center: [flyToPreset.lon, flyToPreset.lat],
      zoom: flyToPreset.zoom,
      pitch: flyToPreset.pitch,
      bearing: flyToPreset.bearing,
      duration: 1800,
      essential: true,
    });
  }, [mapReady, flyToPreset]);

  const toggleFullscreen = () => {
    const el = containerRef.current;
    if (!el) return;
    if (document.fullscreenElement) void document.exitFullscreen();
    else void el.requestFullscreen();
  };

  return (
    <div ref={containerRef} className="maplibregl-map h-full w-full overflow-hidden">
      {!dataReady && (
        <div
          className="pointer-events-none absolute inset-0 z-10"
          style={{
            backgroundImage:
              'linear-gradient(to right, rgba(34,48,64,0.35) 1px, transparent 1px), linear-gradient(to bottom, rgba(34,48,64,0.35) 1px, transparent 1px)',
            backgroundSize: '40px 40px',
          }}
        >
          <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2">
            <div className="num rounded-[8px] border border-line bg-panel/85 px-3 py-1.5 text-[11px] tracking-[0.1em] text-muted backdrop-blur-sm">
              AWAITING CITY DATA — TILES PENDING INGEST
            </div>
          </div>
        </div>
      )}
      <button
        onClick={toggleFullscreen}
        className="panel absolute right-3 bottom-3 z-20 flex h-8 w-8 items-center justify-center text-muted transition-colors duration-150 hover:text-ink hover:border-linebright"
        title={fullscreen ? 'Exit fullscreen' : 'Fullscreen'}
      >
        <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
          <path d="M3 8V3h5M17 8V3h-5M3 12v5h5M17 12v5h-5" />
        </svg>
      </button>
    </div>
  );
}
