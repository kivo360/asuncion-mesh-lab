'use client';

import { useState } from 'react';
import { MODES, useMeshStore, type AppMode } from '../state/store';

function ModeIcon({ icon }: { icon: string }) {
  const common = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  switch (icon) {
    case 'explore':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><circle cx="10" cy="10" r="7.5" /><path d="M13.5 6.5l-2.2 5-5 2.2 2.2-5z" /></svg>;
    case 'build':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><circle cx="10" cy="13" r="3" /><path d="M10 10V4M10 4h4M10 7h3" /></svg>;
    case 'link':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><circle cx="5" cy="15" r="2" /><circle cx="15" cy="5" r="2" /><path d="M6.5 13.5L13.5 6.5" strokeDasharray="2.5 2" /></svg>;
    case 'optimize':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><path d="M3 6h14M3 10h14M3 14h14" /><circle cx="7" cy="6" r="1.6" fill="currentColor" /><circle cx="13" cy="10" r="1.6" fill="currentColor" /><circle cx="6" cy="14" r="1.6" fill="currentColor" /></svg>;
    case 'traffic':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><path d="M2 10c1.5 0 1.5-4 3-4s1.5 8 3 8 1.5-8 3-8 1.5 4 3 4 1.5 0 1.5 0 1.5 0 2.5 0" /></svg>;
    case 'blackout':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><rect x="4" y="6" width="13" height="9" rx="1.5" /><path d="M17 9v3" /><path d="M8 8.5l2 2.5-2 1.5" /></svg>;
    case 'compare':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><path d="M10 2v16" /><rect x="3" y="4" width="5.5" height="12" rx="1" /><rect x="11.5" y="7" width="5.5" height="9" rx="1" /></svg>;
    case 'export':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><path d="M10 3v8M10 11l-3-3M10 11l3-3" /><path d="M4 12v3a1.5 1.5 0 001.5 1.5h9A1.5 1.5 0 0016 15v-3" /></svg>;
    case 'econ':
      return <svg width="20" height="20" viewBox="0 0 20 20" {...common}><circle cx="10" cy="10" r="7.5" /><path d="M7.5 7.5h5M7.5 10h5M8.5 7.5c0 4 3 4 3 5.5M11.5 7.5c0 4-3 4-3 5.5M7.5 12.5h5" /></svg>;
    default:
      return null;
  }
}

export default function ModeRail() {
  const mode = useMeshStore((s) => s.mode);
  const setMode = useMeshStore((s) => s.setMode);
  const [hovered, setHovered] = useState<AppMode | null>(null);

  return (
    <div className="absolute left-0 top-12 bottom-14 z-30 flex w-12 flex-col items-center gap-1 border-r border-line bg-surface/90 py-2 backdrop-blur-sm">
      {MODES.map((m) => {
        const active = m.id === mode;
        return (
          <div key={m.id} className="relative">
            <button
              onClick={() => setMode(m.id)}
              aria-label={m.label}
              aria-pressed={active}
              onMouseEnter={() => setHovered(m.id)}
              onMouseLeave={() => setHovered(null)}
              className={`flex h-9 w-9 items-center justify-center rounded-[8px] transition-colors duration-150 ${
                active ? 'bg-surface2 text-emerald' : 'text-muted hover:bg-surface2/60 hover:text-ink'
              }`}
            >
              {active && <span className="absolute left-0 top-1 bottom-1 w-[2px] rounded-full bg-emerald" />}
              <ModeIcon icon={m.icon} />
            </button>
            {hovered === m.id && (
              <div className="panel absolute left-11 top-1 z-40 w-44 px-2.5 py-2 shadow-[0_8px_24px_rgba(0,0,0,0.35)]">
                <div className="text-[10px] uppercase tracking-[0.14em] text-ink">{m.label}</div>
                <div className="mt-0.5 text-[11px] text-muted">{m.description}</div>
              </div>
            )}
          </div>
        );
      })}
      <div className="mt-auto">
        <button
          className="flex h-9 w-9 items-center justify-center rounded-[8px] text-faint transition-colors duration-150 hover:text-muted"
          title="Settings"
          onClick={() => {}}
        >
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
            <circle cx="10" cy="10" r="2.5" />
            <path d="M10 3v2M10 15v2M3 10h2M15 10h2M5.2 5.2l1.4 1.4M13.4 13.4l1.4 1.4M14.8 5.2l-1.4 1.4M6.6 13.4l-1.4 1.4" />
          </svg>
        </button>
      </div>
    </div>
  );
}
