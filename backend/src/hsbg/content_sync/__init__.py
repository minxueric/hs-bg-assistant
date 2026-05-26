"""Content sync client.

Downloads cards / abilities / heroes / meta data packs from the community
content repository, verifies SHA-256 hashes (and optionally an Ed25519
signature on the manifest itself), and caches everything under
``~/.hsbg-assistant/content/<build>/``.

This is the **only** module that talks to the network for content; the rest of
the backend reads from the local cache via :func:`ContentSync.local_paths`.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

import httpx

from .manifest import BuildPack, ContentManifest, MetaRef

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST_URL = (
    "https://cdn.jsdelivr.net/gh/hs-bg-assistant/hs-bg-assistant-content@main/manifest.json"
)


class ContentSyncError(RuntimeError):
    """Raised when sync fails in a way the caller should surface to the user."""


@dataclass(slots=True)
class LocalPaths:
    """Filesystem paths to the locally cached content for a given build."""

    build: int
    cards: Path
    abilities: Path
    heroes: Path
    plugins_dir: Path | None
    meta: Path | None


class ContentSync:
    """High level orchestrator: ``await sync.ensure(build)``."""

    def __init__(
        self,
        cache_dir: Path,
        manifest_url: str = DEFAULT_MANIFEST_URL,
        public_key_pem: bytes | None = None,
        http_client: httpx.AsyncClient | None = None,
    ):
        self.cache_dir = cache_dir
        self.manifest_url = manifest_url
        self.public_key_pem = public_key_pem
        self._client = http_client
        self._owns_client = http_client is None
        self._manifest: ContentManifest | None = None

    async def __aenter__(self) -> "ContentSync":
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30, follow_redirects=True)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    # ------------------------------------------------------------------ manifest

    async def fetch_manifest(self) -> ContentManifest:
        """Download and validate the manifest. Cached in memory after first call."""
        assert self._client is not None
        logger.info("Fetching manifest from %s", self.manifest_url)
        resp = await self._client.get(self.manifest_url)
        resp.raise_for_status()
        raw_bytes = resp.content
        doc = json.loads(raw_bytes)
        self._verify_manifest_signature(raw_bytes, doc.get("signature"))
        manifest = ContentManifest.model_validate(doc)
        self._manifest = manifest
        # Persist for offline boots.
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "manifest.json").write_bytes(raw_bytes)
        return manifest

    def load_cached_manifest(self) -> ContentManifest | None:
        p = self.cache_dir / "manifest.json"
        if not p.exists():
            return None
        try:
            return ContentManifest.model_validate_json(p.read_bytes())
        except Exception as e:  # pragma: no cover - malformed cache
            logger.warning("cached manifest unreadable: %s", e)
            return None

    def _verify_manifest_signature(self, payload: bytes, signature: str | None) -> None:
        """Best-effort Ed25519 verification.

        We deliberately make this *optional* so the project can bootstrap before
        the signing infrastructure is in place; once :attr:`public_key_pem` is
        set, missing/invalid signatures raise :class:`ContentSyncError`.
        """
        if self.public_key_pem is None:
            return
        if not signature:
            raise ContentSyncError("manifest is unsigned but signing is required")
        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PublicKey,
            )
        except ImportError as e:  # pragma: no cover - optional dep
            logger.warning("cryptography not installed; skipping signature check: %s", e)
            return
        prefix, _, b64 = signature.partition(":")
        if prefix != "ed25519":
            raise ContentSyncError(f"unsupported signature scheme: {prefix!r}")
        try:
            key = serialization.load_pem_public_key(self.public_key_pem)
            assert isinstance(key, Ed25519PublicKey)
            sig = base64.b64decode(b64)
            # Sign over the payload with the signature field zeroed; we recompute
            # by stripping the field client-side.
            doc = json.loads(payload)
            doc.pop("signature", None)
            canonical = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
            key.verify(sig, canonical)
        except Exception as e:
            raise ContentSyncError(f"manifest signature invalid: {e}") from e

    # ------------------------------------------------------------------ sync

    async def ensure(self, build: int | None) -> LocalPaths:
        """Make sure the content for ``build`` is present locally and verified.

        Returns paths suitable for direct loading by :mod:`card_db`,
        :mod:`ability_registry`, and :mod:`meta_provider`.
        """
        manifest = self._manifest or await self._fetch_or_fallback()
        target_build = build if build is not None else manifest.latest_build()
        picked_build, pack = manifest.best_match_for(target_build)
        if picked_build != target_build:
            logger.warning(
                "Requested build %s not in manifest; falling back to %s",
                target_build,
                picked_build,
            )

        build_dir = self.cache_dir / str(picked_build)
        build_dir.mkdir(parents=True, exist_ok=True)

        cards_path = await self._fetch_artifact(pack.cards.url, pack.cards.sha256, build_dir / "cards.json")
        abilities_path = await self._fetch_artifact(
            pack.abilities.url, pack.abilities.sha256, build_dir / "abilities.json"
        )
        heroes_path = await self._fetch_artifact(
            pack.heroes.url, pack.heroes.sha256, build_dir / "heroes.json"
        )
        plugins_dir: Path | None = None
        if pack.plugins is not None:
            zip_path = await self._fetch_artifact(
                pack.plugins.url, pack.plugins.sha256, build_dir / "plugins.zip"
            )
            plugins_dir = build_dir / "plugins"
            _extract_plugins(zip_path, plugins_dir)

        meta_path = await self._fetch_meta(manifest.meta_latest)

        return LocalPaths(
            build=picked_build,
            cards=cards_path,
            abilities=abilities_path,
            heroes=heroes_path,
            plugins_dir=plugins_dir,
            meta=meta_path,
        )

    async def _fetch_or_fallback(self) -> ContentManifest:
        """Online fetch with offline cache fallback (so we work without net)."""
        try:
            return await self.fetch_manifest()
        except (httpx.HTTPError, OSError, ContentSyncError) as e:
            cached = self.load_cached_manifest()
            if cached is None:
                raise ContentSyncError(
                    f"cannot fetch manifest and no offline cache: {e}"
                ) from e
            logger.warning("Using cached manifest (offline mode): %s", e)
            self._manifest = cached
            return cached

    async def _fetch_artifact(self, url: str, expected_sha: str, dest: Path) -> Path:
        """Download (or reuse cached) artifact and verify SHA-256."""
        if dest.exists() and _sha256_file(dest) == expected_sha:
            logger.debug("Cache hit: %s", dest)
            return dest

        assert self._client is not None
        tmp = dest.with_suffix(dest.suffix + ".part")
        logger.info("Downloading %s → %s", url, dest)
        async with self._client.stream("GET", str(url)) as resp:
            resp.raise_for_status()
            tmp.parent.mkdir(parents=True, exist_ok=True)
            with tmp.open("wb") as fh:
                async for chunk in resp.aiter_bytes(chunk_size=64 * 1024):
                    fh.write(chunk)

        digest = _sha256_file(tmp)
        if digest != expected_sha:
            tmp.unlink(missing_ok=True)
            raise ContentSyncError(
                f"sha256 mismatch for {url}: expected {expected_sha}, got {digest}"
            )
        tmp.replace(dest)
        return dest

    async def _fetch_meta(self, meta: MetaRef) -> Path:
        meta_dir = self.cache_dir / "meta"
        meta_dir.mkdir(parents=True, exist_ok=True)
        dest = meta_dir / f"{meta.week}.json"
        return await self._fetch_artifact(str(meta.url), meta.sha256, dest)

    # ------------------------------------------------------------------ rollback

    def rollback_to_previous(self, current_build: int) -> int | None:
        """If the current build's content is broken, switch to a prior cached build."""
        if not self.cache_dir.exists():
            return None
        candidates = sorted(
            (int(p.name) for p in self.cache_dir.iterdir() if p.is_dir() and p.name.isdigit()),
            reverse=True,
        )
        for b in candidates:
            if b < current_build:
                logger.warning("Rolling back from build %s to %s", current_build, b)
                return b
        return None


