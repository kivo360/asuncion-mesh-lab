"""INE 2022 census cartography (GeoJSON RARs) download, extraction, parsing.

Usage:
    uv run python -m asuncion_mesh.ingest.ine_boundaries --fetch
    uv run python -m asuncion_mesh.ingest.ine_boundaries --parse

Source (HTTP 206 verified 2026-12):
    https://www.ine.gov.py/microdatos/register/CARTOGRAFIA%20CENSAL%202022/
    CARTOGRAFIA%20CENSAL_GeoJSON/{00%20ASUNCION,11%20CENTRAL}.rar
License: free/public official (INE Paraguay).

Outputs:
    data/processed/ine_boundaries.geojsonl  (name, admin_level, department, source)
    data/processed/neighborhoods.geojsonl   (15 priority neighborhoods, resolved)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

from asuncion_mesh.config import INE_DIR, PROCESSED_ROOT
from asuncion_mesh.geo.names import names_match
from asuncion_mesh.ingest.common import (
    DiskGuard,
    ManifestStore,
    ResumableDownloader,
    log,
    sha256_file,
)

BASE_URL = (
    "https://www.ine.gov.py/microdatos/register/CARTOGRAFIA%20CENSAL%202022/"
    "CARTOGRAFIA%20CENSAL_GeoJSON"
)
RAR_FILES = ["00%20ASUNCION.rar", "11%20CENTRAL.rar"]
DEPARTMENTS = {"00 ASUNCION": "Asunción", "11 CENTRAL": "Central"}

# 14 metro municipalities that must appear in the INE district layer.
METRO_MUNICIPALITIES = [
    "Asunción", "Luque", "Mariano Roque Alonso", "Limpio", "Fernando de la Mora",
    "San Lorenzo", "Lambaré", "Villa Elisa", "Ñemby", "Capiatá", "Areguá",
    "Ypacaraí", "San Bernardino", "Villeta",
]

# 15 priority neighborhoods (tier-1 planning focus).
PRIORITY_NEIGHBORHOODS = [
    "Villa Morra", "Las Lomas/Carmelitas", "Manorá", "Ycuá Satí", "Recoleta",
    "Mburucuyá", "Las Mercedes", "Los Laureles", "San Cristóbal", "Herrera",
    "Mariscal López", "Santísima Trinidad", "Madame Lynch",
    "Fernando de la Mora Norte", "Luque CIT",
]


def fetch() -> list[Path]:
    DiskGuard().check()
    INE_DIR.mkdir(parents=True, exist_ok=True)
    downloader = ResumableDownloader(attempts=4)
    paths = []
    for name in RAR_FILES:
        dest = INE_DIR / name.replace("%20", "_")
        if dest.exists():
            log(f"cached: {dest}")
            paths.append(dest)
            continue
        downloader.download(f"{BASE_URL}/{name}", dest)
        paths.append(dest)
    return paths


def extract(rars: list[Path]) -> list[Path]:
    """Extract each RAR into INE_DIR/<stem>/ using bsdtar, falling back to 7zz."""
    out_dirs = []
    for rar in rars:
        out_dir = INE_DIR / rar.stem
        out_dir.mkdir(exist_ok=True)
        if not any(out_dir.iterdir()):
            tool = _extract_with(rar, out_dir)
            log(f"extracted {rar.name} via {tool} -> {out_dir}")
        out_dirs.append(out_dir)
    return out_dirs


def _extract_with(rar: Path, out_dir: Path) -> str:
    if shutil.which("bsdtar"):
        proc = subprocess.run(
            ["bsdtar", "-xf", str(rar), "-C", str(out_dir)],
            capture_output=True, text=True,
        )
        if proc.returncode == 0:
            return "bsdtar"
        log(f"bsdtar failed: {proc.stderr.strip()[:300]}")
    if not shutil.which("7zz"):
        subprocess.run(["brew", "install", "sevenzip"], check=False)
    if shutil.which("7zz"):
        proc = subprocess.run(
            ["7zz", "x", "-y", f"-o{out_dir}", str(rar)],
            capture_output=True, text=True,
        )
        if proc.returncode == 0:
            return "7zz"
        raise RuntimeError(f"7zz failed: {proc.stderr.strip()[:300]}")
    raise RuntimeError("no RAR extractor available (bsdtar and 7zz both failed/absent)")


def iter_geojson_files(dirs: list[Path]) -> list[Path]:
    return sorted(p for d in dirs for p in d.rglob("*") if p.suffix.lower() == ".json" or p.suffix.lower() == ".geojson")


# INE file-name stem -> admin_level. Verified structure 2026-12:
#   Distrito(s)_<Dept>.geojson        districts (DPTO/DISTRITO/DIST_DESC_)
#   Barrios Localidades_<Dept>.json   barrios/localidades (BARLO_DESC)
#   Manzanas_<Dept>.geojson           census blocks (too fine — skipped)
#   Ciudades_*, Via*_*                city points / road lines (skipped)
FILE_LEVELS = {
    "distrito": "district",
    "distritos": "district",
    "barrios localidades": "barrio",
    "barrios_localidades": "barrio",
}
SKIP_STEMS_PREFIXES = ("manzanas", "ciudades", "vi", "departamento")


def parse(out_path: Path) -> dict:
    """Walk extracted GeoJSON, normalize features, write ine_boundaries.geojsonl."""
    dirs = extract(fetch())
    files = iter_geojson_files(dirs)
    if not files:
        raise RuntimeError(f"no GeoJSON found under {INE_DIR}: {[str(d) for d in dirs]}")
    used = [f for f in files if not f.stem.lower().startswith(SKIP_STEMS_PREFIXES)]
    log(f"geojson files: {[f.name for f in files]}; parsed: {[f.name for f in used]}")

    count = 0
    seen_names: set[tuple[str, str, str]] = set()
    with open(out_path, "w") as handle:
        for path in used:
            level = None
            stem_lower = path.stem.lower()
            for stem, want in FILE_LEVELS.items():
                if stem_lower.startswith(stem):
                    level = want
                    break
            if level is None:
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                log(f"skip {path.name}: {exc}")
                continue
            department = DEPARTMENTS.get(path.parts[-2], "")
            for feature in data.get("features", []):
                props = feature.get("properties", {}) or {}
                geom = feature.get("geometry")
                if not geom or not geom.get("coordinates"):
                    continue
                name_key = "DIST_DESC_" if level == "district" else "BARLO_DESC"
                name = props.get(name_key)
                if not name or not str(name).strip():
                    continue
                name = str(name).strip()
                district = str(props.get("DIST_DESC_", "")).strip()
                key = (level, district, name)
                if key in seen_names:
                    continue
                seen_names.add(key)
                record = {
                    "type": "Feature",
                    "geometry": geom,
                    "properties": {
                        "name": name,
                        "admin_level": level,
                        "department": department,
                        "source": "INE 2022",
                        "provenance": "real",
                        "ine_file": path.name,
                    },
                }
                handle.write(json.dumps(record) + "\n")
                count += 1
    log(f"ine_boundaries.geojsonl: {count} features")
    return {"files": [f.name for f in files], "count": count}


def check_municipalities(out_path: Path) -> list[str]:
    present = set()
    with open(out_path) as handle:
        for line in handle:
            props = json.loads(line)["properties"]
            if props.get("admin_level") == "district":
                present.add(props["name"])
    missing = [m for m in METRO_MUNICIPALITIES if not any(names_match(m, p) for p in present)]
    log(f"metro municipality check: {len(METRO_MUNICIPALITIES) - len(missing)}/14 present, missing={missing}")
    return missing


def resolve_priority_neighborhoods(ine_path: Path, out_path: Path) -> dict:
    """Match the 15 priority neighborhoods against INE layers + existing OSM
    boundaries.geojsonl; write resolved features to neighborhoods.geojsonl."""
    candidates: list[tuple[dict, str]] = []  # (feature, source)
    for path, source in ((ine_path, "INE 2022"), (PROCESSED_ROOT / "boundaries.geojsonl", "OSM")):
        if not path.exists():
            continue
        with open(path) as handle:
            for line in handle:
                feature = json.loads(line)
                props = feature.get("properties", {})
                level = props.get("admin_level") or props.get("kind")
                # priority neighborhoods are barrio-level: never match districts
                if props.get("admin_level") == "neighborhood":
                    pass
                elif level in ("district", "city", "municipality", "zone") or (
                    isinstance(level, int) and level <= 8
                ):
                    continue
                candidates.append((feature, source))
    resolved, unresolved = {}, []
    for target in PRIORITY_NEIGHBORHOODS:
        aliases = [target] + target.split("/")
        best = None
        for feature, source in candidates:
            name = feature.get("properties", {}).get("name")
            if not name:
                continue
            for alias in aliases:
                if names_match(alias, name):
                    score = 2 if alias == target else 1
                    if best is None or score > best[0]:
                        best = (score, feature, source, name)
                    break
        if best:
            _, feature, source, matched_name = best
            out_feature = {
                "type": "Feature",
                "geometry": feature["geometry"],
                "properties": {
                    "name": target,
                    "matched_name": matched_name,
                    "admin_level": "neighborhood",
                    "source": source,
                    "provenance": "real",
                },
            }
            resolved[target] = out_feature
        else:
            unresolved.append(target)
    with open(out_path, "w") as handle:
        for target in PRIORITY_NEIGHBORHOODS:
            if target in resolved:
                handle.write(json.dumps(resolved[target]) + "\n")
    log(f"neighborhoods.geojsonl: {len(resolved)} resolved, unresolved={unresolved}")
    return {"resolved": sorted(resolved), "unresolved": unresolved}


def run() -> dict:
    started = time.time()
    ine_path = PROCESSED_ROOT / "ine_boundaries.geojsonl"
    parse_result = parse(ine_path)
    missing = check_municipalities(ine_path)
    neighborhoods = resolve_priority_neighborhoods(
        ine_path, PROCESSED_ROOT / "neighborhoods.geojsonl"
    )
    manifest = ManifestStore()
    manifest.update(
        "ine_boundaries",
        source_url=BASE_URL,
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(ine_path),
        bytes=ine_path.stat().st_size,
        featurecount=parse_result["count"],
        license="INE Paraguay — free/public official",
        neighborhoods_unresolved=neighborhoods["unresolved"],
        missing_municipalities=missing,
        status="ok",
    )
    nb_path = PROCESSED_ROOT / "neighborhoods.geojsonl"
    manifest.update(
        "neighborhoods",
        source="INE 2022 + OSM boundaries resolved",
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(nb_path),
        bytes=nb_path.stat().st_size,
        featurecount=len(neighborhoods["resolved"]),
        license="derived",
        status="ok",
    )
    result = {
        "files": parse_result["files"],
        "ine_features": parse_result["count"],
        "missing_municipalities": missing,
        "neighborhoods_resolved": neighborhoods["resolved"],
        "neighborhoods_unresolved": neighborhoods["unresolved"],
        "duration_s": round(time.time() - started, 1),
    }
    log(f"ine_boundaries done: {result}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="INE 2022 cartography ingest")
    parser.add_argument("--fetch", action="store_true", help="download + extract RARs")
    parser.add_argument("--parse", action="store_true", help="parse into geojsonl + resolve")
    args = parser.parse_args()
    if args.fetch and not args.parse:
        fetch()
    elif args.parse:
        run()
    else:
        run()


if __name__ == "__main__":
    main()
