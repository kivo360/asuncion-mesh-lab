"""Overture places ingestion (region bbox), tech-ecosystem classification, and
commercial anchor geocoding.

Usage:
    uv run python -m asuncion_mesh.ingest.places --fetch

Source: Overture 2026-11-18.0 theme=places/type=place, CDLA-Permissive 2.0.

Ecosystem classification — category keyword -> eco_class mapping
(table over Overture free-form category strings, longest keyword wins):

    software_company : software, technology, computer, internet, it_services,
                       data_center, web, application, tech (word)
    coworking        : coworking, shared_office, business_center
    incubator        : incubator, accelerator, startup
    university       : university, college, higher_education
    research         : research, laboratory, institute
    tech_park        : technology_park, science_park, industrial_park*
                       (*only when name hints tech)
    event_venue      : convention_center, event_venue, conference, exposition
    mall             : shopping_mall, shopping_center, department_store
    hotel            : hotel, hostel, lodging
    office           : office, corporate, professional_services, consulting,
                       financial, insurance, legal, advertising, real_estate
    commercial       : shop, store, retail, restaurant, cafe, bar, supermarket,
                       market, pharmacy, bank, atm, gym ... (default commercial bucket)
    other            : anything unmatched

Anchors: named mall/anchor list matched against places names.primary; any
place whose category is mall/shopping_center is auto-discovered. Anchors not
found fall back to an Overpass query (shop=mall|department_store, name~).
"""

from __future__ import annotations

import argparse
import json
import time

import duckdb

from asuncion_mesh.config import PROCESSED_ROOT, REGION_BBOX, ensure_dirs
from asuncion_mesh.geo.names import names_match
from asuncion_mesh.ingest.common import (
    DiskGuard,
    ManifestStore,
    list_s3_keys,
    log,
    sha256_file,
)

RELEASE = "2026-11-18.0"
OVERTURE_BASE = "https://overturemaps-us-west-2.s3.amazonaws.com"
THEME_PREFIX = f"release/{RELEASE}/theme=places/type=place/"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# category-keyword -> eco_class (checked as substring of lowercase category)
ECO_KEYWORDS: list[tuple[str, str]] = [
    ("coworking", "coworking"),
    ("shared_office", "coworking"),
    ("business_center", "coworking"),
    ("incubator", "incubator"),
    ("accelerator", "incubator"),
    ("university", "university"),
    ("college", "university"),
    ("higher_education", "university"),
    ("research", "research"),
    ("laboratory", "research"),
    ("institute", "research"),
    ("convention_center", "event_venue"),
    ("event_venue", "event_venue"),
    ("conference", "event_venue"),
    ("exposition", "event_venue"),
    ("shopping_mall", "mall"),
    ("shopping_center", "mall"),
    ("department_store", "mall"),
    ("hotel", "hotel"),
    ("hostel", "hotel"),
    ("software", "software_company"),
    ("computer", "software_company"),
    ("technology", "software_company"),
    ("internet", "software_company"),
    ("data_center", "software_company"),
    ("information_technology", "software_company"),
    ("web_", "software_company"),
    ("office", "office"),
    ("corporate", "office"),
    ("professional_services", "office"),
    ("consulting", "office"),
    ("financial", "office"),
    ("insurance", "office"),
    ("legal", "office"),
    ("advertising", "office"),
    ("real_estate", "office"),
]

MALL_CATEGORIES = {"mall", "shopping_center", "shopping_mall", "department_store"}
NAMED_ANCHORS = [
    "Shopping del Sol", "Paseo La Galería", "Shopping Mariscal",
    "Shopping Villa Morra", "Paseo Carmelitas", "Multiplaza",
    "Pinedo Shopping", "Paseo 1811",
]


def setup_sql() -> str:
    return """
    INSTALL httpfs; LOAD httpfs;
    INSTALL spatial; LOAD spatial;
    SET memory_limit='6GB';
    SET threads=8;
    SET temp_directory='/tmp/mesh_places';
    SET TimeZone='UTC';
    SET geometry_always_xy=true;
    """