# ----------------------------------------------------------------------------
# helpers


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(64 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_plugins(zip_path: Path, dest_dir: Path) -> None:
    """Extract a vetted plugins zip into ``dest_dir`` (overwriting)."""
    import zipfile

    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        # Defend against zip-slip — names must stay inside dest_dir.
        for member in zf.namelist():
            target = (dest_dir / member).resolve()
            if not str(target).startswith(str(dest_dir.resolve())):
                raise ContentSyncError(f"unsafe plugin path: {member!r}")
        zf.extractall(dest_dir)


# ----------------------------------------------------------------------------
# convenience entry point


async def sync_for_build(
    build: int | None,
    cache_dir: Path,
    manifest_url: str = DEFAULT_MANIFEST_URL,
) -> LocalPaths:
    """One-shot convenience wrapper used by ``main.py`` during boot."""
    async with ContentSync(cache_dir=cache_dir, manifest_url=manifest_url) as sync:
        return await sync.ensure(build)


__all__ = [
    "ContentManifest",
    "ContentSync",
    "ContentSyncError",
    "LocalPaths",
    "sync_for_build",
    "DEFAULT_MANIFEST_URL",
]


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    async def _main() -> None:
        logging.basicConfig(level=logging.INFO)
        paths = await sync_for_build(None, Path.home() / ".hsbg-assistant/content")
        print(paths)

    asyncio.run(_main())
