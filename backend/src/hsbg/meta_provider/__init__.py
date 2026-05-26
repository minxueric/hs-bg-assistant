"""Multi-source meta data provider.

The "meta snapshot" tells the advisor what's actually strong in the current
ladder — hero tier list, average placement, recommended comps, advisor scoring
weights. We aggregate it from several upstream providers so the strategy
recommendations track the live game even when individual sources go down.

Providers:
  * :class:`FirestoneProvider`  — primary, public stats endpoint (JSON)
  * :class:`HSReplayProvider`   — backup, public BG leaderboard (JSON/HTML)
  * :class:`CNCommunityProvider` — Chinese servers (NGA / Marisa), via scraper

In production the **content repository** runs all three offline (GitHub
Actions) and publishes a pre-aggregated snapshot the client downloads via
:mod:`content_sync`. The classes here also support live fetching for the
aggregation pipeline and for end-user diagnostic flows.
"""
from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(days=14)


# ---------------------------------------------------------------- schema


class HeroStat(BaseModel):
    """Per-hero meta statistics, aggregated across providers."""

    hero_id: str
    name: str
    avg_placement: float  # 1.0 (best) – 8.0 (worst)
    pick_rate: float = 0.0  # 0–1
    tier: str = "?"  # "S"/"A"/"B"/"C"/"D"


class CompRecommendation(BaseModel):
    """One recommended composition / archetype."""

    name: str  # e.g. "Undead snowball"
    avg_placement: float
    pivot_turn: int  # which turn it usually comes online
    key_card_ids: list[str] = []


class AdvisorWeights(BaseModel):
    """Tunable weights the advisor uses for scoring. Driven by data, not code."""

    simulation: float = 0.5
    meta_tier: float = 0.3
    heuristic: float = 0.2


