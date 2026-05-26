"""Battle simulator.

A single :func:`simulate_battle` plays out one stochastic battle to completion;
:func:`monte_carlo` runs N copies with different seeds and aggregates win / tie
/ loss probabilities. All minion behavior is looked up at runtime from the
:class:`AbilityRegistry` so the engine does not need to change when new cards
or mechanics are released — content updates flow in via :mod:`content_sync`.

The implementation prioritises correctness for the small set of mechanics the
MVP DSL exposes (attack, deathrattle, divine shield, poisonous, reborn, taunt,
windfury, buff-on-event). It is *not* yet a 1:1 reproduction of Bob's Buddy;
the ``tests/golden_battles/`` corpus will grow alongside DSL coverage.
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass

from ..ability_registry import AbilityRegistry
from ..ability_registry.dsl import Trigger
from . import actions as action_dispatch
from .board import Board, Minion

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class BattleResult:
    """Single-battle outcome reported back to the advisor."""

    winner: int  # 0 = own player, 1 = opponent, -1 = tie
    damage: int  # damage the loser would take (own tier + surviving tier sum)


@dataclass(slots=True, frozen=True)
class BattleStats:
    """Aggregate result over N Monte Carlo simulations."""

    n: int
    win: float
    tie: float
    loss: float
    avg_damage_dealt: float
    avg_damage_taken: float
    lethal_rate: float  # P(opponent reaches 0 HP this combat)


# ---------------------------------------------------------------------- single
# battle


def simulate_battle(
    own: Board,
    opp: Board,
    registry: AbilityRegistry,
    rng: random.Random,
    max_iterations: int = 500,
) -> BattleResult:
    """Play out one battle to completion. Returns who won + lethality damage."""
    own = own.clone()
    opp = opp.clone()

    # Battlegrounds rule: side with fewer minions attacks first; tiebreak random.
    if len(own.alive()) < len(opp.alive()):
        attacker_side = 0
    elif len(opp.alive()) < len(own.alive()):
        attacker_side = 1
    else:
        attacker_side = rng.randint(0, 1)

    for _ in range(max_iterations):
        own_alive = own.alive()
        opp_alive = opp.alive()
        if not own_alive or not opp_alive:
            break
        if attacker_side == 0:
            _take_turn(own, opp, registry, rng)
        else:
            _take_turn(opp, own, registry, rng)
        attacker_side = 1 - attacker_side

    own_alive = own.alive()
    opp_alive = opp.alive()
    if own_alive and not opp_alive:
        damage = own.tavern_tier + sum(m.tier for m in own_alive)
        return BattleResult(winner=0, damage=damage)
    if opp_alive and not own_alive:
        damage = opp.tavern_tier + sum(m.tier for m in opp_alive)
        return BattleResult(winner=1, damage=damage)
    return BattleResult(winner=-1, damage=0)


def _take_turn(
    attacker_board: Board, defender_board: Board, registry: AbilityRegistry, rng: random.Random
) -> None:
    """Resolve a single attack."""
    alive = attacker_board.alive_indices()
    if not alive:
        return
    # Walk the cursor forward to the next living attacker.
    pos = attacker_board.next_attacker
    if pos >= len(attacker_board.minions) or not attacker_board.minions[pos].is_alive:
        pos = alive[0]
    attacker = attacker_board.minions[pos]

    # Pick a defender — taunts first, otherwise uniform random across enemies.
    defenders = defender_board.taunters() or defender_board.alive()
    if not defenders:
        return
    defender = rng.choice(defenders)

    _resolve_attack(attacker, defender, attacker_board, defender_board, registry, rng)

    # Advance the attack cursor (windfury minions get a second swing immediately).
    attacker.has_attacked_this_turn = True
    if attacker.windfury and attacker.is_alive and defender_board.alive():
        defenders = defender_board.taunters() or defender_board.alive()
        if defenders:
            second = rng.choice(defenders)
            _resolve_attack(attacker, second, attacker_board, defender_board, registry, rng)

    # Move to the next live attacker, wrapping around the board.
    new_alive = attacker_board.alive_indices()
    if new_alive:
        try:
            idx = new_alive.index(pos)
            attacker_board.next_attacker = new_alive[(idx + 1) % len(new_alive)]
        except ValueError:
            attacker_board.next_attacker = new_alive[0]


def _resolve_attack(
    attacker: Minion,
    defender: Minion,
    attacker_board: Board,
    defender_board: Board,
    registry: AbilityRegistry,
    rng: random.Random,
) -> None:
    """Deal simultaneous damage and process resulting deaths."""
    atk_dmg = attacker.attack
    def_dmg = defender.attack

    attacker_had_shield = attacker.divine_shield
    defender_had_shield = defender.divine_shield

    defender.take_damage(atk_dmg)
    attacker.take_damage(def_dmg)

    # Poisonous: if either side dealt damage to a non-shielded target, kill it.
    if attacker.poisonous and atk_dmg > 0 and not defender_had_shield:
        defender.health = 0
    if defender.poisonous and def_dmg > 0 and not attacker_had_shield:
        attacker.health = 0

    _fire_on_attack(attacker, attacker_board, defender_board, registry, rng)
    _process_deaths(attacker_board, defender_board, registry, rng)
    _process_deaths(defender_board, attacker_board, registry, rng)


# ---------------------------------------------------------------------- events


def _fire_on_attack(
    src: Minion,
    own: Board,
    opp: Board,
    registry: AbilityRegistry,
    rng: random.Random,
) -> None:
    ability = registry.get(src.card_id)
    if ability is None:
        return
    for trig in ability.triggers:
        if trig.on == "ON_ATTACK":
            _fire_trigger(trig, src, own, opp, rng)


def _process_deaths(
    own: Board,
    opp: Board,
    registry: AbilityRegistry,
    rng: random.Random,
) -> None:
    """Handle deathrattles, reborn, and friend-dies triggers for ``own``."""
    dead = own.remove_dead()
    for victim in dead:
        ability = registry.get(victim.card_id)
        if ability is not None:
            for trig in ability.triggers:
                if trig.on == "ON_DEATH":
                    _fire_trigger(trig, victim, own, opp, rng)
        # Reborn: resummon at 1 HP, once per battle.
        if victim.reborn and victim.triggers_used.get("REBORN", 0) == 0:
            reborn = victim.clone()
            reborn.health = 1
            reborn.max_health = 1
            reborn.reborn = False
            reborn.triggers_used["REBORN"] = 1
            if len(own.minions) < 7:
                own.minions.append(reborn)

    # Fire FRIENDLY_MINION_DIES on surviving friends.
    if dead:
        for survivor in list(own.minions):
            if not survivor.is_alive:
                continue
            ability = registry.get(survivor.card_id)
            if ability is None:
                continue
            for trig in ability.triggers:
                if trig.on != "FRIENDLY_MINION_DIES":
                    continue
                for victim in dead:
                    if not _filter_matches(trig, survivor, victim):
                        continue
                    _fire_trigger(trig, survivor, own, opp, rng)


def _filter_matches(trig: Trigger, owner: Minion, target: Minion) -> bool:
    f = trig.filter
    if f.race and target.race != f.race:
        return False
    if f.min_attack is not None and target.attack < f.min_attack:
        return False
    # Use object identity rather than ``instance_id`` because Minion clones may
    # share the default sentinel value.
    if f.not_self and target is owner:
        return False
    return True


def _fire_trigger(
    trig: Trigger, src: Minion, own: Board, opp: Board, rng: random.Random
) -> None:
    action_dispatch.execute(trig.do, src, own, opp, rng)


# ---------------------------------------------------------------------- MC


def monte_carlo(
    own: Board,
    opp: Board,
    registry: AbilityRegistry,
    n: int = 1000,
    seed: int | None = None,
) -> BattleStats:
    """Run ``n`` battles and aggregate stats."""
    base_seed = seed if seed is not None else random.SystemRandom().randrange(2**31)
    wins = ties = 0
    dmg_dealt = 0
    dmg_taken = 0
    lethal = 0
    opp_hp = opp.hp

    for i in range(n):
        rng = random.Random(base_seed + i)
        r = simulate_battle(own, opp, registry, rng)
        if r.winner == 0:
            wins += 1
            dmg_dealt += r.damage
            if r.damage >= opp_hp:
                lethal += 1
        elif r.winner == -1:
            ties += 1
        else:
            dmg_taken += r.damage

    losses = n - wins - ties
    return BattleStats(
        n=n,
        win=wins / n,
        tie=ties / n,
        loss=losses / n,
        avg_damage_dealt=dmg_dealt / n,
        avg_damage_taken=dmg_taken / n,
        lethal_rate=lethal / n,
    )


__all__ = [
    "BattleResult",
    "BattleStats",
    "monte_carlo",
    "simulate_battle",
]
