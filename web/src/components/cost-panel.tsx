'use client';

import { useState } from 'react';
import { useMeshStore } from '../state/store';
import { api } from '../lib/api';
import type { CostsSummary } from '../lib/api';

function micro(text: string) {
  return <div className="text-[10px] uppercase tracking-[0.14em] text-faint">{text}</div>;
}

export default function CostPanel() {
  const projectId = useMeshStore((s) => s.projectId);
  const [summary, setSummary] = useState<CostsSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [offline, setOffline] = useState(false);
  const [openNode, setOpenNode] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setOffline(false);
    const res = await api.costsSummary(projectId ?? 'default');
    setLoading(false);
    if (!res) {
      setOffline(true);
      setSummary(null);
      return;
    }
    setSummary(res);
  };

  return (
    <div className="space-y-3">
      {micro('Costs / BOM')}

      {!summary && !offline && (
        <button
          onClick={load}
          disabled={loading}
          className="w-full rounded-[8px] border border-emerald/50 bg-emerald/10 px-3 py-2 text-[11px] font-medium uppercase tracking-[0.14em] text-emerald transition-colors duration-150 hover:bg-emerald/20 disabled:opacity-40"
        >
          {loading ? 'Loading…' : 'Load cost summary'}
        </button>
      )}

      {offline && (
        <div className="rounded-[8px] border border-line px-3 py-2">
          <div className="text-[10px] uppercase tracking-[0.14em] text-amber">Analytics offline — endpoints pending</div>
          <button onClick={load} className="mt-1.5 rounded border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted hover:text-ink">
            Retry
          </button>
        </div>
      )}

      {summary && (
        <>
          <div className="panel !bg-panel/60 px-3 py-2">
            <div className="num flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Project total</span>
              <span className="text-[13px] text-emerald">
                ${summary.project_total_usd.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </span>
            </div>
            <div className="num mt-0.5 flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.14em] text-muted">PYG (est.)</span>
              <span className="text-[13px] text-ink">
                ₲ {summary.project_total_pyg.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </span>
            </div>
            <div className="mt-1 text-[10px] text-faint">Estimates; PYG rate configurable.</div>
          </div>

          <div className="space-y-1">
            {summary.per_node.map((n) => {
              const open = openNode === n.node_id;
              const lines = summary.bom_lines.filter(
                (l) => (l as { node_id?: string }).node_id === n.node_id,
              );
              return (
                <div key={n.node_id} className="rounded-[8px] border border-line">
                  <button
                    onClick={() => setOpenNode(open ? null : n.node_id)}
                    className="flex w-full items-center justify-between px-2.5 py-1.5 text-left"
                  >
                    <span className="truncate text-[11px] text-ink">{n.name}</span>
                    <span className="num ml-2 shrink-0 text-[12px] text-muted">
                      ${n.total_first_year_usd.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                    </span>
                  </button>
                  {open && (
                    <div className="border-t border-line px-2.5 py-1.5">
                      {lines.length === 0 ? (
                        <div className="text-[10px] text-faint">No BOM lines returned for this node.</div>
                      ) : (
                        <table className="w-full text-[10px]">
                          <thead>
                            <tr className="text-[9px] uppercase tracking-[0.14em] text-faint">
                              <th className="text-left font-normal">Line</th>
                              <th className="text-right font-normal">Qty</th>
                              <th className="text-right font-normal">USD</th>
                            </tr>
                          </thead>
                          <tbody>
                            {lines.map((l, i) => (
                              <tr key={i} className="border-t border-line">
                                <td className="py-0.5 pr-1 text-muted">
                                  {[l.category, l.kind, l.description].filter(Boolean).join(' · ')}
                                </td>
                                <td className="num py-0.5 text-right text-faint">{l.qty ?? '—'}</td>
                                <td className="num py-0.5 text-right text-ink">
                                  {l.total_usd != null ? `$${l.total_usd.toFixed(0)}` : '—'}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                      <div className="num mt-1 text-right text-[11px] text-faint">
                        ₲ {n.total_pyg.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
