'use client';

import { useEffect, useRef, useState } from 'react';
import { useMeshStore, MODES } from '../state/store';
import { api, type SearchResult } from '../lib/api';
import { formatUsd } from '../lib/types';
import { useUiStore } from '../state/ui-store';

export default function Topbar() {
  const mode = useMeshStore((s) => s.mode);
  const nodes = useMeshStore((s) => s.nodes);
  const linkPair = useMeshStore((s) => s.linkPair);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const requestFlyTo = useMeshStore((s) => s.requestFlyTo);
  const guideOpen = useUiStore((s) => s.guideOpen);
  const setGuideOpen = useUiStore((s) => s.setGuideOpen);

  useEffect(() => {
    clearTimeout(debounceRef.current);
    if (query.trim().length === 0) {
      setResults([]);
      setOpen(false);
      return;
    }
    debounceRef.current = setTimeout(async () => {
      const r = await api.search(query);
      setResults(r);
      setOpen(true);
    }, 300);
  }, [query]);

  const goTo = (r: SearchResult) => {
    requestFlyTo({ name: 'search', lon: r.lon, lat: r.lat, zoom: 16.5, pitch: 55, bearing: -15 });
    setOpen(false);
    setQuery(r.name);
  };

  const totalCost = nodes.reduce((sum, n) => sum + n.params.costUsd, 0);
  const linkCount = linkPair[0] !== null && linkPair[1] !== null ? 1 : 0;
  const modeMeta = MODES.find((m) => m.id === mode);

  return (
    <header className="absolute inset-x-0 top-0 z-30 flex h-12 items-center gap-3 border-b border-line bg-surface/90 px-3 backdrop-blur-sm">
      <div className="flex items-center gap-2">
        <div className="topo-texture h-5 w-5 rounded-[5px] border border-linebright" />
        <span className="text-[11px] font-semibold uppercase tracking-[0.18em] text-ink">
          Asunción Mesh Lab
        </span>
      </div>

      <div className="relative mx-auto w-72">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && results.length > 0) goTo(results[0]);
            if (e.key === 'Escape') setOpen(false);
          }}
          placeholder="Search places, buildings, nodes…"
          className="h-8 w-full rounded-[8px] border border-line bg-surface2/80 px-3 text-[12px] text-ink placeholder:text-faint outline-none transition-colors duration-150 focus:border-linebright"
        />
        {open && (
          <div className="panel absolute left-0 right-0 top-9 z-40 max-h-64 overflow-auto py-1 shadow-[0_8px_24px_rgba(0,0,0,0.35)]">
            {results.length === 0 ? (
              <div className="px-3 py-2 text-[11px] text-faint">No results</div>
            ) : (
              results.map((r) => (
                <button
                  key={r.id}
                  onMouseDown={() => goTo(r)}
                  className="flex w-full items-center justify-between px-3 py-1.5 text-left text-[12px] text-ink transition-colors duration-150 hover:bg-surface2"
                >
                  <span className="truncate">{r.name}</span>
                  <span className="ml-2 shrink-0 rounded border border-line px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-muted">
                    {r.type}
                  </span>
                </button>
              ))
            )}
          </div>
        )}
      </div>

      <div className="flex items-center gap-2">
        <StatChip label="Nodes" value={String(nodes.length)} />
        <StatChip label="Links" value={String(linkCount)} />
        <StatChip label="Est. Cost" value={formatUsd(totalCost)} />
        <div className="ml-1 h-5 w-px bg-line" />
        <div className="w-24 text-right text-[10px] uppercase tracking-[0.14em] text-emerald">
          {modeMeta?.label ?? mode}
        </div>
        <button
          onClick={() => setGuideOpen(!guideOpen)}
          title="Guide (? key)"
          aria-pressed={guideOpen}
          className="ml-1 rounded-[8px] border border-line px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-muted transition-colors duration-150 hover:border-linebright hover:text-ink"
        >
          Guide
        </button>
      </div>
    </header>
  );
}

function StatChip({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center gap-1.5 rounded-[8px] border border-line bg-surface2/70 px-2 py-1">
      <span className="text-[9px] uppercase tracking-[0.14em] text-faint">{label}</span>
      <span className="num text-[12px] font-medium text-ink">{value}</span>
    </div>
  );
}
