"""JSON DSL for minion abilities.

A single ability JSON file looks like::

    {
      "card_id": "BG26_120",
      "name": "鬼灵食尸鬼",
      "triggers": [
        {
          "on": "FRIENDLY_MINION_DIES",
          "filter": { "race": "UNDEAD" },
          "do": { "type": "BUFF_SELF", "attack": 2, "health": 0 }
        }
      ],
      "tags": ["UNDEAD"]
    }

Or for the (rare) escape hatch::

    {
      "card_id": "BG_NEW_001",
      "name": "复杂新机制随从",
      "handler": "complex_new_mechanic:apply"
    }

This file defines the schema only; execution lives in :mod:`simulator`.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- actions

# All actions the simulator natively understands. New mechanics typically
# require only adding a new entry here AND a matching dispatch in
# ``simulator.actions``; no changes elsewhere.
ActionType = Literal[
    "BUFF_SELF",
    "BUFF_FRIENDLY",
    "BUFF_RANDOM_FRIENDLY",
    "SUMMON",
    "DEAL_DAMAGE",
    "GIVE_DIVINE_SHIELD",
    "GIVE_POISONOUS",
    "GIVE_TAUNT",
    "GIVE_REBORN",
    "GIVE_WINDFURY",
    "TRANSFORM",
    "KILL",
]


class Action(BaseModel):
    """A single primitive effect the simulator can execute."""

    type: ActionType
    attack: int = 0
    health: int = 0
    count: int = 1
    summon_card_id: str | None = None
    target: Literal["self", "friendly", "enemy", "random_friendly", "random_enemy"] | None = None


# ---------------------------------------------------------------- triggers

TriggerEvent = Literal[
    "ON_PLAY",
    "ON_DEATH",
    "ON_ATTACK",
    "ON_ATTACKED",
    "ON_TURN_START",
    "ON_TURN_END",
    "FRIENDLY_MINION_DIES",
    "FRIENDLY_MINION_SUMMONED",
    "FRIENDLY_MINION_ATTACKS",
    "AURA",  # passive — applied every recompute step
]


class TriggerFilter(BaseModel):
    """Conditions that must hold for a trigger to fire."""

    race: str | None = None  # e.g. "UNDEAD", "BEAST"
    min_attack: int | None = None
    not_self: bool = True  # by default, exclude self for FRIENDLY_X_DIES etc.


class Trigger(BaseModel):
    on: TriggerEvent
    filter: TriggerFilter = TriggerFilter()
    do: Action


# ---------------------------------------------------------------- ability

CardId = Annotated[str, Field(min_length=1)]


class Ability(BaseModel):
    """Declarative ability description for one minion."""

    card_id: CardId
    name: str
    triggers: list[Trigger] = []
    tags: list[str] = []
    # Escape hatch for the few abilities the DSL can't express. References a
    # plugin loaded from the content repository as ``module:function``.
    handler: str | None = None


class AbilityPack(BaseModel):
    """Whole content file — ``abilities.json`` for a build."""

    schema_version: int = Field(alias="schema", default=1)
    build: int
    abilities: list[Ability]
