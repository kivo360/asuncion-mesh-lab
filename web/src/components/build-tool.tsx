'use client';

import { useMeshStore, NODE_TYPE_LABEL, DEFAULT_PARAMS, type AppMode } from '../state/store';
import type { MeshNodeType } from '../lib/types';

function NodeTypeIcon({ type }: { type: MeshNodeType }) {
  const c = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeLinecap: 'round' as const };
  switch (type) {
    case 'rooftop-relay':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><path d="M4 16h12M10 16v-4" /><path d="M6 10a5 5 0 018 0" /><circle cx="10" cy="11" r="1.4" fill="currentColor" /></svg>;
    case 'tower':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><path d="M7 17L10 3l3 14M7.8 12h4.4M8.6 8h2.8" /></svg>;
    case 'directional':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><circle cx="5" cy="15" r="1.5" fill="currentColor" /><path d="M6.5 13.5L15 5M12 5h3v3" /></svg>;
    case 'omni':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><circle cx="10" cy="10" r="2" fill="currentColor" /><circle cx="10" cy="10" r="5.5" /><circle cx="10" cy="10" r="8" strokeDasharray="2 2.5" /></svg>;
    case 'sector':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><circle cx="5" cy="15" r="1.5" fill="currentColor" /><path d="M5 15L15 5M5 15L17 9" /></svg>;
    case 'wifi-ap':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><circle cx="10" cy="14" r="1.5" fill="currentColor" /><path d="M6 11a5.5 5.5 0 018 0M4 8.5a9 9 0 0112 0" /></svg>;
    case 'lora-gateway':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><rect x="5" y="8" width="10" height="8" rx="1.5" /><path d="M10 8V4M10 4l2.5-1.5" /></svg>;
    case 'internet-gateway':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><circle cx="10" cy="10" r="6.5" /><path d="M3.5 10h13M10 3.5c2.5 2 2.5 11 0 13-2.5-2-2.5-11 0-13z" /></svg>;
    case 'solar-repeater':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><circle cx="10" cy="7" r="3" /><path d="M10 2v1M5 7H4M16 7h-1M6.5 3.5l.7.7M13.5 3.5l-.7.7M8 16h4M10 13v3" /></svg>;
    case 'battery-router':
      return <svg width="18" height="18" viewBox="0 0 20 20" {...c}><rect x="4" y="7" width="12" height="7" rx="1.5" /><path d="M16 9.5v2M9 9l2 2-2 1.5" /></svg>;
    default:
      return null;
  }
}

const TYPE_COLORS: Record<MeshNodeType, string> = {
  'rooftop-relay': 'text-emerald',
  tower: 'text-emerald',
  directional: 'text-emerald',
  omni: 'text-emerald',
  sector: 'text-emerald',
  'wifi-ap': 'text-violet',
  'lora-gateway': 'text-cyan',
  'internet-gateway': 'text-cyan',
  'solar-repeater': 'text-amber',
  'battery-router': 'text-amber',
};

export default function BuildTool() {
  const mode = useMeshStore((s) => s.mode);
  const buildType = useMeshStore((s) => s.buildType);
  const setBuildType = useMeshStore((s) => s.setBuildType);
  if (mode !== ('build' satisfies AppMode)) return null;

  const d = DEFAULT_PARAMS[buildType];

  return (
    <div className="panel absolute bottom-[68px] left-[60px] z-30 w-72 p-3 shadow-[0_8px_24px_rgba(0,0,0,0.35)]">
      <div className="text-[10px] uppercase tracking-[0.14em] text-faint">Node palette</div>
      <div className="mt-2 grid grid-cols-2 gap-1.5">
        {(Object.keys(NODE_TYPE_LABEL) as MeshNodeType[]).map((t) => (
          <button
            key={t}
            onClick={() => setBuildType(t)}
            className={`flex items-center gap-2 rounded-[8px] border px-2 py-1.5 text-left text-[10px] uppercase tracking-[0.14em] transition-colors duration-150 ${
              t === buildType
                ? 'border-emerald/60 bg-emerald/10 text-emerald'
                : 'border-line text-muted hover:border-linebright hover:text-ink'
            }`}
          >
            <span className={t === buildType ? 'text-emerald' : TYPE_COLORS[t]}>
              <NodeTypeIcon type={t} />
            </span>
            <span className="truncate">{NODE_TYPE_LABEL[t]}</span>
          </button>
        ))}
      </div>

      <div className="mt-2.5 rounded-[8px] border border-line bg-surface2/50 px-2.5 py-2">
        <div className="text-[10px] uppercase tracking-[0.14em] text-muted">{NODE_TYPE_LABEL[buildType]} defaults</div>
        <div className="num mt-1 grid grid-cols-2 gap-x-3 text-[11px] text-ink">
          <span>TX {d.txPowerDbm} dBm</span>
          <span>Gain {d.antennaGainDbi} dBi</span>
          <span>{d.frequencyMHz} MHz</span>
          <span>BW {d.channelBandwidthMHz} MHz</span>
          <span>{d.powerWatts} W</span>
          <span>${d.costUsd}</span>
        </div>
      </div>

      <div className="mt-2 text-[11px] text-muted">
        Click the map to place · <span className="text-faint">Import hardware profile available in M3</span>
      </div>
    </div>
  );
}
