"""Tests for the content manifest schema + best-match build picking."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from hsbg.content_sync.manifest import (
    BuildPack,
    ContentManifest,
    ContentRef,
    MetaRef,
)

_SHA = "a" * 64


def _ref(url: str) -> ContentRef:
    return ContentRef(url=url, sha256=_SHA)


def _pack() -> BuildPack:
    return BuildPack(
        cards=_ref("https://cdn.example.com/cards.json"),
        abilities=_ref("https://cdn.example.com/abilities.json"),
        heroes=_ref("https://cdn.example.com/heroes.json"),
    )


def _manifest(builds: dict[str, BuildPack]) -> ContentManifest:
    return ContentManifest(
        schema=1,
        signature=None,
        generated_at=datetime.now(timezone.utc),
        builds=builds,
        meta_latest=MetaRef(
            week="2026-W21", url="https://cdn.example.com/meta.json", sha256=_SHA
        ),
    )


def test_exact_match_wins() -> None:
    m = _manifest({"182456": _pack(), "182300": _pack()})
    picked, _ = m.best_match_for(182456)
    assert picked == 182456


def test_falls_back_to_older_build_when_exact_missing() -> None:
    m = _manifest({"182300": _pack(), "181000": _pack()})
    picked, _ = m.best_match_for(182456)
    assert picked == 182300


def test_uses_smallest_newer_when_no_older_exists() -> None:
    m = _manifest({"190000": _pack()})
    picked, _ = m.best_match_for(180000)
    # We never have any older build, so the smallest newer one is the best.
    assert picked == 190000


def test_latest_build_returns_max() -> None:
    m = _manifest({"181000": _pack(), "182000": _pack(), "182500": _pack()})
    assert m.latest_build() == 182500


def test_empty_manifest_raises() -> None:
    m = _manifest({"180000": _pack()})
    m.builds.clear()
    with pytest.raises(ValueError):
        m.best_match_for(180000)