class MetaSnapshot(BaseModel):
    """Whole meta_snapshot.json document."""

    schema_version: int = Field(alias="schema", default=1)
    week: str  # ISO week, e.g. "2026-W21"
    generated_at: datetime
    heroes: list[HeroStat]
    comps: list[CompRecommendation] = []
    advisor_weights: AdvisorWeights = AdvisorWeights()

    def is_stale(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        gen = self.generated_at
        if gen.tzinfo is None:
            gen = gen.replace(tzinfo=timezone.utc)
        return (now - gen) > STALE_AFTER


# ---------------------------------------------------------------- providers


@dataclass(slots=True)
class ProviderResult:
    """Output from one MetaProvider, used by the aggregator."""

    provider: str
    weight: float
    heroes: dict[str, HeroStat] = field(default_factory=dict)
    comps: list[CompRecommendation] = field(default_factory=list)
    healthy: bool = True
    error: str | None = None


class MetaProvider(ABC):
    """Abstract base — providers fetch ranked stats from one source."""

    name: str = "abstract"
    weight: float = 0.0

    @abstractmethod
    async def fetch(self, client: httpx.AsyncClient) -> ProviderResult: ...


class FirestoneProvider(MetaProvider):
    """Pull BG hero stats from Firestone's public stats endpoint."""

    name = "firestone"
    weight = 0.45
    URL = "https://api.firestoneapp.com/bgs-global-stats/heroes"

    async def fetch(self, client: httpx.AsyncClient) -> ProviderResult:
        try:
            resp = await client.get(self.URL, timeout=15)
            resp.raise_for_status()
            raw = resp.json()
            return ProviderResult(
                provider=self.name,
                weight=self.weight,
                heroes=_normalize_firestone_heroes(raw),
            )
        except Exception as e:
            logger.warning("FirestoneProvider failed: %s", e)
            return ProviderResult(provider=self.name, weight=0.0, healthy=False, error=str(e))


class HSReplayProvider(MetaProvider):
    """Pull BG leaderboard stats from HSReplay."""

    name = "hsreplay"
    weight = 0.35
    URL = "https://hsreplay.net/api/v1/battlegrounds/heroes/"

    async def fetch(self, client: httpx.AsyncClient) -> ProviderResult:
        try:
            resp = await client.get(self.URL, timeout=15)
            resp.raise_for_status()
            raw = resp.json()
            return ProviderResult(
                provider=self.name,
                weight=self.weight,
                heroes=_normalize_hsreplay_heroes(raw),
            )
        except Exception as e:
            logger.warning("HSReplayProvider failed: %s", e)
            return ProviderResult(provider=self.name, weight=0.0, healthy=False, error=str(e))


class CNCommunityProvider(MetaProvider):
    """Chinese community sources (NGA / Marisa), via a pre-scraped JSON.

    Scraping HTML belongs in the content repository, not the client. The
    aggregation pipeline (GitHub Actions) writes a JSON dump to a CDN path;
    we just fetch it here.
    """

    name = "cn_community"
    weight = 0.20

    def __init__(self, url: str | None = None):
        self.url = url or "https://cdn.jsdelivr.net/gh/hs-bg-assistant/hs-bg-assistant-content@main/meta/cn_latest.json"

    async def fetch(self, client: httpx.AsyncClient) -> ProviderResult:
        try:
            resp = await client.get(self.url, timeout=15)
            resp.raise_for_status()
            raw = resp.json()
            return ProviderResult(
                provider=self.name,
                weight=self.weight,
                heroes={
                    h["hero_id"]: HeroStat(**h) for h in raw.get("heroes", [])
                },
                comps=[CompRecommendation(**c) for c in raw.get("comps", [])],
            )
        except Exception as e:
            logger.warning("CNCommunityProvider failed: %s", e)
            return ProviderResult(provider=self.name, weight=0.0, healthy=False, error=str(e))


# ---------------------------------------------------------------- aggregator


def aggregate(results: list[ProviderResult], week: str) -> MetaSnapshot:
    """Combine provider outputs into a single :class:`MetaSnapshot`.

    Healthy providers contribute their declared weight; unhealthy ones drop
    out and the remaining weights are renormalised so the totals stay sane.
    Per-hero ``avg_placement`` and ``pick_rate`` are weighted means; the
    ``tier`` is taken from the highest-weight contributor.
    """
    healthy = [r for r in results if r.healthy and r.weight > 0]
    total_w = sum(r.weight for r in healthy)
    if total_w <= 0:
        raise RuntimeError("no healthy meta provider")

    hero_ids: set[str] = set()
    for r in healthy:
        hero_ids.update(r.heroes.keys())

    merged: list[HeroStat] = []
    for hid in hero_ids:
        contribs = [(r, r.heroes[hid]) for r in healthy if hid in r.heroes]
        w_sum = sum(r.weight for r, _ in contribs)
        avg = sum(h.avg_placement * r.weight for r, h in contribs) / w_sum
        pick = sum(h.pick_rate * r.weight for r, h in contribs) / w_sum
        primary = max(contribs, key=lambda rh: rh[0].weight)[1]
        merged.append(
            HeroStat(
                hero_id=hid,
                name=primary.name,
                avg_placement=round(avg, 3),
                pick_rate=round(pick, 4),
                tier=primary.tier,
            )
        )
    merged.sort(key=lambda h: h.avg_placement)

    # Comp recommendations from the primary source only (no sensible merge).
    primary_for_comps = max(healthy, key=lambda r: r.weight)
    comps = list(primary_for_comps.comps)

    return MetaSnapshot(
        schema=1,
        week=week,
        generated_at=datetime.now(timezone.utc),
        heroes=merged,
        comps=comps,
    )


# ---------------------------------------------------------------- normalisers
# Each upstream uses slightly different field names; we convert here so the
# aggregator deals with a single shape.


def _normalize_firestone_heroes(raw: Any) -> dict[str, HeroStat]:
    out: dict[str, HeroStat] = {}
    for h in raw.get("heroes", raw if isinstance(raw, list) else []):
        hid = h.get("heroCardId") or h.get("cardId") or h.get("id")
        if not hid:
            continue
        out[hid] = HeroStat(
            hero_id=hid,
            name=h.get("name", hid),
            avg_placement=float(h.get("averagePlacement") or h.get("avg_placement") or 4.5),
            pick_rate=float(h.get("popularity", 0)) / 100.0,
            tier=h.get("tier", "?"),
        )
    return out


def _normalize_hsreplay_heroes(raw: Any) -> dict[str, HeroStat]:
    out: dict[str, HeroStat] = {}
    series = raw.get("series", {}).get("data", raw) if isinstance(raw, dict) else raw
    for h in series if isinstance(series, list) else []:
        hid = h.get("hero_dbf_id") or h.get("hero_card_id") or h.get("id")
        if not hid:
            continue
        hid = str(hid)
        out[hid] = HeroStat(
            hero_id=hid,
            name=h.get("hero_name", hid),
            avg_placement=float(h.get("avg_final_placement", 4.5)),
            pick_rate=float(h.get("pick_rate", 0)),
            tier=h.get("tier", "?"),
        )
    return out


# ---------------------------------------------------------------- top-level


def load_snapshot(path: Path) -> MetaSnapshot:
    """Load a pre-aggregated snapshot delivered via content_sync."""
    return MetaSnapshot.model_validate_json(path.read_text(encoding="utf-8"))


async def live_aggregate(week: str, providers: list[MetaProvider] | None = None) -> MetaSnapshot:
    """Fetch fresh data from every provider and aggregate it.

    Used by the content repository's GitHub Actions, not the runtime client.
    """
    providers = providers or [FirestoneProvider(), HSReplayProvider(), CNCommunityProvider()]
    async with httpx.AsyncClient(follow_redirects=True) as client:
        results = []
        for p in providers:
            results.append(await p.fetch(client))
    return aggregate(results, week=week)


__all__ = [
    "AdvisorWeights",
    "CNCommunityProvider",
    "CompRecommendation",
    "FirestoneProvider",
    "HSReplayProvider",
    "HeroStat",
    "MetaProvider",
    "MetaSnapshot",
    "ProviderResult",
    "aggregate",
    "live_aggregate",
    "load_snapshot",
]
