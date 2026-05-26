"""Token (summoned-minion) registry.

When a deathrattle / battlecry / transform creates a new minion, the simulator
looks up its stat-line here rather than baking summon stats into action code.
The registry is populated by the engine at boot from the active card_db so
content updates flow through automatically.
"""
from __future__ import annotations

from .board import Minion

_TOKENS: dict[str, Minion] = {}


def register_token(template: Minion) -> None:
    """Register or replace a token by ``card_id``."""
    _TOKENS[template.card_id] = template


def register_tokens(templates: list[Minion]) -> None:
    for t in templates:
        register_token(t)


def lookup_token(card_id: str) -> Minion | None:
    return _TOKENS.get(card_id)


def clear() -> None:
    """Reset the registry. Used when switching content packs (build update)."""
    _TOKENS.clear()
