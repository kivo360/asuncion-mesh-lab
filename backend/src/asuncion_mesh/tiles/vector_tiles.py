"""Vector tile generation via tippecanoe for Asunción Mesh Lab.

`--which buildings` pipes a single GeoJSONL file into one tippecanoe run.
`--which context` runs one tippecanoe per layer (roads/water/boundaries) into
temporary .mbtiles files (each with `-l <name>` for a distinct layer), then
merges the tile rows into config.CONTEXT_MBTILES via sqlite3 ATTACH — robust
without named-layer/stdin tricks.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from asuncion_mesh import config

PROCESSED_ROOT = config.PROCESSED_ROOT

CONTEXT_INPUTS = {
    "roads": PROCESSED_ROOT / "roads.geojsonl",
    "water": PROCESSED_ROOT / "water.geojsonl",
    "boundaries": PROCESSED_ROOT / "boundaries.geojsonl",
}

COMMON_FLAGS = [
    "--minimum-zoom=10",
    "--maximum-zoom=15",
    "--coalesce-densest-as-needed",
    "--extend-zooms-if-still-dropping",
    "--drop-densest-as-needed",
    "--force-feature-limit",
    # uncompressed MVT bodies: context merge blob-concats overlapping tiles,
    # which is only valid MVT for plain (non-gzip) bodies
    "--no-tile-compression",
]


def run_tippecanoe(output: Path, input_path: Path, layer: str, name: str | None = None) -> None:
    """Run tippecanoe once, reading the GeoJSONL file directly.

    Chose file-path input over stdin/fifo: tippecanoe 2.79 on this machine
    does not accept '-' as a stdin alias (fails with "-: No such file or
    directory"), and geojsonl reads directly without temp copies or RAM
    buffering. Explicit --name keeps local paths out of served metadata.
    """
    output.unlink(missing_ok=True)
    cmd = [
        "tippecanoe",
        *COMMON_FLAGS,
        f"--layer={layer}",
        f"--name={name or layer}",
        "--output=" + str(output),
        str(input_path),
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"tippecanoe failed ({result.returncode}): {result.stderr[-2000:]}")
    conn = sqlite3.connect(f"file:{output}?mode=ro", uri=True)
    try:
        tile_count = conn.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
    finally:
        conn.close()
    if tile_count == 0:
        raise RuntimeError(f"tippecanoe produced 0 tiles for {input_path} (empty or invalid input?)")


def merge_mbtiles(parts: dict[str, Path], output: Path) -> None:
    """Merge per-layer temp mbtiles into one output mbtiles.

    Tiles sharing a (z, x, y) across layers are combined by BLOB
    concatenation — concatenating single-layer MVT bodies yields a valid
    multi-layer MVT body. Metadata (vector_layers json, zooms, bounds) is
    merged explicitly rather than last-write-wins.
    """
    output.unlink(missing_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(output)
    try:
        conn.executescript(
            """
            CREATE TABLE metadata (name, value);
            CREATE TABLE tiles (zoom_level, tile_column, tile_row, tile_data);
            CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row);
            """
        )
        min_zoom: int | None = None
        max_zoom: int | None = None
        bounds = None  # (lon_min, lat_min, lon_max, lat_max)
        vector_layers: list[dict] = []
        for part in parts.values():
            conn.execute("ATTACH DATABASE ? AS part", (str(part),))
            conn.execute(
                """
                INSERT INTO tiles (zoom_level, tile_column, tile_row, tile_data)
                SELECT zoom_level, tile_column, tile_row, tile_data FROM part.tiles
                WHERE true
                ON CONFLICT(zoom_level, tile_column, tile_row)
                DO UPDATE SET tile_data = CAST(
                    CAST(tiles.tile_data AS BLOB) || CAST(excluded.tile_data AS BLOB)
                    AS BLOB
                )
                """
            )
            part_meta = dict(conn.execute("SELECT name, value FROM part.metadata"))
            if "minzoom" in part_meta:
                min_zoom = (
                    int(part_meta["minzoom"])
                    if min_zoom is None
                    else min(min_zoom, int(part_meta["minzoom"]))
                )
            if "maxzoom" in part_meta:
                max_zoom = (
                    int(part_meta["maxzoom"])
                    if max_zoom is None
                    else max(max_zoom, int(part_meta["maxzoom"]))
                )
            if "bounds" in part_meta:
                b = tuple(float(v) for v in part_meta["bounds"].split(","))
                bounds = b if bounds is None else (
                    min(bounds[0], b[0]),
                    min(bounds[1], b[1]),
                    max(bounds[2], b[2]),
                    max(bounds[3], b[3]),
                )
            if "json" in part_meta:
                vector_layers.extend(json.loads(part_meta["json"])["vector_layers"])
            conn.commit()
            conn.execute("DETACH DATABASE part")

        conn.execute("INSERT INTO metadata (name, value) VALUES ('name', ?)", (output.stem,))
        conn.execute("INSERT INTO metadata (name, value) VALUES ('format', 'pbf')")
        conn.execute("INSERT INTO metadata (name, value) VALUES ('type', 'overlay')")
        if min_zoom is not None:
            conn.execute("INSERT INTO metadata (name, value) VALUES ('minzoom', ?)", (str(min_zoom),))
        if max_zoom is not None:
            conn.execute("INSERT INTO metadata (name, value) VALUES ('maxzoom', ?)", (str(max_zoom),))
        if bounds is not None:
            conn.execute(
                "INSERT INTO metadata (name, value) VALUES ('bounds', ?)",
                (",".join(f"{v:.7f}" for v in bounds),),
            )
        if vector_layers:
            conn.execute(
                "INSERT INTO metadata (name, value) VALUES ('json', ?)",
                (json.dumps({"vector_layers": vector_layers}),),
            )
        conn.commit()
    finally:
        conn.close()


def verify_mbtiles(path: Path) -> dict:
    """Open an mbtiles file and assert minimal metadata; return stats."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        meta = dict(conn.execute("SELECT name, value FROM metadata"))
        tile_count = conn.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
    finally:
        conn.close()
    for key in ("name", "format"):
        if key not in meta:
            raise RuntimeError(f"{path}: missing metadata key '{key}'")
    if "minzoom" not in meta or "maxzoom" not in meta:
        raise RuntimeError(f"{path}: missing minzoom/maxzoom metadata")
    return {
        "name": meta["name"],
        "format": meta["format"],
        "minzoom": int(meta["minzoom"]),
        "maxzoom": int(meta["maxzoom"]),
        "tiles": tile_count,
        "bytes": path.stat().st_size,
    }


