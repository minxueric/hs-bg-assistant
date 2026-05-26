"""Card database loader.

Loads the static card definitions used to look up battlegrounds minions by
their dbf id / card id. The data is fetched from HearthstoneJSON on first run
and cached locally as JSON.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

# HearthstoneJSON publishes localized card data dumps. We use zhCN by default to
# match Chinese-language clients but fall back to enUS when needed.
DEFAULT_LOCALE = "zhCN"
HEARTHSTONE_JSON_URL = "https://api.hearthstonejson.com/v1/latest/{locale}/cards.json"


@dataclass(slots=True)
class Card:
    """Light-weight in-memory representation of a card.

    Only the fields relevant to battlegrounds simulation/advice are kept; the
    raw HearthstoneJSON payload contains many more attributes that we do not
    need on the hot path.
    """

    dbf_id: int
    card_id: str
    name: str
    cost: int = 0
    attack: int = 0
    health: int = 0
    race: str | None = None
    is_battlegrounds: bool = False
    tech_level: int | None = None  # tavern tier (BG-specific)
    is_minion: bool = False
    is_hero: bool = False
    mechanics: list[str] = field(default_factory=list)


class CardDB:
    """Indexed read-only card catalogue."""

    def __init__(self, cards: list[Card]):
        self._by_dbf: dict[int, Card] = {c.dbf_id: c for c in cards}
        self._by_card_id: dict[str, Card] = {c.card_id: c for c in cards}
        self._by_name: dict[str, Card] = {c.name: c for c in cards}

    def __len__(self) -> int:
        return len(self._by_dbf)

    def by_dbf(self, dbf_id: int) -> Card | None:
        return self._by_dbf.get(dbf_id)

    def by_card_id(self, card_id: str) -> Card | None:
        return self._by_card_id.get(card_id)

    def by_name(self, name: str) -> Card | None:
        return self._by_name.get(name)

    def battlegrounds_minions(self) -> list[Card]:
        return [c for c in self._by_dbf.values() if c.is_battlegrounds and c.is_minion]


def _parse_cards(raw: list[dict]) -> list[Card]:
    cards: list[Card] = []
    for entry in raw:
        card_type = entry.get("type", "")
        is_bg = bool(entry.get("battlegroundsPremiumDbfId")) or entry.get(
            "isBattlegroundsPoolMinion", False
        )
        cards.append(
            Card(
                dbf_id=entry.get("dbfId", 0),
                card_id=entry.get("id", ""),
                name=entry.get("name", ""),
                cost=entry.get("cost", 0),
                attack=entry.get("attack", 0),
                health=entry.get("health", 0),
                race=entry.get("race"),
                is_battlegrounds=is_bg,
                tech_level=entry.get("techLevel"),
                is_minion=card_type == "MINION",
                is_hero=card_type == "HERO",
                mechanics=list(entry.get("mechanics", [])),
            )
        )
    return cards


async def fetch_remote(locale: str = DEFAULT_LOCALE) -> list[dict]:
    """Download the latest card dump from HearthstoneJSON."""
    url = HEARTHSTONE_JSON_URL.format(locale=locale)
    logger.info("Fetching card data from %s", url)
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.json()


def load_local(path: Path) -> CardDB:
    """Load a cached card dump from disk."""
    logger.info("Loading card data from %s", path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    return CardDB(_parse_cards(raw))


async def load_or_fetch(cache_path: Path, locale: str = DEFAULT_LOCALE) -> CardDB:
    """Load from cache if present, otherwise fetch from the network and persist."""
    if cache_path.exists():
        return load_local(cache_path)
    raw = await fetch_remote(locale)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return CardDB(_parse_cards(raw))
