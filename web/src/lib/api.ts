import type { BuildingInfo } from './types';

async function safeJson<T>(url: string, init?: RequestInit): Promise<T | null> {
  try {
    const res = await fetch(url, init);
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export interface SearchResult {
  id: string;
  name: string;
  type: string;
  lon: number;
  lat: number;
}

export interface MeshProject {
  id: string;
  name: string;
  description?: string;
}

export const api = {
  search: async (q: string): Promise<SearchResult[]> => {
    if (q.trim().length === 0) return [];
    return (await safeJson<SearchResult[]>(`/api/search?q=${encodeURIComponent(q)}`)) ?? [];
  },
  getBuilding: (id: string) =>
    safeJson<BuildingInfo>(`/api/buildings/${encodeURIComponent(id)}`),
  listProjects: () => safeJson<MeshProject[]>('/api/projects'),
  createProject: (name: string, description?: string) =>
    safeJson<MeshProject>('/api/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    }),
};
