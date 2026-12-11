#!/bin/bash
# Boot backend + web for local verification
cd "$(dirname "$0")/.."
(cd backend && uv run uvicorn asuncion_mesh.main:app --port 8000 > /tmp/mesh-api.log 2>&1 &) 
(cd web && bun run dev > /tmp/mesh-web.log 2>&1 &)
sleep 6
curl -s http://127.0.0.1:8000/api/health || tail -5 /tmp/mesh-api.log