def fetch_places() -> dict:
    ensure_dirs()
    DiskGuard().check()
    xmin, ymin, xmax, ymax = REGION_BBOX
    urls = list_s3_keys(OVERTURE_BASE, THEME_PREFIX)
    url_list = ", ".join(f"'{u}'" for u in urls)
    con = duckdb.connect()
    con.execute(setup_sql())
    started = time.time()
    parquet_path = PROCESSED_ROOT / "places_region.parquet"
    con.execute(f"""
    COPY (
        SELECT
            id,
            names."primary" AS name,
            taxonomy."primary" AS cat_main,
            array_to_string(taxonomy.alternates, ',') AS cat_alt,
            confidence,
            concat_ws(', ', addresses[1].freeform, addresses[1].locality) AS address,
            geometry
        FROM read_parquet([{url_list}], hive_partitioning=false)
        WHERE bbox.xmin >= {xmin} AND bbox.xmax <= {xmax}
          AND bbox.ymin >= {ymin} AND bbox.ymax <= {ymax}
          AND names.primary IS NOT NULL
    ) TO '{parquet_path}' (FORMAT PARQUET);
    """)
    total = con.execute(f"SELECT count(*) FROM read_parquet('{parquet_path}')").fetchone()[0]
    con.close()
    log(f"places_region.parquet: {total} places in {time.time() - started:.0f}s")
    return total


def load_places_rows() -> list[dict]:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy=true;")
    rows = con.execute(f"""
        SELECT id, name, cat_main, cat_alt, confidence,
               ST_AsText(ST_Centroid(geometry)) AS centroid_wkt
        FROM read_parquet('{PROCESSED_ROOT / "places_region.parquet"}')
    """).fetchall()
    con.close()
    out = []
    for row in rows:
        wkt = row[5]
        try:
            inner = wkt[wkt.find("(") + 1: wkt.rfind(")")]
            lon = float(inner.split()[0])
            lat = float(inner.split()[1])
        except (ValueError, IndexError):
            continue
        out.append({
            "id": row[0], "name": row[1], "cat_main": row[2],
            "cat_alt": row[3], "confidence": row[4], "lon": lon, "lat": lat,
        })
    return out


def classify_eco(place: dict) -> str:
    cats = [c for c in (place.get("cat_main"), place.get("cat_alt")) if c]
    cat_text = " ".join(str(c).lower() for c in cats)
    # mall categories are explicit
    for cat in cats:
        if str(cat).lower() in MALL_CATEGORIES:
            return "mall"
    for keyword, eco in ECO_KEYWORDS:
        if keyword in cat_text:
            return eco
    if cat_text:
        return "commercial"
    return "other"


def write_ecosystem(places: list[dict]) -> dict[str, int]:
    out_path = PROCESSED_ROOT / "tech_ecosystem.geojsonl"
    counts: dict[str, int] = {}
    with open(out_path, "w") as handle:
        for place in places:
            eco = classify_eco(place)
            counts[eco] = counts.get(eco, 0) + 1
            feature = {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [place["lon"], place["lat"]]},
                "properties": {
                    "id": place["id"],
                    "name": place["name"],
                    "categories": [c for c in (place["cat_main"], place["cat_alt"]) if c],
                    "confidence": place["confidence"],
                    "eco_class": eco,
                    "source": "Overture places",
                    "provenance": "real",
                },
            }
            handle.write(json.dumps(feature) + "\n")
    log(f"tech_ecosystem.geojsonl: {counts}")
    return counts


def is_mall_place(place: dict) -> bool:
    cats = [str(c).lower() for c in (place.get("cat_main"), place.get("cat_alt")) if c]
    if any(c in MALL_CATEGORIES for c in cats):
        return True
    name = (place.get("name") or "").lower()
    return "shopping" in name or "mall" in name or "paseo " in name


def overpass_mall_fallback(names: list[str]) -> list[dict]:
    """Overpass query for named malls not found in Overture places."""
    xmin, ymin, xmax, ymax = REGION_BBOX
    regex = "|".join(n.replace(" ", ".") for n in names)
    query = f"""
    [out:json][timeout:120];
    (
      node["shop"~"^(mall|department_store)$"]["name"~"{regex}",i]({ymin},{xmin},{ymax},{xmax});
      way["shop"~"^(mall|department_store)$"]["name"~"{regex}",i]({ymin},{xmin},{ymax},{xmax});
    );
    out center;
    """
    import httpx

    with httpx.Client(timeout=120.0) as client:
        for attempt in range(1, 3):
            try:
                response = client.post(
                    OVERPASS_URL, data={"data": query},
                    headers={"User-Agent": "asuncion-mesh-lab/0.1"},
                )
                response.raise_for_status()
                break
            except Exception as exc:  # noqa: BLE001
                log(f"overpass attempt {attempt} failed: {exc}")
                time.sleep(2 * attempt)
        else:
            log("overpass fallback failed entirely")
            return []
    data = response.json()
    out = []
    for element in data.get("elements", []):
        tags = element.get("tags", {})
        lon = element.get("lon") or (element.get("center", {}) or {}).get("lon")
        lat = element.get("lat") or (element.get("center", {}) or {}).get("lat")
        if lon is None or not tags.get("name"):
            continue
        out.append({"name": tags["name"], "lon": lon, "lat": lat})
    return out


