'use client';

import { useState } from 'react';

export default function Timeline() {
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState('1');
  const [t, setT] = useState(0);

  const transportBtn =
    'flex h-8 w-8 items-center justify-center rounded-[8px] border border-line text-muted transition-colors duration-150 hover:border-linebright hover:text-ink';

  return (
    <footer className="absolute inset-x-0 bottom-0 z-30 flex h-14 items-center gap-3 border-t border-line bg-surface/90 px-3 backdrop-blur-sm">
      <div className="flex items-center gap-1.5">
        <button className={transportBtn} title="Step back" onClick={() => setT((v) => Math.max(0, v - 1))}>
          <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M14 4L7 10l7 6M6 4v12" /></svg>
        </button>
        <button
          className={`${transportBtn} ${playing ? 'text-emerald border-emerald/40' : ''}`}
          title={playing ? 'Pause' : 'Play'}
          onClick={() => setPlaying((p) => !p)}
        >
          {playing ? (
            <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M7 4v12M13 4v12" /></svg>
          ) : (
            <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round"><path d="M6 4l10 6-10 6z" /></svg>
          )}
        </button>
        <button className={transportBtn} title="Step forward" onClick={() => setT((v) => v + 1)}>
          <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M6 4l7 6-7 6M14 4v12" /></svg>
        </button>
      </div>

      <input
        type="range"
        min={0}
        max={100}
        step={1}
        value={t}
        onChange={(e) => setT(Number(e.target.value))}
        disabled
        title="Run a simulation to enable playback"
        className="mesh-range flex-1 opacity-40"
      />
      <span className="text-[10px] uppercase tracking-[0.14em] text-faint">
        Run a simulation to enable playback
      </span>

      <span className="num w-16 text-right text-[12px] text-ink">T+{String(t).padStart(3, '0')}s</span>

      <select
        value={speed}
        onChange={(e) => setSpeed(e.target.value)}
        className="h-8 rounded-[8px] border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
      >
        <option value="0.5">0.5×</option>
        <option value="1">1×</option>
        <option value="4">4×</option>
      </select>

      <div className="flex items-center gap-1.5 rounded-[8px] border border-line bg-surface2/70 px-2 py-1">
        <span className="h-1.5 w-1.5 rounded-full bg-cyan" />
        <span className="text-[10px] uppercase tracking-[0.14em] text-muted">Baseline scenario</span>
      </div>
    </footer>
  );
}
