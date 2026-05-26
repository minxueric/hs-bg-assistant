"""In-process game state shared between log_watcher → advisor → ws_server."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..simulator import Board, Minion


@dataclass(slots=True)
class OpponentInfo:
    """Last-seen state of a single opponent in the lobby."""

    player_id: str
    hero_id: str = ""
    last_seen_turn: int = 0
    last_known_board: Board = field(default_factory=Board)


@dataclass(slots=True)
class GameState:
    """Whole-lobby state mirrored from log events.

    The :class:`hsbg.log_watcher.PowerLogWatcher` mutates this in place; the
    advisor and ws_server read snapshots of it.
    """

    turn: int = 0
    tavern_tier: int = 1
    gold: int = 3
    hero_id: str = ""
    hp: int = 30
    armor: int = 0

    own_board: Board = field(default_factory=Board)
    own_hand: list[Minion] = field(default_factory=list)
    shop: list[Minion] = field(default_factory=list)

    opponent_id: str | None = None
    opponents: dict[str, OpponentInfo] = field(default_factory=dict)

    # Always populated when an event mutates state — used for staleness UI.
    last_event_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    in_combat: bool = False  # True between BATTLE_START and BATTLE_END
    game_active: bool = False  # True from game start to game over


__all__ = ["GameState", "OpponentInfo"]
