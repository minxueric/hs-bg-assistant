"""Board / minion data model used by the battle simulator.

These dataclasses are *runtime* state — distinct from the static :class:`Card`
records loaded by :mod:`card_db`. A :class:`Minion` is a single instance on a
board (so two copies of the same card give two minions with independent HP,
buffs, divine shield charges, etc.).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable


@dataclass(slots=True)
class Minion:
    """A single minion on a battleground board.

    Keywords are tracked as a small set of booleans because the hot path reads
    them constantly and a real ``set[str]`` is measurably slower in the inner
    loop. New keywords should be added here *and* in the engine's keyword-set
    helpers below.
    """

    card_id: str
    name: str = ""
    attack: int = 0
    health: int = 0
    max_health: int = 0
    race: str | None = None
    tier: int = 1
    is_golden: bool = False

    taunt: bool = False
    divine_shield: bool = False
    poisonous: bool = False
    reborn: bool = False
    windfury: bool = False
    has_attacked_this_turn: bool = False  # for windfury bookkeeping

    # Per-battle counters consumed by triggers like reborn-once.
    triggers_used: dict[str, int] = field(default_factory=dict)

    # Stable identity so we can dedupe references in event payloads.
    instance_id: int = 0

    @property
    def is_alive(self) -> bool:
        return self.health > 0

    def take_damage(self, amount: int) -> int:
        """Apply ``amount`` damage respecting divine shield. Returns damage dealt."""
        if amount <= 0:
            return 0
        if self.divine_shield:
            self.divine_shield = False
            return 0
        self.health -= amount
        return amount

    def clone(self) -> "Minion":
        return Minion(
            card_id=self.card_id,
            name=self.name,
            attack=self.attack,
            health=self.health,
            max_health=self.max_health,
            race=self.race,
            tier=self.tier,
            is_golden=self.is_golden,
            taunt=self.taunt,
            divine_shield=self.divine_shield,
            poisonous=self.poisonous,
            reborn=self.reborn,
            windfury=self.windfury,
            has_attacked_this_turn=self.has_attacked_this_turn,
            triggers_used=dict(self.triggers_used),
            instance_id=self.instance_id,
        )


@dataclass(slots=True)
class Board:
    """One side of the battle.

    Positionally ordered (index 0 = leftmost). Battlegrounds attack order is
    "leftmost still-alive next-attacker pointer", so we track a cursor.
    """

    minions: list[Minion] = field(default_factory=list)
    hero_id: str = ""
    tavern_tier: int = 1
    hp: int = 30
    armor: int = 0
    next_attacker: int = 0  # index into ``minions`` (after pruning the dead)

    def alive(self) -> list[Minion]:
        return [m for m in self.minions if m.is_alive]

    def alive_indices(self) -> list[int]:
        return [i for i, m in enumerate(self.minions) if m.is_alive]

    def has_taunt(self) -> bool:
        return any(m.taunt and m.is_alive for m in self.minions)

    def taunters(self) -> list[Minion]:
        return [m for m in self.minions if m.taunt and m.is_alive]

    def clone(self) -> "Board":
        return Board(
            minions=[m.clone() for m in self.minions],
            hero_id=self.hero_id,
            tavern_tier=self.tavern_tier,
            hp=self.hp,
            armor=self.armor,
            next_attacker=self.next_attacker,
        )

    def remove_dead(self) -> list[Minion]:
        """Drop dead minions from the layout and return them in death order."""
        dead = [m for m in self.minions if not m.is_alive]
        self.minions = [m for m in self.minions if m.is_alive]
        # Cursor may have walked past the end after deaths — wrap.
        if self.minions and self.next_attacker >= len(self.minions):
            self.next_attacker %= len(self.minions)
        return dead

    def iter_friendlies_of(self, m: Minion) -> Iterable[Minion]:
        for other in self.minions:
            if other is not m and other.is_alive:
                yield other
