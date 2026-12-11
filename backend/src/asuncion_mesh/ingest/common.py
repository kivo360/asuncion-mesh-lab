"""Shared ingestion plumbing: manifest, resumable downloads, disk guard, hashing."""

from __future__ import annotations

import hashlib
import json
import shutil

import time
from pathlib import Path
from typing import Any

import httpx

from asuncion_mesh.config import MIN_FREE_DISK_GB, PROCESSED_ROOT

MANIFEST_PATH = PROCESSED_ROOT / "manifest.json"
CHUNK_SIZE = 1024 * 1024


def log(msg: str) -> None:
    print(f"[ingest] {msg}", flush=True)


class ManifestStore:
    """Read/update data/processed/manifest.json keyed by dataset name."""

    def __init__(self, path: Path = MANIFEST_PATH) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            self.data = json.loads(self.path.read_text())

    def get(self, dataset: str) -> dict[str, Any] | None:
        return self.data.get(dataset)

    def update(self, dataset: str, **fields: Any) -> None:
        entry = self.data.setdefault(dataset, {})
        entry.update(fields)
        self.save()

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True) + "\n")

    def __contains__(self, dataset: str) -> bool:
        return dataset in self.data


def sha256_file(path: Path, chunk_size: int = CHUNK_SIZE) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def list_s3_keys(base_url: str, prefix: str, suffix: str = ".parquet") -> list[str]:
    """Anonymous ListObjectsV2 pagination; returns full https URLs for matching keys."""
    urls: list[str] = []
    token: str | None = None
    with httpx.Client(timeout=60.0) as client:
        while True:
            params: dict[str, str] = {
                "list-type": "2",
                "prefix": prefix,
                "max-keys": "1000",
            }
            if token:
                params["continuation-token"] = token
            response = client.get(base_url, params=params)
            response.raise_for_status()
            import xml.etree.ElementTree as ET

            root = ET.fromstring(response.content)
            ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
            for content in root.findall("s3:Contents", ns):
                key = content.findtext("s3:Key", namespaces=ns)
                if key and key.endswith(suffix):
                    urls.append(f"{base_url}/{key}")
            token = root.findtext("s3:NextContinuationToken", namespaces=ns) or None
            if root.findtext("s3:IsTruncated", namespaces=ns) != "true":
                break
    log(f"listed {len(urls)} objects under {prefix}")
    return urls


class DiskGuard:
    """Refuse large work when free disk is below the threshold."""

    def __init__(self, root: Path = Path.cwd()) -> None:
        self.root = root

    def check(self, min_free_gb: float = MIN_FREE_DISK_GB) -> float:
        free_gb = shutil.disk_usage(self.root).free / 1e9
        if free_gb < min_free_gb:
            raise RuntimeError(
                f"free disk {free_gb:.1f} GB below required {min_free_gb} GB at {self.root}"
            )
        log(f"disk guard ok: {free_gb:.1f} GB free")
        return free_gb


class ResumableDownloader:
    """Stream a URL to <file>.part, resume with Range on retry, verify length."""

    def __init__(self, attempts: int = 3, timeout: float = 120.0) -> None:
        self.attempts = attempts
        self.timeout = timeout

    def download(self, url: str, dest: Path, expected_size: int | None = None) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(dest.suffix + ".part")
        for attempt in range(1, self.attempts + 1):
            try:
                done = self._attempt(url, part)
                if done:
                    if expected_size is not None and part.stat().st_size != expected_size:
                        raise IOError(
                            f"size mismatch: got {part.stat().st_size}, want {expected_size}"
                        )
                    part.replace(dest)
                    log(f"downloaded {url} -> {dest} ({dest.stat().st_size} bytes)")
                    return dest
            except Exception as exc:  # noqa: BLE001 - retry any transport/verify error
                log(f"attempt {attempt}/{self.attempts} failed: {exc}")
                if attempt == self.attempts:
                    part.unlink(missing_ok=True)
                    raise
                time.sleep(2 * attempt)
        raise RuntimeError("unreachable")  # pragma: no cover

    def _attempt(self, url: str, part: Path) -> bool:
        offset = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
            with client.stream("GET", url, headers=headers) as response:
                if offset and response.status_code == 200:
                    log("server ignored Range; restarting from scratch")
                    offset = 0
                    mode = "wb"
                elif response.status_code == 206:
                    mode = "ab"
                elif response.status_code == 200:
                    mode = "wb"
                else:
                    response.raise_for_status()
                    mode = "wb"
                total = response.headers.get("Content-Length")
                expected = int(total) + offset if total and mode == "ab" else (
                    int(total) if total else None
                )
                with open(part, mode) as handle:
                    for chunk in response.iter_bytes(CHUNK_SIZE):
                        handle.write(chunk)
                if expected is not None and part.stat().st_size != expected:
                    raise IOError(
                        f"incomplete: have {part.stat().st_size}, expected {expected}"
                    )
        return True
