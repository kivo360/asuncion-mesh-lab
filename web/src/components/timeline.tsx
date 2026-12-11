'use client';

import { useEffect } from 'react';
import { useMeshStore } from '../state/store';

export default function Timeline() {
  const simResult = useMeshStore((s) => s.simResult);
  const blackoutResult = useMeshStore((s) => s.blackoutResult);
  const playbackKind = useMeshStore((s) => s.playbackKind);
  const playing = useMeshStore((s) => s.simPlaying);
  const setPlaying = useMeshStore((s) => s.setSimPlaying);
  const speed = useMeshStore((s) => s.simSpeed);
  const setSpeed = useMeshStore((s) => s.setSimSpeed);
  const index = useMeshStore((s) => (playbackKind === 'blackout' ? s.blackIndex : s.simTimeIndex));
  const setIndex = useMeshStore((s) => (playbackKind === 'blackout' ? s.setBlackIndex : s.setSimTimeIndex));

  const seriesLength =
    playbackKind === 'traffic'
      ? simResult?.time_series.length ?? 0
      : playbackKind === 'blackout'
        ? blackoutResult?.availability.length ?? 0
        : 0;
  const maxIndex = Math.max(0, seriesLength - 1);
  const hasResult = seriesLength > 0;

  // playback ticker
  useEffect(() => {
    if (!playing || !hasResult) return;
    const interval = setInterval(() => {
      const s = useMeshStore.getState();
      const cur = s.playbackKind === 'blackout' ? s.blackIndex : s.simTimeIndex;
      const len =
        s.playbackKind === 'blackout'
          ? s.blackoutResult?.availability.length ?? 0
          : s.simResult?.time_series.length ?? 0;
      const next = cur + 1;
      if (next >= len) {
        if (s.playbackKind === 'blackout') s.setBlackIndex(len - 1);
        else s.setSimTimeIndex(len - 1);
        s.setSimPlaying(false);
      } else {
        if (s.playbackKind === 'blackout') s.setBlackIndex(next);
        else s.setSimTimeIndex(next);
      }
    }, 400 / speed);
    return () => clearInterval(interval);
  }, [playing, hasResult, speed]);

  const clamp = (v: number) => Math.max(0, Math.min(maxIndex, v));

  const label =
    playbackKind === 'blackout'
      ? `H+${String(blackoutResult?.availability[Math.min(index, maxIndex)]?.hour ?? index).padStart(3, '0')}h`
      : `T+${String(simResult?.time_series[Math.min(index, maxIndex)]?.t_s ?? index).padStart(3, '0')}s`;

  const transportBtn =
    'flex h-8 w-8 items-center justify-center rounded-[8px] border border-line text-muted transition-colors duration-150 hover:border-linebright hover:text-ink';

  return (
    <footer className="absolute inset-x-0 bottom-0 z-30 flex h-14 items-center gap-3 border-t border-line bg-surface/90 px-3 backdrop-blur-sm">
      <div className="flex items-center gap-1.5">
        <button className={transportBtn} title="Step back" onClick={() => setIndex(clamp(index - 1))} disabled={!hasResult}>
          <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M14 4L7 10l7 6M6 4v12" /></svg>
        </button>
        <button
          className={`${transportBtn} ${playing ? 'text-emerald border-emerald/40' : ''}`}
          title={playing ? 'Pause' : 'Play'}
          onClick={() => setPlaying(!playing)}
          disabled={!hasResult}
        >
          {playing ? (
            <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M7 4v12M13 4v12" /></svg>
          ) : (
            <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round"><path d="M6 4l10 6-10 6z" /></svg>
          )}
        </button>
        <button className={transportBtn} title="Step forward" onClick={() => setIndex(clamp(index + 1))} disabled={!hasResult}>
          <svg width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"><path d="M6 4l7 6-7 6M14 4v12" /></svg>
        </button>
      </div>

      <input
        type="range"
        min={0}
        max={maxIndex}
        step={1}
        value={Math.min(index, maxIndex)}
        onChange={(e) => setIndex(Number(e.target.value))}
        disabled={!hasResult}
        title={hasResult ? 'Scrub simulation' : 'Run a simulation to enable playback'}
        className={`mesh-range flex-1 ${hasResult ? '' : 'opacity-40'}`}
      />
      {!hasResult && (
        <span className="text-[10px] uppercase tracking-[0.14em] text-faint">
          Run a simulation to enable playback
        </span>
      )}
      {hasResult && (
        <div className="flex items-center gap-1.5 rounded-[8px] border border-line bg-surface2/70 px-2 py-1">
          <span className={`h-1.5 w-1.5 rounded-full ${playbackKind === 'blackout' ? 'bg-amber' : 'bg-cyan'}`} />
          <span className="text-[10px] uppercase tracking-[0.14em] text-muted">
            {playbackKind === 'blackout' ? 'Blackout replay' : 'Traffic replay'}
          </span>
        </div>
      )}

      <span className="num w-16 text-right text-[12px] text-ink">{label}</span>

      <select
        value={String(speed)}
        onChange={(e) => setSpeed(Number(e.target.value))}
        className="h-8 rounded-[8px] border border-line bg-surface2/80 px-1.5 text-[11px] text-ink outline-none"
      >
        <option value="0.5">0.5×</option>
        <option value="1">1×</option>
        <option value="4">4×</option>
        <option value="8">8×</option>
      </select>
    </footer>
  );
}