def build_buildings(input_path: Path, output: Path) -> dict:
    run_tippecanoe(output, input_path, "buildings", name="buildings_city")
    return verify_mbtiles(output)


def build_context(output: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="context-tiles-") as tmp:
        parts: dict[str, Path] = {}
        for layer, input_path in CONTEXT_INPUTS.items():
            if not input_path.exists():
                raise FileNotFoundError(f"missing context input {input_path}")
            part = Path(tmp) / f"{layer}.mbtiles"
            run_tippecanoe(part, input_path, layer)
            parts[layer] = part
        merge_mbtiles(parts, output)
    return verify_mbtiles(output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="asuncion_mesh.tiles.vector_tiles", description=__doc__
    )
    parser.add_argument("--which", required=True, choices=["buildings", "context"])
    parser.add_argument("--input", type=Path, help="buildings only: GeoJSONL path override")
    parser.add_argument("--out", type=Path, help="output mbtiles path override")
    args = parser.parse_args(argv)

    if shutil.which("tippecanoe") is None:
        print("tippecanoe binary not found on PATH", file=sys.stderr)
        return 2

    output = args.out or (
        config.BUILDINGS_MBTILES if args.which == "buildings" else config.CONTEXT_MBTILES
    )
    if args.which == "buildings":
        input_path = args.input or (PROCESSED_ROOT / "buildings_city.geojsonl")
        if not input_path.exists():
            print(f"missing input {input_path}", file=sys.stderr)
            return 2
        stats = build_buildings(input_path, output)
    else:
        stats = build_context(output)
    print(json.dumps({"output": str(output), **stats}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
