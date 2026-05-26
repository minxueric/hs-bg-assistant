"""Content manifest schema.

A manifest is the single index file the assistant fetches first on every boot
and on every periodic refresh.  It tells the client which content packs exist
for which game build, where to download them, and what their integrity hashes
are.

Schema is intentionally small and forward-compatible:
    {
      "schema": 1,
      "signature": "ed25519:...",        # signature over the rest of the doc
      "generated_at": "2026-05-25T03:00:00Z",
      "builds": {
        "<build_number>": {
          "cards":     { "url": ..., "sha256": ... },
          "abilities": { "url": ..., "sha256": ... },
          "heroes":    { "url": ..., "sha256": ... },
          "plugins":   { "url": ..., "sha256": ... }   # optional zip
        }
      },
      "meta_latest": {
        "week": "2026-W21",
        "url":  ...,
        "sha256": ...
      }
    }
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl


class ContentRef(BaseModel):
    """Single downloadable artifact in the manifest."""

    url: HttpUrl
    sha256: Annotated[str, Field(min_length=64, max_length=64)]
    size: int | None = None  # optional byte hint for progress UI


class BuildPack(BaseModel):
    """Content bundle for one specific Hearthstone build number."""

    cards: ContentRef
    abilities: ContentRef
    heroes: ContentRef
    plugins: ContentRef | None = None


class MetaRef(BaseModel):
    """Pointer to the latest meta snapshot (refreshed weekly)."""

    week: str  # ISO week, e.g. "2026-W21"
    url: HttpUrl
    sha256: Annotated[str, Field(min_length=64, max_length=64)]


class ContentManifest(BaseModel):
    """Root manifest document."""

    schema_version: int = Field(alias="schema", default=1)
    signature: str | None = None  # "ed25519:<base64>"
    generated_at: datetime
    builds: dict[str, BuildPack]
    meta_latest: MetaRef

    def latest_build(self) -> int:
        """Return the highest known build number in the manifest."""
        return max(int(k) for k in self.builds.keys())

    def pack_for(self, build: int) -> BuildPack | None:
        return self.builds.get(str(build))

    def best_match_for(self, build: int) -> tuple[int, BuildPack]:
        """Pick the closest available build pack.

        Strategy: exact match wins; otherwise fall back to the largest build
        number that is <= the requested one (so we never run with rules that
        haven't been released yet).  If only newer builds exist we use the
        smallest of those as a last resort.
        """
        available = sorted(int(k) for k in self.builds.keys())
        if not available:
            raise ValueError("manifest contains no builds")
        if build in available:
            return build, self.builds[str(build)]
        older = [b for b in available if b <= build]
        if older:
            picked = max(older)
        else:
            picked = min(available)
        return picked, self.builds[str(picked)]
