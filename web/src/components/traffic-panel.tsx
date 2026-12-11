'use client';

import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { useMeshStore } from '../state/store';
import { api } from '../lib/api';
import type { TrafficRequest, TrafficResponse } from '../lib/api';
import { useEChart, themed } from '../lib/chart-kit';
import { useRunsStore } from '../state/runs';

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

const FAILURE_KINDS = [
  { id: undefined, label: 'None' },
  { id: 'single_node', label: 'Single node' },
  { id: 'multi_node', label: 'Multi node' },
  { id: 'random_nodes', label: 'Random nodes' },
  { id: 'gateway', label: 'Gateway' },
  { id: 'geo_correlated', label: 'Geo-correlated' },
  { id: 'city_power', label: 'City power' },
  { id: 'weather', label: 'Weather' },
] as const;

export default function TrafficPanel() {
  const nodes = useMeshStore((s) => s.nodes);
  const graph = useMeshStore((s) => s.candidateGraph);
  const simResult = useMeshStore((s) => s.simResult);
  const setSimResult = useMeshStore((s) => s.setSimResult);
  const simTimeIndex = useMeshStore((s) => s.simTimeIndex);
  const geoPickMode = useMeshStore((s) => s.geoPickMode);
  const setGeoPickMode = useMeshStore((s) => s.setGeoPickMode);
  const epicenter = useMeshStore((s) => s.simEpicenter);
  const setSimEpicenter = useMeshStore((s) => s.setSimEpicenter);

  const [offline, setOffline] = useState(false);
  const [running, setRunning] = useState(false);
  const [failureKind, setFailureKind] = useState<(typeof FAILURE_KINDS)[number]['id']>(undefined);
  const [failNodeId, setFailNodeId] = useState<string>('');
  const [p, setP] = useState(0.5);
  const [degradation, setDegradation] = useState(6);
  const [radiusM, setRadiusM] = useState(800);
  const [seed, setSeed] = useState(7);
  const [durationS, setDurationS] = useState(600);
  const [demandMode, setDemandMode] = useState<'auto' | 'custom'>('auto');

  const gateways = useMemo(() => {
    const gw = nodes.filter((n) => n.type === 'internet-gateway');
    if (gw.length > 0) return gw.map((n) => n.id);
    return (graph?.candidates ?? []).slice(0, 2).map((c) => c.id);
  }, [nodes, graph]);

  const run = async () => {
    setRunning(true);
    setOffline(false);
    const failure =
      failureKind == null
        ? undefined
        : {
            kind: failureKind,
            node_id: failureKind === 'single_node' && failNodeId ? failNodeId : undefined,
            radius_m: failureKind === 'geo_correlated' ? radiusM : undefined,
            epicenter: failureKind === 'geo_correlated' && epicenter ? epicenter : undefined,
            p: ['random_nodes', 'multi_node', 'city_power', 'weather'].includes(failureKind) ? p : undefined,
            degradation_db: degradation > 0 ? degradation : undefined,
          };
    const req: TrafficRequest = {
      gateway_ids: gateways,
      demands: demandMode === 'auto' ? 'auto' : [],
      seed,
      duration_s: durationS,
      failure,
    };
    const res = await api.traffic(req);
    setRunning(false);
    if (!res) {
      setOffline(true);
      setSimResult(null);
      return;
    }
    setSimResult(res);
    useRunsStore.getState().addRun({
      id: `traffic-${Date.now()}`,
      name: `Traffic · ${failureKind ?? 'none'} · s${seed}`,
      kind: 'traffic',
      createdAt: Date.now(),
      seed,
      runtimeS: null,
      metricLabel: 'dropped_mbps',
      metricValue:
        res.time_series.length > 0 ? res.time_series[res.time_series.length - 1].dropped_mbps : null,
      result: { summary: res.summary, time_series: res.time_series, partitions: res.partitions },
    });
  };

  const slice = simResult?.time_series[Math.min(simTimeIndex, simResult.time_series.length - 1)] ?? null;

  const chartOption = useMemo<EChartsOption | null>(() => {
    if (!simResult || simResult.time_series.length === 0) return null;
    const ts = simResult.time_series;
    return themed({
      grid: { left: 40, right: 10, top: 24, bottom: 22 },
      legend: { data: ['Routed', 'Dropped'], top: 0 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: ts.map((t) => t.t_s) },
      yAxis: { type: 'value', name: 'Mb/s', nameTextStyle: { color: '#8b98a5' } },
      series: [
        { name: 'Routed', type: 'line', data: ts.map((t) => t.routed_mbps), lineStyle: { color: '#22d3ee', width: 1.5 }, symbol: 'none' },
        { name: 'Dropped', type: 'line', data: ts.map((t) => t.dropped_mbps), lineStyle: { color: '#ef4444', width: 1.5 }, symbol: 'none' },
      ],
    });
  }, [simResult]);
  const chart = useEChart(chartOption, 140);

  return (
    <div className="space-y-3">
      {micro('Traffic simulation')}

      <div className="panel !bg-panel/60 px-3 py-2">
        <div className="py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Gateways</span>
          <div className="num mt-0.5 text-[11px] text-ink">
            {gateways.length > 0 ? gateways.join(', ') : 'no gateways — place one or fetch candidates'}
          </div>
        </div>

        <label className="block py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Failure kind</span>
          <select
            value={failureKind ?? ''}
            onChange={(e) => setFailureKind((e.target.value || undefined) as typeof failureKind)}
            className="mt-1 h-8 w-full rounded-[8px] border border-line bg-surface2/80 px-2 text-[12px] text-ink outline-none"
          >
            {FAILURE_KINDS.map((f) => (
              <option key={f.label} value={f.id ?? ''}>{f.label}</option>
            ))}
          </select>
        </label>

        {failureKind === 'single_node' && (
          <label className="block py-1">
            <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Fail node</span>
            <select
              value={failNodeId}
              onChange={(e) => setFailNodeId(e.target.value)}
              className="mt-1 h-8 w-full rounded-[8px] border border-line bg-surface2/80 px-2 text-[12px] text-ink outline-none"
            >
              <option value="">— pick node —</option>
              {nodes.map((n) => (
                <option key={n.id} value={n.id}>{n.name}</option>
              ))}
            </select>
          </label>
        )}

        {failureKind === 'geo_correlated' && (
          <div className="py-1">
            <button
              onClick={() => setGeoPickMode(!geoPickMode)}
              className={`w-full rounded-[8px] border px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] ${
                geoPickMode ? 'border-amber/50 bg-amber/10 text-amber' : 'border-line text-muted hover:text-ink'
              }`}
            >
              {geoPickMode ? 'Click the map…' : epicenter ? `Epicenter ${epicenter.lat.toFixed(4)}, ${epicenter.lon.toFixed(4)}` : 'Set epicenter on map'}
            </button>
            <div className="mt-1 flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Radius</span>
              <span className="num text-[12px] text-ink">{radiusM} m</span>
            </div>
            <input type="range" min={100} max={5000} step={100} value={radiusM} onChange={(e) => setRadiusM(Number(e.target.value))} className="mesh-range mt-0.5 w-full" />
          </div>
        )}

        {failureKind != null && failureKind !== 'single_node' && failureKind !== 'gateway' && (
          <>
            <div className="mt-1 flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Failure prob p</span>
              <span className="num text-[12px] text-ink">{p.toFixed(2)}</span>
            </div>
            <input type="range" min={0} max={1} step={0.05} value={p} onChange={(e) => setP(Number(e.target.value))} className="mesh-range mt-0.5 w-full" />
          </>
        )}

        <div className="mt-1 flex items-center justify-between">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Degradation</span>
          <span className="num text-[12px] text-ink">{degradation} dB</span>
        </div>
        <input type="range" min={0} max={30} step={1} value={degradation} onChange={(e) => setDegradation(Number(e.target.value))} className="mesh-range mt-0.5 w-full" />

        <div className="mt-1 flex items-center justify-between">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Duration</span>
          <span className="num text-[12px] text-ink">{durationS} s</span>
        </div>
        <input type="range" min={60} max={3600} step={60} value={durationS} onChange={(e) => setDurationS(Number(e.target.value))} className="mesh-range mt-0.5 w-full" />

        <div className="mt-1 flex items-center justify-between py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Demands</span>
          <select
            value={demandMode}
            onChange={(e) => setDemandMode(e.target.value as 'auto' | 'custom')}
            className="h-7 rounded border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
          >
            <option value="auto">Auto</option>
            <option value="custom">Custom (backend defaults)</option>
          </select>
        </div>

        <label className="flex items-center justify-between py-1">
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Seed</span>
          <input
            type="number" value={seed}
            onChange={(e) => setSeed(Number(e.target.value) || 0)}
            className="num h-6 w-20 rounded border border-line bg-surface2/80 px-1 text-right text-[11px] text-ink outline-none"
          />
        </label>

        <button
          onClick={run}
          disabled={running}
          className="mt-1.5 w-full rounded-[8px] border border-cyan/50 bg-cyan/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-cyan transition-colors duration-150 hover:bg-cyan/20 disabled:opacity-40"
        >
          {running ? 'Simulating…' : 'Run traffic sim'}
        </button>
      </div>

      {offline && (
        <div className="rounded-[8px] border border-line px-3 py-2">
          <div className="text-[10px] uppercase tracking-[0.14em] text-amber">Analytics offline — endpoints pending</div>
          <button onClick={run} className="mt-1.5 rounded border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted hover:text-ink">
            Retry
          </button>
        </div>
      )}

      {slice && (
        <div className="panel !bg-panel/60 px-3 py-2">
          {micro('Current slice')}
          <div className="num mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 text-[12px]">
            <span className="text-cyan">{slice.routed_mbps.toFixed(1)} routed</span>
            <span className="text-red">{slice.dropped_mbps.toFixed(1)} dropped</span>
            <span className="text-ink">p50 {slice.latency_ms_p50.toFixed(0)} ms</span>
            <span className="text-ink">p95 {slice.latency_ms_p95.toFixed(0)} ms</span>
            <span className="text-emerald">{slice.active_nodes} nodes</span>
            <span className="text-emerald">{slice.active_links} links</span>
          </div>
        </div>
      )}

      {chartOption && chart.div}

      {simResult && simResult.partitions.length > 0 && (
        <div className="panel !bg-panel/60 px-3 py-2">
          {micro('Partitions')}
          <ul className="mt-1 space-y-0.5">
            {simResult.partitions.map((p2, i) => (
              <li key={i} className="num text-[11px]">
                <span className={p2.has_gateway ? 'text-emerald' : 'text-red'}>
                  {p2.nodes.length} node{p2.nodes.length === 1 ? '' : 's'} · {p2.has_gateway ? 'gateway' : 'isolated'}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {slice && slice.events.length > 0 && (
        <div className="panel !bg-panel/60 px-3 py-2">
          {micro('Events')}
          <div className="mt-1 max-h-32 overflow-y-auto">
            {slice.events.map((ev, i) => (
              <div key={i} className="num text-[10px] text-muted">
                <span className="text-faint">T+{slice.t_s}s</span> {ev}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
