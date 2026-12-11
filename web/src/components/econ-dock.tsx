'use client';

import { useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { useMeshStore } from '../state/store';
import { useEconStore, ECO_CLASSES, HARDWARE_CATEGORIES } from '../state/econ-store';
import { useRunsStore } from '../state/runs';
import { api } from '../lib/api';
import type {
  CompletenessResponse,
  CostsSummary,
  DemandCurveKind,
  HardwareProfile,
} from '../lib/api';
import { useEChart, themed } from '../lib/chart-kit';
import SweepCard from './sweep-card';

const PYG_RATE = 7300; // est. market rate, backend default — NOT a quote

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

function fmtUsd(v: number): string {
  return `$${v.toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
}
function fmtPyg(v: number): string {
  return `₲${Math.round(v).toLocaleString('en-US')}`;
}

function Chip({
  on,
  onClick,
  children,
  tone = 'emerald',
}: {
  on: boolean;
  onClick: () => void;
  children: React.ReactNode;
  tone?: 'emerald' | 'violet' | 'cyan' | 'amber';
}) {
  const tones: Record<string, string> = {
    emerald: 'border-emerald/60 text-emerald',
    violet: 'border-violet-400/60 text-violet-300',
    cyan: 'border-cyan/60 text-cyan',
    amber: 'border-amber/60 text-amber',
  };
  return (
    <button
      onClick={onClick}
      aria-pressed={on}
      className={`rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-[0.12em] transition-colors duration-150 ${
        on ? `${tones[tone]} bg-surface2` : 'border-line text-faint hover:text-muted'
      }`}
    >
      {children}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Overlay toggles
// ---------------------------------------------------------------------------

function OverlaySection() {
  const ecoOn = useEconStore((s) => s.ecoOverlayOn);
  const setEcoOverlay = useEconStore((s) => s.setEcoOverlay);
  const ecoClassFilter = useEconStore((s) => s.ecoClassFilter);
  const setEcoClassFilter = useEconStore((s) => s.setEcoClassFilter);
  const clustersOn = useEconStore((s) => s.clustersOverlayOn);
  const setClustersOverlay = useEconStore((s) => s.setClustersOverlay);
  const anchorsOn = useEconStore((s) => s.anchorsOverlayOn);
  const setAnchorsOverlay = useEconStore((s) => s.setAnchorsOverlay);
  const zonesOn = useEconStore((s) => s.priorityZonesOverlayOn);
  const setPriorityZonesOverlay = useEconStore((s) => s.setPriorityZonesOverlay);

  return (
    <div className="panel px-3 py-2.5">
      {micro('Map overlays')}
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        <Chip on={ecoOn} onClick={() => setEcoOverlay(!ecoOn)} tone="cyan">Eco POIs</Chip>
        <Chip on={clustersOn} onClick={() => setClustersOverlay(!clustersOn)} tone="violet">Clusters</Chip>
        <Chip on={anchorsOn} onClick={() => setAnchorsOverlay(!anchorsOn)}>Anchors</Chip>
        <Chip on={zonesOn} onClick={() => setPriorityZonesOverlay(!zonesOn)} tone="amber">Priority zones</Chip>
      </div>
      {ecoOn && (
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          <Chip on={ecoClassFilter === null} onClick={() => setEcoClassFilter(null)} tone="cyan">All</Chip>
          {ECO_CLASSES.map((c) => (
            <Chip
              key={c.id}
              on={ecoClassFilter === c.id}
              onClick={() => setEcoClassFilter(ecoClassFilter === c.id ? null : c.id)}
              tone="cyan"
            >
              {c.label}
            </Chip>
          ))}
        </div>
      )}
      {(ecoOn || clustersOn) && (
        <div className="mt-2 flex items-center gap-3 text-[10px] text-muted">
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-full border border-emerald/70" /> install sites
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-full bg-cyan/50" /> demand locations
          </span>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Plan this area
// ---------------------------------------------------------------------------

function PlanAreaSection() {
  const neighborhoods = useEconStore((s) => s.neighborhoods);
  const areaNeighborhoodId = useEconStore((s) => s.areaNeighborhoodId);
  const setAreaNeighborhood = useEconStore((s) => s.setAreaNeighborhood);
  const areaBudget = useEconStore((s) => s.areaBudget);
  const setAreaBudget = useEconStore((s) => s.setAreaBudget);
  const areaResult = useEconStore((s) => s.areaResult);
  const areaLoading = useEconStore((s) => s.areaLoading);
  const runAreaPlan = useEconStore((s) => s.runAreaPlan);
  const loadNeighborhoods = useEconStore((s) => s.loadNeighborhoods);
  const requestFlyToBounds = useEconStore((s) => s.requestFlyToBounds);
  const currency = useEconStore((s) => s.currency);
  const setCurrency = useEconStore((s) => s.setCurrency);
  const [offline, setOffline] = useState(false);
  const [bbox, setBbox] = useState<[string, string, string, string]>(['', '', '', '']);

  useEffect(() => {
    void loadNeighborhoods();
  }, [loadNeighborhoods]);

  const selected = neighborhoods.find((n) => n.id === areaNeighborhoodId) ?? null;

  const parseBbox = (): [number, number, number, number] | null => {
    if (selected?.bbox) return selected.bbox;
    const nums = bbox.map(Number);
    if (nums.some((v) => !Number.isFinite(v)) || !bbox.every((s) => s.trim().length > 0)) return null;
    const [w, s, e, n] = nums;
    if (!(w < e && s < n)) return null;
    return [w, s, e, n];
  };

  const run = async () => {
    const b = parseBbox();
    if (!b) return;
    setOffline(false);
    requestFlyToBounds(b);
    await runAreaPlan(b);
    if (useEconStore.getState().areaResult === null) setOffline(true);
  };

  const r = areaResult;
  const catTotals = useMemo(() => {
    if (!r) return [] as { cat: string; total: number }[];
    const by = new Map<string, number>();
    for (const b of r.bom) {
      const k = b.category ?? 'other';
      by.set(k, (by.get(k) ?? 0) + b.subtotal_usd);
    }
    return [...by.entries()].map(([cat, total]) => ({ cat, total })).sort((a, b) => b.total - a.total);
  }, [r]);
  const catMax = catTotals.length > 0 ? catTotals[0].total : 0;
  const fmtMoney = (v: number) => (currency === 'usd' ? fmtUsd(v) : fmtPyg(v * PYG_RATE));

  return (
    <div className="panel px-3 py-2.5">
      {micro('Plan this area — pick a neighborhood + budget')}
      <div className="mt-1.5 space-y-1.5">
        <select
          value={areaNeighborhoodId ?? ''}
          onChange={(e) => setAreaNeighborhood(e.target.value === '' ? null : e.target.value)}
          className="h-7 w-full rounded border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
        >
          <option value="">— select neighborhood —</option>
          {neighborhoods.map((n) => (
            <option key={n.id} value={n.id}>{n.name}</option>
          ))}
        </select>
        {!selected && (
          <div className="grid grid-cols-4 gap-1">
            {(['W', 'S', 'E', 'N'] as const).map((lab, i) => (
              <input
                key={lab}
                value={bbox[i]}
                onChange={(e) => {
                  const next = [...bbox] as [string, string, string, string];
                  next[i] = e.target.value;
                  setBbox(next);
                }}
                placeholder={lab}
                className="num h-7 w-full rounded border border-line bg-surface2/80 px-1 text-[10px] text-ink outline-none focus:border-linebright"
              />
            ))}
          </div>
        )}
        <div className="flex items-center gap-1.5">
          <div className="flex h-7 flex-1 items-center gap-1 rounded border border-line bg-surface2/80 px-2">
            <span className="num text-[11px] text-faint">$</span>
            <input
              type="number"
              min={0}
              value={areaBudget}
              onChange={(e) => setAreaBudget(Number(e.target.value))}
              className="num h-full w-full bg-transparent text-right text-[11px] text-ink outline-none"
            />
          </div>
          <button
            onClick={run}
            disabled={areaLoading || parseBbox() === null}
            className="h-7 whitespace-nowrap rounded border border-emerald/50 bg-emerald/10 px-2.5 text-[10px] uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
          >
            {areaLoading ? 'Planning…' : 'Plan area'}
          </button>
        </div>
      </div>

      {r && (
        <div className="mt-2 space-y-2">
          {!r.scopeConfirmed && (
            <div className="rounded-[8px] border border-amber/40 bg-amber/5 px-2 py-1.5 text-[10px] leading-snug text-amber">
              bbox scope not confirmed by API — these may be city-wide numbers, not this area's plan
            </div>
          )}
          <div className="grid grid-cols-4 gap-1.5">
            {[
              { l: 'Coverage', v: r.coverage_pct != null ? `${r.coverage_pct.toFixed(1)}%` : '—', tone: 'text-emerald' },
              { l: 'Nodes', v: String(r.nodes), tone: 'text-ink' },
              { l: 'Edges', v: String(r.edges), tone: 'text-ink' },
              { l: 'Cost', v: r.cost_usd != null ? fmtMoney(r.cost_usd) : '—', tone: 'text-cyan' },
            ].map((s) => (
              <div key={s.l} className="rounded-[8px] border border-line px-1.5 py-1.5">
                <div className="text-[9px] uppercase tracking-[0.12em] text-faint">{s.l}</div>
                <div className={`num text-[12px] ${s.tone}`}>{s.v}</div>
              </div>
            ))}
          </div>

          {r.bom.length > 0 && (
            <div className="rounded-[8px] border border-line px-2 py-1.5">
              <div className="flex items-center justify-between">
                {micro('Parts needed for this area')}
                <button
                  onClick={() => setCurrency(currency === 'usd' ? 'pyg' : 'usd')}
                  className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-muted hover:text-ink"
                >
                  {currency === 'usd' ? 'USD' : 'PYG'}
                </button>
              </div>
              <table className="mt-1 w-full">
                <thead>
                  <tr className="text-left text-[9px] uppercase tracking-[0.12em] text-faint">
                    <th className="py-0.5 pr-2 font-medium">Item</th>
                    <th className="py-0.5 pr-2 text-right font-medium">Qty</th>
                    <th className="py-0.5 text-right font-medium">Subtotal</th>
                  </tr>
                </thead>
                <tbody>
                  {r.bom.map((b, i) => (
                    <tr key={`${b.item}-${i}`} className="border-t border-line/60 text-[11px]">
                      <td className="py-0.5 pr-2 text-muted">{b.item}</td>
                      <td className="num py-0.5 pr-2 text-right text-muted">{b.qty}</td>
                      <td className="num py-0.5 text-right text-ink">{fmtMoney(b.subtotal_usd)}</td>
                    </tr>
                  ))}
                  <tr className="border-t border-line text-[11px]">
                    <td className="py-1 text-[10px] uppercase tracking-[0.12em] text-faint" colSpan={2}>Total</td>
                    <td className="num py-1 text-right text-emerald">{r.bom_total_usd != null ? fmtMoney(r.bom_total_usd) : '—'}</td>
                  </tr>
                </tbody>
              </table>
              {catTotals.length > 0 && (
                <div className="mt-1.5 space-y-0.5">
                  {catTotals.slice(0, 6).map((c) => (
                    <div key={c.cat} className="flex items-center gap-1.5">
                      <span className="w-16 truncate text-[9px] uppercase tracking-[0.1em] text-faint">{c.cat}</span>
                      <div className="h-1.5 flex-1 rounded-full bg-surface2">
                        <div
                          className="h-1.5 rounded-full bg-emerald/70"
                          style={{ width: `${catMax > 0 ? Math.max(3, (c.total / catMax) * 100) : 3}%` }}
                        />
                      </div>
                      <span className="num w-14 text-right text-[10px] text-muted">{fmtMoney(c.total)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
      {offline && (
        <div className="mt-2 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Area plan unavailable — optimizer bbox support pending ·{' '}
          <button onClick={run} className="underline hover:text-ink">retry</button>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Hardware library
// ---------------------------------------------------------------------------

function specNum(h: HardwareProfile, key: string): number | null {
  const v = h.specs?.[key];
  return typeof v === 'number' ? v : typeof v === 'string' && Number.isFinite(Number(v)) ? Number(v) : null;
}

function HardwareSection() {
  const catalog = useEconStore((s) => s.hardwareCatalog);
  const category = useEconStore((s) => s.hardwareCategory);
  const setCategory = useEconStore((s) => s.setHardwareCategory);
  const loading = useEconStore((s) => s.hardwareLoading);
  const loadHardware = useEconStore((s) => s.loadHardware);
  const importHardware = useEconStore((s) => s.importHardware);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState('');
  const [importReport, setImportReport] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    void loadHardware().then(() => {
      if (useEconStore.getState().hardwareCatalog.length === 0) setOffline(true);
    });
  }, [loadHardware]);

  const rows = category ? catalog.filter((h) => h.category === category) : catalog;

  const doImport = async () => {
    setImportReport(null);
    const parsed: Parameters<typeof importHardware>[0] = [];
    const bad: string[] = [];
    for (const line of importText.split('\n')) {
      const t = line.trim();
      if (t.length === 0) continue;
      const parts = t.split(',').map((s) => s.trim());
      if (parts.length < 3 || !Number.isFinite(Number(parts[2]))) {
        bad.push(t.slice(0, 40));
        continue;
      }
      const cost = Number(parts[2]);
      if (!Number.isFinite(cost) || cost < 0 || parts[0].length === 0) {
        bad.push(t.slice(0, 40));
        continue;
      }
      const power = Number(parts[3]);
      const sourceUrl = /^https?:\/\//.test(parts[4] ?? '') ? parts[4] : undefined;
      parsed.push({
        name: parts[0],
        category: (parts[1] || 'radio').toLowerCase(),
        cost_usd: cost,
        power_watts: parts[3] !== undefined && parts[3] !== '' && Number.isFinite(power) && power >= 0 ? power : undefined,
        source_url: sourceUrl,
        verified: sourceUrl !== undefined,
      });
    }
    if (parsed.length === 0 && bad.length === 0) {
      setImportReport('nothing to import');
      return;
    }
    const res = await importHardware(parsed);
    setImportReport(
      `imported ${res.imported}, rejected ${res.imported === 0 && bad.length > 0 ? bad.length : res.rejected.length}` +
        (res.rejected.length + bad.length > 0
          ? ` — reasons: ${[...res.rejected.map((r) => r.reason), ...bad.map(() => 'unparseable line')].slice(0, 3).join('; ')}`
          : ''),
    );
    setImportText('');
  };

  return (
    <div className="panel px-3 py-2.5">
      <div className="flex items-center justify-between">
        {micro('Hardware library — what things cost')}
        <button
          onClick={() => setImportOpen(!importOpen)}
          className="rounded border border-cyan/50 bg-cyan/10 px-2 py-0.5 text-[9px] uppercase tracking-[0.12em] text-cyan hover:bg-cyan/20"
        >
          Import costs
        </button>
      </div>
      <div className="mt-1 text-[10px] leading-snug text-faint">
        costs are approximate street prices — import verified quotes to replace them
      </div>

      {importOpen && (
        <div className="mt-2 space-y-1.5 rounded-[8px] border border-line px-2 py-2">
          <textarea
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            rows={4}
            placeholder={'name,category,cost_usd,power_watts,source_url\nUbiquiti LiteBeam 5AC,radio,59,7,https://…'}
            className="num w-full rounded border border-line bg-surface2/80 px-2 py-1.5 text-[10px] text-ink outline-none focus:border-linebright"
          />
          <div className="flex items-center gap-1.5">
            <button
              onClick={doImport}
              className="rounded border border-emerald/50 bg-emerald/10 px-2.5 py-1 text-[10px] uppercase tracking-[0.14em] text-emerald hover:bg-emerald/20"
            >
              Import
            </button>
            {importReport && <span className="num text-[10px] text-muted">{importReport}</span>}
          </div>
        </div>
      )}

      <div className="mt-2 flex flex-wrap gap-1">
        <Chip on={category === null} onClick={() => setCategory(null)}>All</Chip>
        {HARDWARE_CATEGORIES.map((c) => (
          <Chip key={c} on={category === c} onClick={() => setCategory(category === c ? null : c)}>
            {c}
          </Chip>
        ))}
      </div>

      {loading && <div className="mt-2 text-[11px] text-faint">loading catalog…</div>}
      {offline && !loading && (
        <div className="mt-2 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Catalog offline · <button onClick={() => void loadHardware()} className="underline hover:text-ink">retry</button>
        </div>
      )}

      {!loading && rows.length > 0 && (
        <div className="mt-1.5 space-y-px">
          {rows.slice(0, 120).map((h) => {
            const gain = specNum(h, 'antenna_gain_dbi');
            const power = specNum(h, 'power_watts');
            const isOpen = expanded === h.id;
            return (
              <div key={h.id} className="rounded-[6px] border border-line/70">
                <button
                  onClick={() => setExpanded(isOpen ? null : h.id)}
                  className="grid w-full grid-cols-[1fr_auto] items-center gap-1 px-2 py-1 text-left hover:bg-surface2/50"
                >
                  <div className="min-w-0">
                    <div className="truncate text-[11px] text-ink">{h.name}</div>
                    <div className="mt-0.5 flex items-center gap-1.5">
                      <span className="rounded border border-line px-1 text-[9px] uppercase tracking-[0.1em] text-muted">{h.category}</span>
                      {h.verified ? (
                        <span className="rounded border border-emerald/40 px-1 text-[9px] uppercase tracking-[0.1em] text-emerald">verified</span>
                      ) : (
                        <span className="rounded border border-amber/40 px-1 text-[9px] uppercase tracking-[0.1em] text-amber">approx</span>
                      )}
                    </div>
                  </div>
                  <div className="num text-right text-[12px] text-cyan">
                    {h.cost_usd != null ? fmtUsd(h.cost_usd) : '—'}
                    <div className="num text-[9px] text-faint">
                      {power != null ? `${power}W` : ''}{gain != null ? ` · ${gain}dBi` : ''}
                    </div>
                  </div>
                </button>
                {isOpen && (
                  <div className="border-t border-line/70 px-2 py-1.5">
                    <ul className="space-y-0.5 text-[10px] text-muted">
                      {power != null && <li>power draw: <span className="num text-ink">{power} W</span></li>}
                      {gain != null && <li>antenna gain: <span className="num text-ink">{gain} dBi</span></li>}
                      {specNum(h, 'beamwidth_deg') != null && (
                        <li>beamwidth: <span className="num text-ink">{specNum(h, 'beamwidth_deg')}°</span></li>
                      )}
                      {h.source_url ? (
                        <li>
                          source:{' '}
                          <a href={h.source_url} target="_blank" rel="noreferrer" className="text-cyan underline">
                            link
                          </a>
                        </li>
                      ) : (
                        <li>no source URL — unverified</li>
                      )}
                    </ul>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Deployment costs
// ---------------------------------------------------------------------------

function DeploymentCostsSection() {
  const projectId = useMeshStore((s) => s.projectId);
  const summary = useEconStore((s) => s.bomSummary);
  const loading = useEconStore((s) => s.costsLoading);
  const loadCosts = useEconStore((s) => s.loadCosts);
  const currency = useEconStore((s) => s.currency);
  const setCurrency = useEconStore((s) => s.setCurrency);
  const [offline, setOffline] = useState(false);
  const [openNode, setOpenNode] = useState<string | null>(null);

  const load = async () => {
    setOffline(false);
    await loadCosts(projectId ?? 'default');
    if (useEconStore.getState().bomSummary === null) setOffline(true);
  };

  useEffect(() => {
    if (projectId) void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  const stackedOption = useMemo<EChartsOption | null>(() => {
    const s = summary;
    if (!s || s.per_node.length === 0) return null;
    // split first-year cost into equipment (params cost basis) vs install vs opex (remainder)
    const totals = s.bom_lines.reduce<{ equipment: number; install: number; opex: number }>(
      (acc, b) => {
        const cat = String(b.category ?? b.kind ?? '').toLowerCase();
        const usd = typeof b.total_usd === 'number' ? b.total_usd : 0;
        if (cat.includes('install') || cat.includes('labour') || cat.includes('labor')) acc.install += usd;
        else if (cat.includes('opex') || cat.includes('energy')) acc.opex += usd;
        else acc.equipment += usd;
        return acc;
      },
      { equipment: 0, install: 0, opex: 0 },
    );
    const total = totals.equipment + totals.install + totals.opex;
    if (total <= 0) return null;
    return themed({
      grid: { left: 8, right: 8, top: 4, bottom: 18 },
      xAxis: { type: 'value', show: false },
      yAxis: { type: 'category', data: [''], show: false },
      series: [
        { type: 'bar', stack: 'c', data: [totals.equipment], itemStyle: { color: '#10b981' }, barWidth: 14 },
        { type: 'bar', stack: 'c', data: [totals.install], itemStyle: { color: '#22d3ee' } },
        { type: 'bar', stack: 'c', data: [totals.opex], itemStyle: { color: '#f59e0b' } },
      ],
      legend: { data: ['Equipment', 'Install', 'Opex yr1'], bottom: 0, left: 'center' },
    } as unknown as EChartsOption);
  }, [summary]);
  const stackedChart = useEChart(stackedOption, 64);

  const pieOption = useMemo<EChartsOption | null>(() => {
    const s = summary;
    if (!s || s.bom_lines.length === 0) return null;
    const by = new Map<string, number>();
    for (const b of s.bom_lines) {
      const cat = String(b.category ?? b.kind ?? 'other');
      const usd = typeof b.total_usd === 'number' ? b.total_usd : 0;
      if (usd > 0) by.set(cat, (by.get(cat) ?? 0) + usd);
    }
    if (by.size === 0) return null;
    return themed({
      tooltip: { trigger: 'item', valueFormatter: (v: unknown) => fmtUsd(Number(v)) },
      series: [
        {
          type: 'pie',
          radius: ['38%', '72%'],
          label: { show: true, fontSize: 9, color: '#8b98a5', formatter: '{b}' },
          data: [...by.entries()].map(([name, value]) => ({ name, value: Number(value.toFixed(2)) })),
        },
      ],
    });
  }, [summary]);
  const pieChart = useEChart(pieOption, 130);

  const fmtMoney = (v: number) => (currency === 'usd' ? fmtUsd(v) : fmtPyg(v * PYG_RATE));

  return (
    <div className="panel px-3 py-2.5">
      <div className="flex items-center justify-between">
        {micro('Deployment costs — what you have built')}
        <div className="flex items-center gap-1">
          <button
            onClick={() => setCurrency('usd')}
            className={`rounded border px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] ${currency === 'usd' ? 'border-emerald/60 text-emerald' : 'border-line text-faint hover:text-muted'}`}
          >
            USD
          </button>
          <button
            onClick={() => setCurrency('pyg')}
            className={`rounded border px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] ${currency === 'pyg' ? 'border-emerald/60 text-emerald' : 'border-line text-faint hover:text-muted'}`}
          >
            PYG
          </button>
          <button
            onClick={load}
            disabled={loading}
            className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-muted hover:text-ink disabled:opacity-40"
          >
            {loading ? '…' : 'Refresh'}
          </button>
        </div>
      </div>

      {!summary && !offline && !loading && (
        <button
          onClick={load}
          className="mt-2 w-full rounded-[8px] border border-line px-3 py-1.5 text-[10px] uppercase tracking-[0.14em] text-muted hover:text-ink"
        >
          Load costs
        </button>
      )}
      {offline && (
        <div className="mt-2 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Costs endpoint offline · <button onClick={load} className="underline hover:text-ink">retry</button>
        </div>
      )}

      {summary && (
        <div className="mt-2 space-y-2">
          <div className="rounded-[8px] border border-line px-2 py-1.5">
            {stackedOption ? (
              stackedChart.div
            ) : (
              <div className="py-2 text-center text-[10px] uppercase tracking-[0.14em] text-faint">no bom data</div>
            )}
            <div className="mt-1 flex items-center justify-between text-[10px] text-muted">
              <span className="uppercase tracking-[0.12em] text-faint">First-year total</span>
              <span className="num text-[13px] text-emerald">{fmtMoney(summary.project_total_usd)}</span>
            </div>
            {currency === 'usd' && (
              <div className="text-right text-[9px] text-faint">₲ {summary.project_total_pyg.toLocaleString('en-US', { maximumFractionDigits: 0 })} (est.)</div>
            )}
          </div>
          {pieOption && (
            <div className="rounded-[8px] border border-line px-2 py-1">
              {pieChart.div}
            </div>
          )}
          <div className="rounded-[8px] border border-line px-2 py-1.5">
            {micro('Per-node')}
            <div className="mt-0.5 max-h-52 overflow-y-auto">
              {summary.per_node.slice(0, 100).map((n) => (
                <div key={n.node_id} className="border-b border-line/50 last:border-0">
                  <button
                    onClick={() => setOpenNode(openNode === n.node_id ? null : n.node_id)}
                    className="flex w-full items-center justify-between px-0.5 py-1 text-left hover:bg-surface2/40"
                  >
                    <span className="truncate text-[11px] text-muted">{n.name}</span>
                    <span className="num text-[11px] text-ink">{fmtMoney(n.total_first_year_usd)}</span>
                  </button>
                  {openNode === n.node_id && (
                    <div className="px-0.5 pb-1.5 text-[10px] text-faint">
                      hardware basis: node params cost basis ·{' '}
                      <span className="num">{fmtPyg(n.total_first_year_usd * PYG_RATE)}</span> (PYG est.)
                    </div>
                  )}
                </div>
              ))}
              {summary.per_node.length === 0 && (
                <div className="py-1.5 text-center text-[10px] text-faint">no placed nodes — build mode adds them</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Preset comparison
// ---------------------------------------------------------------------------

const RADAR_AXES = ['coverage', 'throughput', 'resilience', 'cost', 'fairness'] as const;

function PresetComparisonSection() {
  const presets = useEconStore((s) => s.presets);
  const loadPresets = useEconStore((s) => s.loadPresets);
  const compareBudget = useEconStore((s) => s.compareBudget);
  const setCompareBudget = useEconStore((s) => s.setCompareBudget);
  const compareResult = useEconStore((s) => s.compareResult);
  const compareLoading = useEconStore((s) => s.compareLoading);
  const runCompare = useEconStore((s) => s.runCompare);
  const [assumptionsOpen, setAssumptionsOpen] = useState(false);
  const addRun = useRunsStore((s) => s.addRun);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    void loadPresets();
  }, [loadPresets]);

  const rows = useMemo(
    () => (compareResult ? [...compareResult.rows].sort((a, b) => b.coverage_pct - a.coverage_pct) : []),
    [compareResult],
  );

  const bestBy = useMemo(() => {
    const m = new Map<string, number>();
    if (rows.length === 0) return m;
    for (const axis of ['coverage_pct', 'throughput_mbps', 'resilience_pct', 'fairness'] as const) {
      m.set(axis, Math.max(...rows.map((r) => r[axis])));
    }
    m.set('cost_usd', Math.min(...rows.map((r) => r.cost_usd)));
    return m;
  }, [rows]);

  const run = async () => {
    setOffline(false);
    await runCompare();
    const res = useEconStore.getState().compareResult;
    if (res === null) {
      setOffline(true);
      return;
    }
    const best = [...res.rows].sort((a, b) => b.coverage_pct - a.coverage_pct)[0];
    addRun({
      id: `compare-${Date.now()}`,
      name: `Preset comparison @ $${compareBudget.toLocaleString('en-US')}`,
      kind: 'compare',
      createdAt: Date.now(),
      seed: null,
      runtimeS: null,
      metricLabel: 'fairness',
      metricValue: best ? Number(best.fairness.toFixed(3)) : null,
      result: res,
    });
  };

  const radarOption = useMemo<EChartsOption | null>(() => {
    if (rows.length === 0) return null;
    const norm = (v: number, axis: (typeof RADAR_AXES)[number]): number => {
      const vals = rows.map((r) =>
        axis === 'coverage' ? r.coverage_pct
          : axis === 'throughput' ? r.throughput_mbps
          : axis === 'resilience' ? r.resilience_pct
          : axis === 'fairness' ? r.fairness
          : -r.cost_usd,
      );
      const max = Math.max(...vals.map((x) => Math.abs(x)), 1e-9);
      return Math.round(((axis === 'cost' ? -v : v) / max) * 100);
    };
    return themed({
      radar: {
        indicator: RADAR_AXES.map((name) => ({ name, max: 100 })),
        axisName: { color: '#8b98a5', fontSize: 9 },
        splitLine: { lineStyle: { color: '#223040' } },
        splitArea: { show: false },
        axisLine: { lineStyle: { color: '#223040' } },
        radius: '62%',
      },
      series: [
        {
          type: 'radar',
          data: rows.slice(0, 5).map((r, i) => ({
            name: r.name,
            value: [
              norm(r.coverage_pct, 'coverage'),
              norm(r.throughput_mbps, 'throughput'),
              norm(r.resilience_pct, 'resilience'),
              norm(r.cost_usd, 'cost'),
              norm(r.fairness, 'fairness'),
            ],
            lineStyle: { width: 1.5, color: ['#10b981', '#22d3ee', '#f59e0b', '#ef4444', '#8b5cf6'][i % 5] },
            itemStyle: { color: ['#10b981', '#22d3ee', '#f59e0b', '#ef4444', '#8b5cf6'][i % 5] },
            areaStyle: { opacity: 0.08 },
          })),
        },
      ],
    });
  }, [rows]);
  const radarChart = useEChart(radarOption, 170);

  const barOption = useMemo<EChartsOption | null>(() => {
    if (rows.length === 0) return null;
    return themed({
      grid: { left: 6, right: 30, top: 8, bottom: 18 },
      xAxis: { type: 'value', show: false, max: (v: { max: number }) => v.max * 1.15 },
      yAxis: {
        type: 'category',
        data: rows.map((r) => r.name),
        axisLabel: { fontSize: 9, width: 70, overflow: 'truncate' },
      },
      series: [
        { type: 'bar', name: 'Coverage %', data: rows.map((r) => Number(r.coverage_pct.toFixed(1))), itemStyle: { color: '#10b981' }, barWidth: 8 },
        { type: 'bar', name: 'Cost $/100', data: rows.map((r) => Number((r.cost_usd / 100).toFixed(1))), itemStyle: { color: '#f59e0b' }, barWidth: 8 },
      ],
      legend: { bottom: 0, left: 'center', data: ['Coverage %', 'Cost $/100'] },
    });
  }, [rows]);
  const barChart = useEChart(barOption, 120);

  return (
    <div className="panel px-3 py-2.5">
      <div className="flex items-center justify-between">
        {micro('Preset comparison — which plan wins?')}
        <span className="num text-[10px] text-faint">{presets.length} presets</span>
      </div>
      <div className="mt-1.5 flex items-center gap-1.5">
        <div className="flex h-7 flex-1 items-center gap-1 rounded border border-line bg-surface2/80 px-2">
          <span className="num text-[11px] text-faint">$</span>
          <input
            type="number"
            min={0}
            value={compareBudget}
            onChange={(e) => setCompareBudget(Number(e.target.value))}
            className="num h-full w-full bg-transparent text-right text-[11px] text-ink outline-none"
          />
        </div>
        <button
          onClick={run}
          disabled={compareLoading}
          className="h-7 whitespace-nowrap rounded border border-emerald/50 bg-emerald/10 px-2.5 text-[10px] uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
        >
          {compareLoading ? 'Comparing…' : 'Run compare'}
        </button>
      </div>
      {offline && (
        <div className="mt-1.5 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Compare endpoint offline · <button onClick={run} className="underline hover:text-ink">retry</button>
        </div>
      )}

      {rows.length > 0 && (
        <div className="mt-2 space-y-2">
          <div className="overflow-x-auto rounded-[8px] border border-line">
            <table className="w-full">
              <thead>
                <tr className="text-left text-[9px] uppercase tracking-[0.1em] text-faint">
                  <th className="px-1.5 py-1 font-medium">Preset</th>
                  <th className="px-1 py-1 text-right font-medium">Cov %</th>
                  <th className="px-1 py-1 text-right font-medium">Mbps</th>
                  <th className="px-1 py-1 text-right font-medium">Res %</th>
                  <th className="px-1 py-1 text-right font-medium">Cost</th>
                  <th className="px-1.5 py-1 text-right font-medium">Fair</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.preset_id} className="border-t border-line/60 text-[11px]">
                    <td className="px-1.5 py-1 text-muted">{r.name}</td>
                    <td className={`num px-1 py-1 text-right ${r.coverage_pct === bestBy.get('coverage_pct') ? 'text-emerald' : 'text-ink'}`}>{r.coverage_pct.toFixed(1)}</td>
                    <td className={`num px-1 py-1 text-right ${r.throughput_mbps === bestBy.get('throughput_mbps') ? 'text-emerald' : 'text-ink'}`}>{Math.round(r.throughput_mbps)}</td>
                    <td className={`num px-1 py-1 text-right ${r.resilience_pct === bestBy.get('resilience_pct') ? 'text-emerald' : 'text-ink'}`}>{r.resilience_pct.toFixed(0)}</td>
                    <td className={`num px-1 py-1 text-right ${r.cost_usd === bestBy.get('cost_usd') ? 'text-emerald' : 'text-ink'}`}>{fmtUsd(r.cost_usd)}</td>
                    <td className={`num px-1.5 py-1 text-right ${r.fairness === bestBy.get('fairness') ? 'text-emerald' : 'text-ink'}`}>{r.fairness.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="rounded-[8px] border border-line px-2 py-1">
            {radarChart.div}
            {barChart.div}
          </div>
          <div>
            <button
              onClick={() => setAssumptionsOpen(!assumptionsOpen)}
              className="text-[10px] uppercase tracking-[0.12em] text-faint hover:text-muted"
            >
              {assumptionsOpen ? '▾' : '▸'} Assumptions
            </button>
            {assumptionsOpen && (
              <ul className="mt-1 space-y-0.5 text-[10px] text-faint">
                {(compareResult?.assumptions ?? [
                  'candidate graph defaults; RF at 5.8 GHz, 40 MHz channels',
                  'costs from hardware catalog street prices (approx)',
                  `budget ${fmtUsd(compareBudget)} per preset; demand basis per preset definition`,
                ]).map((a, i) => (
                  <li key={i}>· {a}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Demand by hour
// ---------------------------------------------------------------------------

const CURVES: { id: DemandCurveKind; label: string }[] = [
  { id: 'business', label: 'Business' },
  { id: 'evening', label: 'Evening' },
  { id: 'weekend', label: 'Weekend' },
  { id: 'tourism', label: 'Tourism' },
];

function DemandSection() {
  const presets = useEconStore((s) => s.presets);
  const activePresetId = useEconStore((s) => s.activePresetId);
  const setActivePreset = useEconStore((s) => s.setActivePreset);
  const demandCurve = useEconStore((s) => s.demandCurve);
  const setDemandCurve = useEconStore((s) => s.setDemandCurve);
  const demand = useEconStore((s) => s.demand);
  const demandLoading = useEconStore((s) => s.demandLoading);
  const loadDemand = useEconStore((s) => s.loadDemand);
  const loadPresets = useEconStore((s) => s.loadPresets);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    void loadPresets();
  }, [loadPresets]);

  useEffect(() => {
    if (activePresetId) void loadDemand().then(() => {
      if (useEconStore.getState().demand === null) setOffline(true);
      else setOffline(false);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activePresetId, demandCurve]);

  const option = useMemo<EChartsOption | null>(() => {
    if (!demand) return null;
    const topClusters = [...(demand.clusters ?? [])]
      .map((c) => ({ c, peak: Math.max(...c.values, 0) }))
      .sort((a, b) => b.peak - a.peak)
      .slice(0, 5)
      .map((x) => x.c);
    return themed({
      grid: { left: 34, right: 10, top: 18, bottom: 24 },
      tooltip: { trigger: 'axis', valueFormatter: (v: unknown) => `${Number(v).toFixed(1)} Mbps` },
      legend: { data: ['Total', ...topClusters.map((c) => c.name ?? c.id)], top: 0 },
      xAxis: { type: 'category', data: demand.hours.map((h) => `${h}:00`), axisLabel: { fontSize: 9 } },
      yAxis: { type: 'value', axisLabel: { fontSize: 9 } },
      series: [
        {
          name: 'Total',
          type: 'line',
          data: demand.total_mbps.map((v) => Number(v.toFixed(2))),
          lineStyle: { color: '#22d3ee', width: 2 },
          itemStyle: { color: '#22d3ee' },
          areaStyle: { color: 'rgba(34,211,238,0.12)' },
          symbol: 'none',
        },
        ...topClusters.map((c, i) => ({
          name: c.name ?? c.id,
          type: 'line' as const,
          data: c.values.map((v) => Number(v.toFixed(2))),
          lineStyle: { width: 1, type: 'dashed' as const, color: ['#10b981', '#f59e0b', '#ef4444', '#8b5cf6', '#94a3b8'][i % 5] },
          itemStyle: { color: ['#10b981', '#f59e0b', '#ef4444', '#8b5cf6', '#94a3b8'][i % 5] },
          symbol: 'none',
        })),
      ],
    });
  }, [demand]);
  const chart = useEChart(option, 160);

  return (
    <div className="panel px-3 py-2.5">
      <div className="flex items-center justify-between">
        {micro('Demand by hour — when is the network busy?')}
        {demand?.basis && (
          <span className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.1em] text-muted">
            basis: {demand.basis}
          </span>
        )}
      </div>
      <div className="mt-1.5 grid grid-cols-2 gap-1.5">
        <select
          value={activePresetId ?? ''}
          onChange={(e) => setActivePreset(e.target.value)}
          className="h-7 w-full rounded border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
        >
          {presets.length === 0 && <option value="">no presets</option>}
          {presets.map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </select>
        <select
          value={demandCurve}
          onChange={(e) => setDemandCurve(e.target.value as DemandCurveKind)}
          className="h-7 w-full rounded border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
        >
          {CURVES.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      </div>
      {option && chart.div}
      {offline && (
        <div className="mt-1.5 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          Demand endpoint offline ·{' '}
          <button onClick={() => void loadDemand()} className="underline hover:text-ink">retry</button>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Completeness
// ---------------------------------------------------------------------------

function CompletenessSection() {
  const completeness = useEconStore((s) => s.completeness);
  const loading = useEconStore((s) => s.completenessLoading);
  const loadCompleteness = useEconStore((s) => s.loadCompleteness);
  const [requested, setRequested] = useState(false);

  const load = async () => {
    setRequested(true);
    await loadCompleteness();
  };

  const c: CompletenessResponse | null = completeness;

  return (
    <div className="panel px-3 py-2.5">
      <div className="flex items-center justify-between">
        {micro('Data completeness — how good is the data')}
        <button
          onClick={load}
          disabled={loading}
          className="rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.12em] text-muted hover:text-ink disabled:opacity-40"
        >
          {loading ? '…' : 'Refresh'}
        </button>
      </div>
      {!requested && !c && !loading && (
        <button
          onClick={load}
          className="mt-2 w-full rounded-[8px] border border-line px-3 py-1.5 text-[10px] uppercase tracking-[0.14em] text-muted hover:text-ink"
        >
          Check completeness
        </button>
      )}
      {requested && !c && !loading && (
        <div className="mt-2 rounded-[8px] border border-line px-2.5 py-1.5 text-[10px] uppercase tracking-[0.14em] text-amber">
          ingest pending · <button onClick={load} className="underline hover:text-ink">retry</button>
        </div>
      )}
      {c && (
        <div className="mt-2 space-y-2">
          <div className="max-h-44 space-y-1 overflow-y-auto">
            {c.neighborhoods.slice(0, 60).map((n) => (
              <div key={n.name}>
                <div className="flex items-center justify-between text-[10px]">
                  <span className="truncate text-muted">{n.name}</span>
                  <span className="num text-faint">
                    {n.buildings.toLocaleString('en-US')} bld · {n.places} pl
                  </span>
                </div>
                <div className="mt-0.5 flex items-center gap-1.5">
                  <div className="h-1 flex-1 rounded-full bg-surface2">
                    <div
                      className={`h-1 rounded-full ${n.measured_pct >= 80 ? 'bg-emerald' : n.measured_pct >= 40 ? 'bg-amber' : 'bg-red'}`}
                      style={{ width: `${Math.min(100, Math.max(2, n.measured_pct))}%` }}
                    />
                  </div>
                  <span className="num w-8 text-right text-[9px] text-faint">{n.measured_pct.toFixed(0)}%</span>
                </div>
              </div>
            ))}
            {c.neighborhoods.length === 0 && (
              <div className="py-1 text-center text-[10px] text-faint">no neighborhoods reported yet</div>
            )}
          </div>
          {(c.unresolved_barrios?.length ?? 0) + (c.unresolved_anchors?.length ?? 0) > 0 && (
            <div>
              {micro('Unresolved')}
              <div className="mt-1 flex flex-wrap gap-1">
                {c.unresolved_barrios?.map((b) => (
                  <span key={`b-${b}`} className="rounded border border-amber/40 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.1em] text-amber">
                    barrio: {b}
                  </span>
                ))}
                {c.unresolved_anchors?.map((a) => (
                  <span key={`a-${a}`} className="rounded border border-amber/40 px-1.5 py-0.5 text-[9px] uppercase tracking-[0.1em] text-amber">
                    anchor: {a}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function EconDock() {
  const mode = useMeshStore((s) => s.mode);
  if (mode !== 'econ') return null;
  return (
    <aside className="absolute right-[352px] top-[60px] z-30 max-h-[calc(100vh-140px)] w-[340px] overflow-y-auto pb-3">
      <div className="space-y-2">
        <OverlaySection />
        <SweepCard />
        <PlanAreaSection />
        <HardwareSection />
        <DeploymentCostsSection />
        <PresetComparisonSection />
        <DemandSection />
        <CompletenessSection />
      </div>
    </aside>
  );
}
