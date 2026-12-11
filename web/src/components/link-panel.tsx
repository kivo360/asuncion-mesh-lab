'use client';

import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { useMeshStore, DEFAULT_PARAMS } from '../state/store';
import type { MeshNode } from '../lib/types';
import { api } from '../lib/api';
import type { LinkParams, LinkResult, ProfileResult } from '../lib/api';
import { haversineDistanceM, formatDistance } from '../lib/types';
import { useEChart, themed } from '../lib/chart-kit';

const EMERALD = '#10b981';
const CYAN = '#22d3ee';
const AMBER = '#f59e0b';
const RED = '#ef4444';

function microLabel(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

function BudgetRow({ label, value, tone }: { label: string; value: string; tone?: 'pass' | 'fail' }) {
  return (
    <div
      className={`flex items-center justify-between rounded px-2 py-1 ${
        tone === 'pass' ? 'bg-emerald/10' : tone === 'fail' ? 'bg-red/10' : ''
      }`}
    >
      <span className="text-[10px] uppercase tracking-[0.14em] text-muted">{label}</span>
      <span className={`num text-[12px] ${tone === 'fail' ? 'text-red' : tone === 'pass' ? 'text-emerald' : 'text-ink'}`}>
        {value}
      </span>
    </div>
  );
}

interface FreeEndpoint {
  lat: string;
  lon: string;
  antH: string;
}

const EMPTY_FREE: FreeEndpoint = { lat: '', lon: '', antH: '6' };

function EndpointSlot({ which, node, free, setFree, useFree, setUseFree }: {
  which: 'A' | 'B';
  node: MeshNode | null;
  free: FreeEndpoint;
  setFree: (f: FreeEndpoint) => void;
  useFree: boolean;
  setUseFree: (v: boolean) => void;
}) {
  return (
    <div className="panel !bg-panel/60 px-3 py-2">
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Slot {which}</span>
        <button
          onClick={() => setUseFree(!useFree)}
          className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:text-ink"
        >
          {useFree ? 'use coords' : 'use node'}
        </button>
      </div>
      {!useFree ? (
        <div className="num mt-1 text-[12px] text-ink">
          {node ? `${node.name} · ${node.mastHeightM.toFixed(1)} m` : '— click a node on map —'}
        </div>
      ) : (
        <div className="mt-1 grid grid-cols-3 gap-1.5">
          <input placeholder="lat" value={free.lat} onChange={(e) => setFree({ ...free, lat: e.target.value })} className="num h-6 w-full rounded border border-line bg-surface2/80 px-1 text-[11px] text-ink outline-none" />
          <input placeholder="lon" value={free.lon} onChange={(e) => setFree({ ...free, lon: e.target.value })} className="num h-6 w-full rounded border border-line bg-surface2/80 px-1 text-[11px] text-ink outline-none" />
          <input placeholder="ant m" value={free.antH} onChange={(e) => setFree({ ...free, antH: e.target.value })} className="num h-6 w-full rounded border border-line bg-surface2/80 px-1 text-[11px] text-ink outline-none" />
        </div>
      )}
    </div>
  );
}

export default function LinkPanel() {
  const nodes = useMeshStore((s) => s.nodes);
  const linkNodes = useMeshStore((s) => s.linkNodes);
  const setLinkNodes = useMeshStore((s) => s.setLinkNodes);
  const updateNode = useMeshStore((s) => s.updateNode);

  const [freeA, setFreeA] = useState<FreeEndpoint>(EMPTY_FREE);
  const [freeB, setFreeB] = useState<FreeEndpoint>(EMPTY_FREE);
  const [useFreeA, setUseFreeA] = useState(false);
  const [useFreeB, setUseFreeB] = useState(false);

  const nodeA = linkNodes.a ? nodes.find((n) => n.id === linkNodes.a!.id) ?? null : null;
  const nodeB = linkNodes.b ? nodes.find((n) => n.id === linkNodes.b!.id) ?? null : null;

  const baseParams = nodeA?.params ?? DEFAULT_PARAMS['rooftop-relay'];
  const [freqMHz, setFreqMHz] = useState(baseParams.frequencyMHz);
  const [txPower, setTxPower] = useState(baseParams.txPowerDbm);
  const [txGain, setTxGain] = useState(baseParams.antennaGainDbi);
  const [rxGain, setRxGain] = useState(baseParams.antennaGainDbi);
  const [bwMHz, setBwMHz] = useState(baseParams.channelBandwidthMHz);
  const [rxSens, setRxSens] = useState(baseParams.rxSensitivityDbm);
  const [noiseFigure, setNoiseFigure] = useState(6);
  const [targetMargin, setTargetMargin] = useState(10);

  const [analyzing, setAnalyzing] = useState(false);
  const [offline, setOffline] = useState(false);
  const [profile, setProfile] = useState<ProfileResult | null>(null);
  const [link, setLink] = useState<LinkResult | null>(null);

  const resolveEndpoint = (
    node: MeshNode | null,
    free: FreeEndpoint,
    useFree: boolean,
  ): { lat: number; lon: number; ant_h_m: number } | null => {
    if (!useFree && node) return { lat: node.lat, lon: node.lon, ant_h_m: node.mastHeightM };
    const lat = Number(free.lat);
    const lon = Number(free.lon);
    if (Number.isFinite(lat) && Number.isFinite(lon)) {
      return { lat, lon, ant_h_m: Number(free.antH) || 0 };
    }
    return null;
  };

  const epA = resolveEndpoint(nodeA, freeA, useFreeA);
  const epB = resolveEndpoint(nodeB, freeB, useFreeB);
  const distM =
    epA && epB
      ? haversineDistanceM([epA.lon, epA.lat], [epB.lon, epB.lat])
      : null;

  const analyze = async () => {
    if (!epA || !epB) return;
    setAnalyzing(true);
    setOffline(false);
    const params: LinkParams = {
      frequency_hz: freqMHz * 1e6,
      tx_power_dbm: txPower,
      tx_gain_dbi: txGain,
      rx_gain_dbi: rxGain,
      bandwidth_hz: bwMHz * 1e6,
      rx_sensitivity_dbm: rxSens,
      noise_figure_db: noiseFigure,
      target_margin_db: targetMargin,
    };
    const [prof, lnk] = await Promise.all([
      api.rfProfile(epA, epB),
      api.rfLink(epA, epB, params),
    ]);
    setAnalyzing(false);
    if (!prof && !lnk) {
      setOffline(true);
      setProfile(null);
      setLink(null);
      return;
    }
    setProfile(prof);
    setLink(lnk);
  };

  // ---- cross-section chart -------------------------------------------------
  const antAElev = epA && profile ? (profile.samples[0]?.ground_m ?? 0) + epA.ant_h_m : null;
  const antBElev =
    epB && profile
      ? (profile.samples[profile.samples.length - 1]?.ground_m ?? 0) + epB.ant_h_m
      : null;

  const chartOption = useMemo<EChartsOption | null>(() => {
    if (!profile || antAElev == null || antBElev == null) return null;
    const samples = profile.samples;
    const totalKm = profile.distance_m / 1000;

    const terrainPairs: [number, number][] = samples.map((s) => [s.d_m / 1000, s.ground_m]);
    // obstruction top = ground + object height; render as stacked bar:
    // transparent base at ground level + amber segment of the object height only
    const bldBase: [number, number][] = samples.map((s) => [s.d_m / 1000, s.ground_m]);
    const bldHeight: [number, number | null][] = samples.map((s) => [
      s.d_m / 1000,
      s.is_building ? Math.max(0, s.object_m - s.ground_m) : 0,
    ]);

    const fresnelUpper: [number, number][] = [];
    const fresnelLower: [number, number][] = [];
    const fresnelFail: [number, number][] = [];
    for (const f of link?.fresnel ?? []) {
      const y = antAElev + (antBElev - antAElev) * (f.d_m / 1000 / (totalKm || 1));
      // stacked band: base = y - radius, delta = 2*radius so top edge lands at y + radius
      fresnelLower.push([f.d_m / 1000, y - f.radius_m]);
      fresnelUpper.push([f.d_m / 1000, 2 * f.radius_m]);
      if (!f.passes) fresnelFail.push([f.d_m / 1000, y]);
    }

    return themed({
      grid: { left: 44, right: 14, top: 26, bottom: 26 },
      tooltip: {
        trigger: 'axis',
        formatter: (params: unknown) => {
          const arr = params as { data: number | [number, number]; seriesName: string }[];
          const terrain = arr.find((p) => p.seriesName === 'Terrain');
          const pt = Array.isArray(terrain?.data) ? terrain!.data : [0, 0];
          return `d ${Number(pt[0]).toFixed(2)} km<br/>terrain ${Number(pt[1]).toFixed(1)} m`;
        },
      },
      legend: { data: ['Terrain', 'Buildings', 'LOS'], top: 0 },
      xAxis: { type: 'value', min: 0, max: totalKm, name: 'km', nameTextStyle: { color: '#8b98a5' } },
      yAxis: { type: 'value', scale: true, min: (v: { min: number }) => Math.max(0, Math.floor(v.min - 8)), name: 'm', nameTextStyle: { color: '#8b98a5' } },
      series: [
        {
          name: 'Terrain',
          type: 'line',
          data: terrainPairs,
          lineStyle: { color: CYAN, width: 1.5 },
          areaStyle: { color: 'rgba(34,211,238,0.08)' },
          symbol: 'none',
        },
        {
          name: 'Building base',
          type: 'bar',
          stack: 'bld',
          barCategoryGap: '0%',
          barWidth: '100%',
          data: bldBase,
          itemStyle: { color: 'transparent' },
          silent: true,
          tooltip: { show: false },
        },
        {
          name: 'Buildings',
          type: 'bar',
          stack: 'bld',
          barCategoryGap: '0%',
          barWidth: '100%',
          data: bldHeight,
          itemStyle: { color: 'rgba(245,158,11,0.75)' },
        },
        {
          name: 'Fresnel band',
          type: 'line',
          data: fresnelLower,
          stack: 'fz',
          lineStyle: { opacity: 0 },
          symbol: 'none',
          silent: true,
          tooltip: { show: false },
        },
        {
          name: 'Fresnel band',
          type: 'line',
          data: fresnelUpper,
          stack: 'fz',
          lineStyle: { opacity: 0 },
          areaStyle: { color: 'rgba(16,185,129,0.12)' },
          symbol: 'none',
          silent: true,
          tooltip: { show: false },
        },
        {
          name: 'LOS',
          type: 'line',
          data: [
            [0, antAElev],
            [totalKm, antBElev],
          ],
          lineStyle: {
            color: profile.los.clear ? EMERALD : RED,
            width: 2,
            type: profile.los.clear ? 'solid' : 'dashed',
          },
          symbol: 'none',
        },
        {
          name: 'Fresnel fail',
          type: 'scatter',
          data: fresnelFail,
          itemStyle: { color: RED },
          symbolSize: 4,
        },
      ],
    });
  }, [profile, link, antAElev, antBElev]);

  const chart = useEChart(chartOption, 200);

  const budget = link?.result;
  const verdict = budget
    ? budget.passes
      ? { ok: true, text: `LINK VIABLE — margin ${budget.margin_db >= 0 ? '+' : ''}${budget.margin_db.toFixed(1)} dB` }
      : { ok: false, text: 'LINK FAILS — below sensitivity' }
    : null;

  const applySuggestion = (s: { a_ant_h_m: number; b_ant_h_m: number }) => {
    if (nodeA) updateNode(nodeA.id, { mastHeightM: s.a_ant_h_m });
    if (nodeB) updateNode(nodeB.id, { mastHeightM: s.b_ant_h_m });
  };

  return (
    <div className="space-y-3">
      {microLabel('Link analysis')}
      <EndpointSlot which="A" node={nodeA} free={freeA} setFree={setFreeA} useFree={useFreeA} setUseFree={setUseFreeA} />
      <EndpointSlot which="B" node={nodeB} free={freeB} setFree={setFreeB} useFree={useFreeB} setUseFree={setUseFreeB} />

      {distM !== null && (
        <div className="panel !bg-panel/60 px-3 py-2">
          <div className="flex items-center justify-between py-0.5">
            <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Distance</span>
            <span className="num text-[12px] text-ink">{formatDistance(distM)}</span>
          </div>
        </div>
      )}

      <div className="panel !bg-panel/60 px-3 py-2">
        {microLabel('RF parameters')}
        {([
          ['Freq', 'MHz', freqMHz, setFreqMHz, 100, 6500, 25, 0],
          ['TX power', 'dBm', txPower, setTxPower, 0, 40, 1, 0],
          ['TX gain', 'dBi', txGain, setTxGain, 0, 30, 1, 0],
          ['RX gain', 'dBi', rxGain, setRxGain, 0, 30, 1, 0],
          ['BW', 'MHz', bwMHz, setBwMHz, 0.125, 80, 0.125, 3],
          ['RX sens', 'dBm', rxSens, setRxSens, -130, -50, 1, 0],
          ['Noise fig', 'dB', noiseFigure, setNoiseFigure, 0, 15, 0.5, 1],
          ['Target margin', 'dB', targetMargin, setTargetMargin, 0, 30, 1, 0],
        ] as [string, string, number, (v: number) => void, number, number, number, number][]).map(
          ([label, unit, value, setter, min, max, step, dec]) => (
            <div key={label} className="flex items-center justify-between py-0.5">
              <span className="text-[10px] uppercase tracking-[0.14em] text-muted">{label}</span>
              <div className="flex items-center gap-1.5">
                <input
                  type="range"
                  min={min}
                  max={max}
                  step={step}
                  value={value}
                  onChange={(e) => setter(Number(e.target.value))}
                  className="mesh-range w-24"
                />
                <span className="num w-14 text-right text-[11px] text-ink">
                  {value.toFixed(dec)} <span className="text-faint">{unit}</span>
                </span>
              </div>
            </div>
          ),
        )}
      </div>

      <button
        onClick={analyze}
        disabled={!epA || !epB || analyzing}
        className="w-full rounded-[8px] border border-emerald/50 bg-emerald/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
      >
        {analyzing ? 'Analyzing…' : 'Analyze'}
      </button>

      {offline && (
        <div className="rounded-[8px] border border-line px-3 py-2">
          <div className="text-[10px] uppercase tracking-[0.14em] text-amber">Analytics offline — endpoints pending</div>
          <button
            onClick={analyze}
            className="mt-1.5 rounded border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:text-ink"
          >
            Retry
          </button>
        </div>
      )}

      {chartOption && chart.div}

      {budget && (
        <>
          <div
            className={`rounded-[8px] border px-3 py-2 ${
              verdict?.ok ? 'border-emerald/50 bg-emerald/10' : 'border-red/50 bg-red/10'
            }`}
          >
            <div className={`text-[11px] font-medium uppercase tracking-[0.14em] ${verdict?.ok ? 'text-emerald' : 'text-red'}`}>
              {verdict?.text}
            </div>
            {budget.reasons.length > 0 && (
              <ul className="mt-1.5 space-y-0.5">
                {budget.reasons.map((r) => (
                  <li key={r} className="text-[11px] text-muted">· {r}</li>
                ))}
              </ul>
            )}
          </div>

          <div className="panel !bg-panel/60 space-y-0.5 px-2 py-2">
            {microLabel('Link budget')}
            <BudgetRow label="EIRP" value={`${budget.eirp_dbm.toFixed(1)} dBm`} />
            <BudgetRow label="FSPL" value={`${budget.fspl_db.toFixed(1)} dB`} />
            <BudgetRow label="RX level" value={`${budget.received_dbm.toFixed(1)} dBm`} />
            <BudgetRow label="Noise floor" value={`${budget.noise_dbm.toFixed(1)} dBm`} />
            <BudgetRow label="SNR" value={`${budget.snr_db.toFixed(1)} dB`} tone={budget.snr_db > 0 ? 'pass' : 'fail'} />
            <BudgetRow
              label="Margin"
              value={`${budget.margin_db >= 0 ? '+' : ''}${budget.margin_db.toFixed(1)} dB`}
              tone={budget.passes ? 'pass' : 'fail'}
            />
            <BudgetRow label="MCS" value={budget.mcs} />
            <BudgetRow label="Throughput" value={`${budget.throughput_mbps.toFixed(1)} Mb/s`} />
          </div>

          {profile && (
            <div className="panel !bg-panel/60 px-3 py-2">
              {microLabel('Fresnel clearance')}
              <div className="mt-1 flex items-center justify-between">
                <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Worst point</span>
                <span className="num text-[12px] text-ink">
                  d {(profile.los.worst_d_m / 1000).toFixed(2)} km ·{' '}
                  <span className={profile.los.clear ? 'text-emerald' : 'text-red'}>
                    {profile.los.min_clearance_m.toFixed(1)} m
                  </span>
                </span>
              </div>
            </div>
          )}

          {(link?.suggestions.length ?? 0) > 0 && (
            <div>
              {microLabel('Suggestions')}
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {link!.suggestions.map((s, i) => (
                  <button
                    key={i}
                    onClick={() => applySuggestion(s)}
                    className={`rounded-full border px-2.5 py-1 text-[10px] num transition-colors duration-150 ${
                      s.passes
                        ? 'border-emerald/40 text-emerald hover:bg-emerald/10'
                        : 'border-amber/40 text-amber hover:bg-amber/10'
                    }`}
                  >
                    A {s.a_ant_h_m.toFixed(0)}m / B {s.b_ant_h_m.toFixed(0)}m →{' '}
                    {s.margin_db >= 0 ? '+' : ''}
                    {s.margin_db.toFixed(1)} dB
                  </button>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
