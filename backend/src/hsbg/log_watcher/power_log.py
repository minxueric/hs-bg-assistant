"""Hearthstone Power.log watcher.

We don't try to ingest the entire log — only the small set of events that
matter for battlegrounds:

* ``GameState.DebugPrintGame`` — turn boundaries
* ``BATTLEGROUNDS_BATTLE_START`` / ``BATTLEGROUNDS_BATTLE_END`` — combat brackets
* ``ZONE`` changes on the player and opponent — board contents
* ``TAG_CHANGE`` for ``HEALTH`` / ``ATK`` / ``TAVERN_LEVEL`` / ``RESOURCES`` /
  ``HERO_LEVEL_UP``

The watcher emits high-level events (:class:`LogEvent`) on an asyncio queue;
:class:`StateMachine` consumes them to mutate the shared :class:`GameState`.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import AsyncIterator

logger = logging.getLogger(__name__)

# Subset of Power.log line shapes we actually care about. Each handler is a
# (regex, event factory) pair; order matters when patterns overlap.

_LINE_RE = re.compile(r"^D\s+(?P<ts>\d{2}:\d{2}:\d{2}\.\d+)\s+(?P<rest>.*)$")
_TURN_RE = re.compile(r"tag=TURN value=(?P<turn>\d+)")
_BATTLE_START_RE = re.compile(r"BACON_BATTLE_(?:START|BEGIN)")
_BATTLE_END_RE = re.compile(r"BACON_BATTLE_END")
_TAVERN_RE = re.compile(r"tag=PLAYER_TECH_LEVEL value=(?P<tier>\d+)")
_GOLD_RE = re.compile(r"tag=RESOURCES value=(?P<gold>\d+)")
_HP_RE = re.compile(r"tag=HEALTH value=(?P<hp>\d+).*entity=\[.*?cardId=(?P<card>[A-Z0-9_]+)")


class EventType(str, Enum):
    TURN_START = "TURN_START"
    BATTLE_START = "BATTLE_START"
    BATTLE_END = "BATTLE_END"
    TAVERN_LEVEL = "TAVERN_LEVEL"
    GOLD = "GOLD"
    HP = "HP"
    UNKNOWN = "UNKNOWN"


@dataclass(slots=True, frozen=True)
class LogEvent:
    type: EventType
    payload: dict[str, str | int]


def parse_line(line: str) -> LogEvent | None:
    """Best-effort parse: returns ``None`` for lines we don't care about."""
    m = _LINE_RE.match(line)
    if not m:
        return None
    body = m.group("rest")
    if (t := _TURN_RE.search(body)):
        return LogEvent(EventType.TURN_START, {"turn": int(t.group("turn"))})
    if _BATTLE_START_RE.search(body):
        return LogEvent(EventType.BATTLE_START, {})
    if _BATTLE_END_RE.search(body):
        return LogEvent(EventType.BATTLE_END, {})
    if (t := _TAVERN_RE.search(body)):
        return LogEvent(EventType.TAVERN_LEVEL, {"tier": int(t.group("tier"))})
    if (t := _GOLD_RE.search(body)):
        return LogEvent(EventType.GOLD, {"gold": int(t.group("gold"))})
    if (t := _HP_RE.search(body)):
        return LogEvent(EventType.HP, {"hp": int(t.group("hp")), "card": t.group("card")})
    return None


async def watch(path: Path, poll_interval: float = 0.5) -> AsyncIterator[LogEvent]:
    """Tail ``Power.log`` and yield parsed events.

    Implemented as a polling tail rather than ``inotify`` so it works on Win,
    macOS and Linux with the same code path.
    """
    pos = 0
    while True:
        try:
            if path.exists():
                size = path.stat().st_size
                if size < pos:
                    # File was rotated — restart from the top.
                    pos = 0
                if size > pos:
                    with path.open("r", encoding="utf-8", errors="ignore") as fh:
                        fh.seek(pos)
                        chunk = fh.read()
                        pos = fh.tell()
                    for line in chunk.splitlines():
                        event = parse_line(line)
                        if event is not None:
                            yield event
        except OSError as e:
            logger.debug("log read error: %s", e)
        await asyncio.sleep(poll_interval)


__all__ = ["EventType", "LogEvent", "parse_line", "watch"]