def geocode_anchors(places: list[dict]) -> dict:
    out_path = PROCESSED_ROOT / "commercial_anchors.geojsonl"
    matched: dict[str, dict] = {}
    auto_discovered: list[dict] = []
    for place in places:
        name = place.get("name") or ""
        if is_mall_place(place):
            is_named = any(names_match(anchor, name) for anchor in NAMED_ANCHORS)
            record = {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [place["lon"], place["lat"]]},
                "properties": {
                    "name": name,
                    "matched_via": "overture_places",
                    "class": "mall",
                    "confidence": place["confidence"],
                    "source": "Overture places",
                    "provenance": "real",
                },
            }
            if is_named:
                for anchor in NAMED_ANCHORS:
                    if names_match(anchor, name) and anchor not in matched:
                        record["properties"]["name"] = anchor
                        matched[anchor] = record
                        break
            else:
                auto_discovered.append(record)
    missing = [a for a in NAMED_ANCHORS if a not in matched]
    fallback = overpass_mall_fallback(missing) if missing else []
    still_missing = []
    for anchor in missing:
        hit = next((f for f in fallback if names_match(anchor, f["name"])), None)
        if hit:
            matched[anchor] = {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [hit["lon"], hit["lat"]]},
                "properties": {
                    "name": anchor, "matched_name": hit["name"],
                    "matched_via": "osm", "class": "mall", "confidence": None,
                    "source": "OSM via Overpass", "provenance": "real",
                },
            }
        else:
            still_missing.append(anchor)
    with open(out_path, "w") as handle:
        for anchor in NAMED_ANCHORS:
            if anchor in matched:
                handle.write(json.dumps(matched[anchor]) + "\n")
        handle.writelines(json.dumps(feature) + "\n" for feature in auto_discovered)
    log(f"anchors matched: {sorted(matched)}; auto-discovered: {len(auto_discovered)}; unmatched: {still_missing}")
    return {
        "matched": sorted(matched), "unmatched": still_missing,
        "auto_discovered": len(auto_discovered),
    }


def run() -> dict:
    started = time.time()
    total = fetch_places()
    places = load_places_rows()
    eco_counts = write_ecosystem(places)
    anchors = geocode_anchors(places)
    manifest = ManifestStore()
    parquet = PROCESSED_ROOT / "places_region.parquet"
    manifest.update(
        "places_region",
        source_url=f"s3://overturemaps-us-west-2/{THEME_PREFIX}",
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(parquet),
        bytes=parquet.stat().st_size,
        featurecount=total,
        license="CDLA-Permissive 2.0",
        eco_class_counts=eco_counts,
        anchors=anchors,
        status="ok",
    )
    eco_path = PROCESSED_ROOT / "tech_ecosystem.geojsonl"
    anchor_path = PROCESSED_ROOT / "commercial_anchors.geojsonl"
    manifest.update(
        "tech_ecosystem",
        source="Overture places classified",
        generated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(eco_path),
        bytes=eco_path.stat().st_size,
        featurecount=sum(eco_counts.values()),
        license="CDLA-Permissive 2.0",
        status="ok",
    )
    manifest.update(
        "commercial_anchors",
        source="Overture places + OSM Overpass fallback",
        generated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(anchor_path),
        bytes=anchor_path.stat().st_size,
        featurecount=len(anchors["matched"]) + anchors["auto_discovered"],
        license="CDLA-Permissive 2.0 / ODbL",
        anchors=anchors,
        status="ok",
    )
    result = {
        "places_total": total, "eco_class_counts": eco_counts, "anchors": anchors,
        "duration_s": round(time.time() - started, 1),
    }
    log(f"places done: {result}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Overture places regional ingest")
    parser.add_argument("--fetch", action="store_true")
    parser.parse_args()
    run()


if __name__ == "__main__":
    main()
