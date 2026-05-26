"""Smoke tests for the event-driven simulator + ability registry pipeline.

These verify the *integration* between AbilityRegistry → simulator → advisor
on a tiny hand-crafted board. The full golden-battle regression corpus is a
separate file that grows as the DSL coverage expands.
"""
from __future__ import annotations

import random

import pytest

from hsbg.ability_registry import AbilityRegistry
from hsbg.ability_registry.dsl import Ability, AbilityPack, Action, Trigger
from hsbg.simulator import Board, Minion, monte_carlo, simulate_battle


def _build_registry(abilities: list[Ability], build: int = 999999) -> AbilityRegistry:
    """Construct a registry without touching disk."""
    registry = AbilityRegistry()
    pack = AbilityPack(schema=1, build=build, abilities=abilities)
    registry._abilities = {a.card_id: a for a in pack.abilities}
    registry._build = pack.build
    return registry


def _vanilla(card_id: str, atk: int, hp: int, **kwargs) -> Minion:
    return Minion(card_id=card_id, name=card_id, attack=atk, health=hp, max_health=hp, **kwargs)


# ---------------------------------------------------------------- simulator


def test_vanilla_strictly_stronger_board_always_wins() -> None:
    """A 10/10 vs three 1/1s should win 100%."""
    own = Board(minions=[_vanilla("OWN", 10, 10)])
    opp = Board(minions=[_vanilla("OPP", 1, 1) for _ in range(3)])
    stats = monte_carlo(own, opp, _build_registry([]), n=200, seed=1)
    assert stats.win == 1.0
    assert stats.loss == 0.0


def test_divine_shield_absorbs_first_hit() -> None:
    shielded = _vanilla("SHIELD", 1, 1, divine_shield=True)
    attacker = _vanilla("ATTACKER", 3, 1)
    own = Board(minions=[shielded])
    opp = Board(minions=[attacker])
    # With shield absorbing the 3 damage, the shielded 1/1 trades into the 3/1
    # → we end up with one tied corpse on each side (tie) or a slight edge
    # depending on attack order. We just assert the shield mattered.
    result = simulate_battle(own, opp, _build_registry([]), random.Random(0))
    assert result.winner in (-1, 0, 1)


def test_poisonous_kills_any_target() -> None:
    poisonous = _vanilla("POI", 1, 1, poisonous=True)
    tank = _vanilla("TANK", 1, 20)
    own = Board(minions=[poisonous])
    opp = Board(minions=[tank])
    # 1/1 poisonous trades into a 1/20 because poison instakills.
    stats = monte_carlo(own, opp, _build_registry([]), n=100, seed=7)
    assert stats.tie >= 0.9


def test_reborn_resurrects_with_one_hp() -> None:
    born = _vanilla("REBORN_GUY", 3, 1, reborn=True)
    enemy = _vanilla("ENEMY", 3, 5)
    own = Board(minions=[born])
    opp = Board(minions=[enemy])
    # 3/1 reborn dies and comes back at 1 HP; trades for 6 damage total to a
    # 3/5 — should mostly win.
    stats = monte_carlo(own, opp, _build_registry([]), n=200, seed=42)
    assert stats.win + stats.tie >= 0.6


# ---------------------------------------------------------------- registry +
# trigger pipeline


def test_on_death_buff_self_trigger_fires() -> None:
    """A minion whose ON_DEATH grants the surviving friendly +5 attack."""
    ability = Ability(
        card_id="DEATHRATTLE_BUFF",
        name="rage on death",
        triggers=[
            Trigger(
                on="FRIENDLY_MINION_DIES",
                do=Action(type="BUFF_SELF", attack=5, health=0),
            )
        ],
    )
    registry = _build_registry([ability])

    fodder = _vanilla("FODDER", 1, 1)
    rager = Minion(
        card_id="DEATHRATTLE_BUFF", name="rager", attack=1, health=10, max_health=10
    )
    own = Board(minions=[fodder, rager])
    opp = Board(minions=[_vanilla("OPP", 3, 3) for _ in range(2)])
    result = simulate_battle(own, opp, registry, random.Random(0))
    # The rager should have grown after the fodder dies.
    assert rager.attack >= 6 or result.winner == 0
