'use client';

import { useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { useRunsStore, type RunRecord } from '../state/runs';
import { useMeshStore } from '../state/store';
import { api, downloadText } from '../lib/api';
import { useEChart, themed } from '../lib/chart-kit';

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

const KIND_TONE: Record<string, string> = {
  traffic: 'text-cyan border-cyan/40',
  blackout: 'text-amber border-amber/40',
  optimize: 'text-emerald border-emerald/40',
  compare: 'text-violet-300 border-violet-400/40',
};

// run payloads are authored in this repo (addRun callers); guards just restore the type lost to the store
interface TrafficRunPayload { time_series: { t_s: number; routed_mbps: number; dropped_mbps: number }[] }
interface BlackoutRunPayload { availability: { hour: number; availability_frac: number }[] }
interface OptimizeRunPayload { objective_values: Record<string, number> }

function trafficPayload(r: unknown): TrafficRunPayload | null {
  if (typeof r === 'object' && r !== null && 'time_series' in r) return r as TrafficRunPayload;
  return null;
}
function blackoutPayload(r: unknown): BlackoutRunPayload | null {
  if (typeof r === 'object' && r !== null && 'availability' in r) return r as BlackoutRunPayload;
  return null;
}
function optimizePayload(r: unknown): OptimizeRunPayload | null {
  if (typeof r === 'object' && r !== null && 'objective_values' in r) return r as OptimizeRunPayload;
  return null;
}

interface CompareRunRow {
  preset_id: string;
  name: string;
  coverage_pct: number;
  throughput_mbps: number;
  resilience_pct: number;
  fairness: number;
  cost_usd: number;
}

function compareRowsFrom(r: unknown): CompareRunRow[] {
  if (typeof r !== 'object' || r === null || !('rows' in r)) return [];
  const raw: unknown = (r as Record<string, unknown>).rows;
  if (!Array.isArray(raw)) return [];
  const rows: CompareRunRow[] = [];
  for (const entry of raw) {
    if (entry === null || typeof entry !== 'object') continue;
    const e = entry as Record<string, unknown>;
    rows.push({
      preset_id: String(e.preset_id ?? ''),
      name: String(e.name ?? e.preset_id ?? ''),
      coverage_pct: typeof e.coverage_pct === 'number' ? e.coverage_pct : 0,
      throughput_mbps: typeof e.throughput_mbps === 'number' ? e.throughput_mbps : 0,
      resilience_pct: typeof e.resilience_pct === 'number' ? e.resilience_pct : 0,
      fairness: typeof e.fairness === 'number' ? e.fairness : 0,
      cost_usd: typeof e.cost_usd === 'number' ? e.cost_usd : 0,
    });
  }
  return rows;
}

function runMetric(r: RunRecord): string {
  return r.metricValue != null ? `${r.metricLabel}: ${r.metricValue}` : '—';
}

export default function ComparePanel() {
  const runs = useRunsStore((s) => s.runs);
  const removeRun = useRunsStore((s) => s.removeRun);
  const projectId = useMeshStore((s) => s.projectId);
  const [detail, setDetail] = useState<RunRecord | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  // localStorage-backed store: render after mount so SSR HTML matches first client render
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  const exportProject = async (which: 'plan.geojson' | 'bom.csv' | 'summary.md') => {
    const pid = projectId ?? 'default';
    const fetcher =
      which === 'plan.geojson' ? api.exportPlan : which === 'bom.csv' ? api.exportBom : api.exportSummary;
    const text = await fetcher(pid);
    if (!text) {
      setToast('Export unavailable — endpoints pending');
      setTimeout(() => setToast(null), 2500);
      return;
    }
    downloadText(`${pid}-${which}`, text);
    setToast(null);
  };

  const detailChart = useMemo<EChartsOption | null>(() => {
    const payload = detail ? trafficPayload(detail.result) : null;
    const ts = payload?.time_series;
    if (!ts || ts.length === 0) return null;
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
  }, [detail]);
  const chart = useEChart(detailChart, 150);

  const availabilityChart = useMemo<EChartsOption | null>(() => {
    const payload = detail ? blackoutPayload(detail.result) : null;
    const av = payload?.availability;
    if (!av || av.length === 0) return null;
    return themed({
      grid: { left: 40, right: 10, top: 20, bottom: 22 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'category', data: av.map((a) => a.hour) },
      yAxis: { type: 'value', max: 1 },
      series: [
        { name: 'Availability', type: 'line', areaStyle: { color: 'rgba(16,185,129,0.15)' }, lineStyle: { color: '#10b981', width: 1.5 }, data: av.map((a) => a.availability_frac), symbol: 'none' },
      ],
    });
  }, [detail]);
  const avChart = useEChart(availabilityChart, 150);

  // compare runs: preset scores as a small bar chart
  const compareChartOption = useMemo<EChartsOption | null>(() => {
    if (!detail || detail.kind !== 'compare') return null;
    const rows = compareRowsFrom(detail.result);
    if (rows.length === 0) return null;
    const sorted = [...rows].sort((a, b) => b.coverage_pct - a.coverage_pct);
    return themed({
      grid: { left: 70, right: 24, top: 8, bottom: 18 },
      tooltip: { trigger: 'axis' },
      xAxis: { type: 'value', axisLabel: { formatter: '{value}%' } },
      yAxis: { type: 'category', data: sorted.map((r) => r.name), axisLabel: { fontSize: 9, width: 62, overflow: 'truncate' } },
      series: [
        {
          name: 'Coverage %',
          type: 'bar',
          data: sorted.map((r) => Number(r.coverage_pct.toFixed(1))),
          itemStyle: { color: '#10b981' },
          barWidth: 9,
          label: { show: true, position: 'right', fontSize: 9, color: '#8b98a5', formatter: '{c}%' },
        },
      ],
    });
  }, [detail]);
  const compareChart = useEChart(compareChartOption, 130);

  const downloadRun = (r: RunRecord) => downloadText(`${r.id}.json`, JSON.stringify(r.result, null, 2), 'application/json');

  return (
    <div className="space-y-3">
      {micro('Scenario comparison')}

      {(!mounted || runs.length === 0) && !detail ? (
        <div className="rounded-[8px] border border-line px-3 py-2 text-[11px] text-muted">
          {mounted
            ? 'No stored runs yet — run a traffic, blackout, or optimization sim and it lands here (last 8 kept).'
            : 'Loading stored runs…'}
        </div>
      ) : runs.length > 0 ? (
        <div className="panel !bg-panel/60 overflow-x-auto px-2 py-2">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="text-[9px] uppercase tracking-[0.14em] text-faint">
                <th className="text-left font-normal">Name</th>
                <th className="text-left font-normal">Kind</th>
                <th className="text-left font-normal">Metric</th>
                <th className="text-right font-normal">Seed</th>
                <th className="text-right font-normal">Runtime</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr
                  key={r.id}
                  onClick={() => setDetail(r)}
                  className="cursor-pointer border-t border-line transition-colors duration-150 hover:bg-surface2/40"
                >
                  <td className="py-1 pr-2 text-ink">{r.name}</td>
                  <td className="py-1 pr-2">
                    <span className={`rounded border px-1 py-0.5 text-[9px] uppercase tracking-[0.14em] ${KIND_TONE[r.kind]}`}>
                      {r.kind}
                    </span>
                  </td>
                  <td className="num py-1 pr-2 text-muted">{runMetric(r)}</td>
                  <td className="num py-1 pr-2 text-right text-faint">{r.seed ?? '—'}</td>
                  <td className="num py-1 pr-2 text-right text-faint">
                    {r.runtimeS != null ? `${r.runtimeS.toFixed(2)}s` : '—'}
                  </td>
                  <td className="py-1 text-right">
                    <button
                      onClick={(e) => { e.stopPropagation(); downloadRun(r); }}
                      className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-muted hover:text-ink"
                    >
                      Export
                    </button>
                    <button
                      onClick={(e) => { e.stopPropagation(); removeRun(r.id); if (detail?.id === r.id) setDetail(null); }}
                      className="ml-1 rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-muted hover:text-red"
                    >
                      ×
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <div>
        {micro('Project exports')}
        <div className="mt-1.5 grid grid-cols-3 gap-1.5">
          {(['plan.geojson', 'bom.csv', 'summary.md'] as const).map((f) => (
            <button
              key={f}
              onClick={() => exportProject(f)}
              className="rounded-[8px] border border-line px-2 py-1.5 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:border-linebright hover:text-ink"
            >
              {f.split('.')[1]}
            </button>
          ))}
        </div>
        {toast && (
          <div className="mt-1.5 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
            {toast}
          </div>
        )}
      </div>

      {detail && (
        <div className="panel !bg-panel/70 px-3 py-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium text-ink">{detail.name}</span>
            <button onClick={() => setDetail(null)} className="text-[10px] uppercase tracking-[0.14em] text-muted hover:text-ink">
              Close
            </button>
          </div>
          {detail && optimizePayload(detail.result) &&
            (() => {
              const obj = optimizePayload(detail.result)!.objective_values;
              return (
                <div className="num mt-1.5 grid grid-cols-2 gap-x-3 gap-y-0.5 text-[12px]">
                  {Object.entries(obj).map(([k, v]) => (
                    <div key={k} className="flex justify-between">
                      <span className="text-muted">{k.replace(/_/g, ' ')}</span>
                      <span className="text-ink">{typeof v === 'number' ? v.toFixed(2) : String(v)}</span>
                    </div>
                  ))}
                </div>
              );
            })()}
          {detailChart && chart.div}
          {compareChartOption && compareChart.div}
          {availabilityChart && avChart.div}
        </div>
      )}
    </div>
  );
}
