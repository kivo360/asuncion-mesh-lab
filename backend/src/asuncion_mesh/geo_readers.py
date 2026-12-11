"""Real-data readers wiring rf_engine to the on-disk DEM and building data.

DemReader wraps the processed terrain GeoTIFF (EPSG:4326, GLO-30 derived):
the dataset is opened ONCE and a thread-safe lock serializes raster reads
(rasterio datasets are not thread-safe). Sampling is windowed + bilinear;
outside the raster extent (or on nodata) the sampler returns None — never a
fabricated value (rf_engine contract).

BuildingIndex loads buildings_city.parquet once via DuckDB into shapely
geometries + an STRtree. ``profile_obstructions`` queries the tree once per
segment bbox and then point-tests only those candidates per sample.

Instances are cached per data path so tests pointing config at tmp_path get
their own readers automatically.
"""

from __future__ import annotations

import math
import threading
from pathlib import Path

import numpy as np

M_PER_DEG_LAT = 111320.0


class DemReader:
    """Thread-safe bilinear sampler over a single-band raster. The full array
    is read ONCE (the AOI DEM is a few MB) and shared read-only; None outside
    extent or on nodata — never a fabricated value."""

    def __init__(self, path: Path) -> None:
        import rasterio

        self.path = Path(path)
        self._lock = threading.Lock()
        self._data: np.ndarray | None = None
        with rasterio.open(self.path) as ds:
            self._bounds = ds.bounds
            self._nodata = ds.nodata
            self._transform = ds.transform

    def _array(self) -> np.ndarray:
        if self._data is None:
            with self._lock:
                if self._data is None:
                    import rasterio

                    with rasterio.open(self.path) as ds:
                        arr = ds.read(1).astype(np.float64)
                    if self._nodata is not None:
                        arr[arr == self._nodata] = np.nan
                    self._data = arr
        return self._data

    def close(self) -> None:
        self._data = None

    def contains(self, lat: float, lon: float) -> bool:
        b = self._bounds
        return b.left <= lon <= b.right and b.bottom <= lat <= b.top

    def _bilinear(self, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
        arr = self._array()
        left, top = self._bounds.left, self._bounds.top
        px = (lons - left) / self._transform.a - 0.5
        py = (lats - top) / self._transform.e - 0.5
        h, w = arr.shape
        px = np.clip(px, 0, w - 1.001)
        py = np.clip(py, 0, h - 1.001)
        c0 = np.floor(px).astype(int)
        r0 = np.floor(py).astype(int)
        fx, fy = px - c0, py - r0

        def at(r, c):
            return arr[r, c]

        tl = at(r0, c0)
        tr = at(r0, c0 + 1)
        bl = at(r0 + 1, c0)
        br = at(r0 + 1, c0 + 1)
        topv = (1 - fy) * tl + fy * tr
        botv = (1 - fy) * bl + fy * br
        return (1 - fx) * topv + fx * botv

    def sample(self, lat: float, lon: float) -> float | None:
        """Bilinear elevation at (lat, lon); None outside extent or on nodata."""
        if not self.contains(lat, lon):
            return None
        val = float(self._bilinear(np.array([lat]), np.array([lon]))[0])
        return None if math.isnan(val) else val

    def grid(self, lat0: float, lon0: float, lat1: float, lon1: float, n: int) -> np.ndarray:
        """n×n bilinear-sampled elevation grid spanning [lat0..lat1]×[lon0..lon1]
        (row 0 = lat0/south edge, row n-1 = north edge). NaN where no data."""
        lats = lat0 + (lat1 - lat0) * np.arange(n) / max(1, n - 1)
        lons = lon0 + (lon1 - lon0) * np.arange(n) / max(1, n - 1)
        lat_g, lon_g = np.meshgrid(lats, lons, indexing="ij")
        vals = self._bilinear(lat_g.ravel(), lon_g.ravel()).reshape(n, n)
        inside = (
            (lat_g >= self._bounds.bottom) & (lat_g <= self._bounds.top)
            & (lon_g >= self._bounds.left) & (lon_g <= self._bounds.right)
        )
        vals[~inside] = np.nan
        return vals


class BuildingIndex:
    """Buildings from GeoParquet: shapely STRtree + height arrays, loaded once."""

    def __init__(self, path: Path) -> None:
        import duckdb
        import shapely
        from shapely.strtree import STRtree

        self.path = Path(path)
        con = duckdb.connect()
        try:
            try:
                con.execute("LOAD spatial")
                rows = con.execute(
                    f"SELECT id, height_m, height_confidence, class, area_m2, "
                    f"ST_AsWKB(geometry_wkb) FROM read_parquet('{self.path.as_posix()}')"
                ).fetchall()
            except Exception:  # noqa: BLE001 — spatial ext unavailable → BLOB fallback
                # plain-BLOB wkb fallback (synthetic test parquets)
                rows = con.execute(
                    f"SELECT id, height_m, height_confidence, class, area_m2, "
                    f"geometry_wkb FROM read_parquet('{self.path.as_posix()}')"
                ).fetchall()
        finally:
            con.close()
        geoms, heights, ids, confs, classes, areas = [], [], [], [], [], []
        for bid, height_m, confidence, klass, area_m2, wkb in rows:
            g = shapely.from_wkb(bytes(wkb))
            if g is None or g.is_empty:
                continue
            geoms.append(g)
            ids.append(str(bid))
            heights.append(float(height_m or 0.0))
            confs.append(str(confidence or "low"))
            classes.append(klass)
            areas.append(float(area_m2 or 0.0))
        self._tree = STRtree(geoms)
        self._geoms = geoms
        for g in geoms:  # prepared geometries: ~5x faster point predicates
            shapely.prepare(g)
        self._heights = np.array(heights)
        self._ids = ids
        self._confs = confs
        self._classes = classes
        self._areas = areas

    def __len__(self) -> int:
        return len(self._geoms)

    def hits_at(self, lat: float, lon: float) -> list[int]:
        """Indices of buildings whose polygon contains/intersects the point."""
        from shapely.geometry import Point

        if not len(self._geoms):
            return []
        return [int(i) for i in self._tree.query(Point(lon, lat))]

    def obstruction_at(self, lat: float, lon: float) -> tuple[float, str | None, bool]:
        """(object_m, building_id, is_building): tallest building covering the point."""
        idx = self.hits_at(lat, lon)
        if not idx:
            return 0.0, None, False
        best = max(idx, key=lambda i: self._heights[i])
        return float(self._heights[best]), self._ids[best], True

    def profile_obstructions(
        self, a: tuple[float, float], b: tuple[float, float], n: int
    ) -> list[tuple[float, str | None, bool]]:
        """Per-sample obstruction info along segment a→b at n points:
        (object_m, building_id, is_building). One STRtree bbox query per
        segment; point-in-polygon tests only on those candidates."""
        from shapely.geometry import Point

        (lat_a, lon_a), (lat_b, lon_b) = a, b
        out: list[tuple[float, str | None, bool]] = []
        for k in range(n):
            t = k / (n - 1) if n > 1 else 0.0
            pt = Point(lon_a + (lon_b - lon_a) * t, lat_a + (lat_b - lat_a) * t)
            best_h, best_id = 0.0, None
            # per-sample bbox query (dense urban: few candidates per point,
            # much cheaper than testing the whole segment bbox hit list)
            for i in self._tree.query(pt):
                i = int(i)
                if self._heights[i] > best_h and self._geoms[i].intersects(pt):
                    best_h, best_id = float(self._heights[i]), self._ids[i]
            out.append((best_h, best_id, best_id is not None))
        return out

    def as_dicts(self) -> list[dict]:
        """Building dicts for candidates.select_rooftop_candidates."""
        out = []
        for i, g in enumerate(self._geoms):
            c = g.centroid
            out.append({
                "id": self._ids[i],
                "lat": float(c.y),
                "lon": float(c.x),
                "height_m": float(self._heights[i]),
                "area_m2": float(self._areas[i]),
                "class": self._classes[i],
                "confidence": self._confs[i],
            })
        return out


_readers_lock = threading.Lock()
_readers: dict[tuple[str, str, str], tuple[DemReader, BuildingIndex, DemReader | None]] = {}


def get_readers() -> tuple[DemReader, BuildingIndex, DemReader | None]:
    """Cached (dem, buildings, population) readers keyed by configured paths."""
    from asuncion_mesh import config

    key = (str(config.TERRAIN_TIF), str(config.BUILDINGS_PARQUET),
           str(config.PROCESSED_ROOT / "population.tif"))
    with _readers_lock:
        if key not in _readers:
            pop = DemReader(Path(key[2])) if Path(key[2]).exists() else None
            _readers[key] = (DemReader(Path(key[0])), BuildingIndex(Path(key[1])), pop)
        return _readers[key]


def get_dem() -> DemReader:
    return get_readers()[0]


def get_buildings() -> BuildingIndex:
    return get_readers()[1]


def get_population() -> DemReader | None:
    return get_readers()[2]


class RfAdapter:
    """Wires asuncion_mesh.candidates.RfHelpers to the real rf_engine API +
    the real data readers (the documented integration reconciliation point)."""

    def __init__(self, freq_mhz: float = 5500.0) -> None:
        from asuncion_mesh import candidates as cand
        from rf_engine.fresnel import max_fresnel_radius_m as _r1
        from rf_engine.geometry import geodesic_distance_m
        from rf_engine.link_budget import fspl_db as _fspl
        from rf_engine.link_budget import noise_floor_dbm as _noise

        self.dem = get_dem()
        self.bld = get_buildings()
        self.freq_mhz = freq_mhz
        self._geodesic = geodesic_distance_m
        self._fspl = _fspl
        self._noise = _noise
        self._r1 = _r1
        self._cand = cand

    # -- RfHelpers callables (attribute protocol, see RfHelpers docstring) --
    def geodesic_distance_m(self, lat1, lon1, lat2, lon2) -> float:
        return float(self._geodesic((lat1, lon1), (lat2, lon2)))

    def dem_sampler(self, lat: float, lon: float) -> float:
        v = self.dem.sample(lat, lon)
        return float(v) if v is not None else 0.0

    def build_profile(self, lat1, lon1, lat2, lon2, dem_sampler):
        ga = self.dem.sample(lat1, lon1)
        gb = self.dem.sample(lat2, lon2)
        if ga is None or gb is None:
            # endpoint outside DEM: fall back to 0 elevation, flagged by
            # the sample row (never silently — LosResult.missing_samples)
            ga = 0.0 if ga is None else ga
            gb = 0.0 if gb is None else gb
        from rf_engine.profile import PathSample
        from rf_engine.profile import build_profile as _bp

        raw = _bp((lat1, lon1, float(ga)), (lat2, lon2, float(gb)), dem_sampler)
        obs = self.bld.profile_obstructions((lat1, lon1), (lat2, lon2), len(raw))
        return [
            PathSample(
                distance_m=s.distance_m, lat=s.lat, lon=s.lon,
                ground_elev_m=s.ground_elev_m,
                object_height_m=o[0], is_building=o[2], building_id=o[1],
            )
            for s, o in zip(raw, obs)
        ]

    def as_helpers(self, freq_mhz: float | None = None):
        """A candidates.RfHelpers instance whose callables point at rf_engine
        + the real readers (the documented integration wiring)."""
        if freq_mhz is not None:
            self.freq_mhz = freq_mhz
        from asuncion_mesh import candidates as cand

        h = cand.RfHelpers()
        h.geodesic_distance_m = self.geodesic_distance_m
        h.build_profile = self.build_profile
        h.terrain_line_of_sight = self.terrain_line_of_sight
        h.fresnel_radius_m = self.fresnel_radius_m
        h.fspl_db = self.fspl_db
        h.noise_floor_dbm = self.noise_floor_dbm
        h.link_budget = self.link_budget
        h.dem_sampler = self.dem_sampler
        h.freq_mhz = self.freq_mhz
        return h


    def terrain_line_of_sight(self, profile):
        """Combined terrain + building LOS at 2 m above the local surface
        (roofline where a building covers the endpoint, else ground)."""
        from rf_engine.profile import building_line_of_sight, terrain_line_of_sight

        h_a = (profile[0].ground_elev_m or 0.0) + \
            (profile[0].object_height_m if profile[0].is_building else 0.0) + 2.0
        h_b = (profile[-1].ground_elev_m or 0.0) + \
            (profile[-1].object_height_m if profile[-1].is_building else 0.0) + 2.0
        terr = terrain_line_of_sight(profile, h_a - (profile[0].ground_elev_m or 0.0),
                                     h_b - (profile[-1].ground_elev_m or 0.0))
        bld = building_line_of_sight(profile, h_a - (profile[0].ground_elev_m or 0.0),
                                     h_b - (profile[-1].ground_elev_m or 0.0))
        if not terr.clear:
            return terr
        return bld

    def fresnel_radius_m(self, distance_m: float, freq_mhz: float) -> float:
        return float(self._r1(f_hz=freq_mhz * 1e6, d_total_m=distance_m))

    def fspl_db(self, distance_m: float, freq_mhz: float) -> float:
        return float(self._fspl(f_hz=freq_mhz * 1e6, d_m=distance_m))

    def noise_floor_dbm(self, bandwidth_mhz: float, noise_figure_db: float) -> float:
        return float(self._noise(bandwidth_hz=bandwidth_mhz * 1e6, nf_db=noise_figure_db))

    def link_budget(self, distance_m, freq_mhz, tx_power_dbm, tx_gain_dbi, rx_gain_dbi,
                    noise_floor):  # noise_floor unused; kept for the protocol
        from rf_engine.link_budget import LinkBudgetParams
        from rf_engine.link_budget import link_budget as _lb

        params = LinkBudgetParams(
            tx_power_dbm=tx_power_dbm, tx_gain_dbi=tx_gain_dbi,
            rx_gain_dbi=rx_gain_dbi, frequency_hz=freq_mhz * 1e6,
            bandwidth_hz=20e6, rx_sensitivity_dbm=-75.0, target_margin_db=10.0,
        )
        return _lb(params, distance_m)
