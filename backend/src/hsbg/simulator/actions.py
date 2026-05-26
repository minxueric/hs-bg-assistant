"""Action executors for the ability DSL.

The simulator looks up triggers in :class:`AbilityRegistry` and then dispatches
each :class:`Action` through this module. Adding a new action type means:

1. Adding the literal to :data:`hsbg.ability_registry.dsl.ActionType`.
2. Adding a function here named ``_act_<TYPE>``.
3. Listing it in :data:`ACTIONS`.

Nothing else in the engine changes — content updates can introduce new
mechanics by just shipping new JSON (and, if needed, one entry here).
"""
from __future__ import annotations

import random
from typing import Callable

from ..ability_registry.dsl import Action
from .board import Board, Minion


ActionFn = Callable[[Action, Minion, Board, Board, random.Random], None]


def _grant_keyword(target: Minion, keyword: str) -> None:
    if keyword == "DIVINE_SHIELD":
        target.divine_shield = True
    elif keyword == "POISONOUS":
        target.poisonous = True
    elif keyword == "TAUNT":
        target.taunt = True
    elif keyword == "REBORN":
        target.reborn = True
    elif keyword == "WINDFURY":
        target.windfury = True


def _act_BUFF_SELF(act: Action, src: Minion, own: Board, opp: Board, rng: random.Random) -> None:
    src.attack += act.attack
    src.health += act.health
    src.max_health += act.health


def _act_BUFF_FRIENDLY(act: Action, src: Minion, own: Board, opp: Board, rng: random.Random) -> None:
    for m in own.iter_friendlies_of(src):
        m.attack += act.attack
        m.health += act.health
        m.max_health += act.health


def _act_BUFF_RANDOM_FRIENDLY(
    act: Action, src: Minion, own: Board, opp: Board, rng: random.Random
) -> None:
    candidates = [m for m in own.iter_friendlies_of(src)]
    if not candidates:
        return
    target = rng.choice(candidates)
    target.attack += act.attack
    target.health += act.health
    target.max_health += act.health


def _act_SUMMON(act: Action, src: Minion, own: Board, opp: Board, rng: random.Random) -> None:
    if not act.summon_card_id:
        return
    # The simulator uses a token registry to look up summon stat-lines so the
    # engine doesn't need to know about every summonable card directly.
    from .tokens import lookup_token

    tok = lookup_token(act.summon_card_id)
    if tok is None:
        return
    for _ in range(max(1, act.count)):
        if len(own.minions) >= 7:
            break
        own.minions.append(tok.clone())


def _act_DEAL_DAMAGE(
    act: Action, src: Minion, own: Board, opp: Board, rng: random.Random
) -> None:
    if act.target == "random_enemy":
        candidates = opp.alive()
        if not candidates:
            return
        candidates[rng.randrange(len(candidates))].take_damage(act.attack or 1)
    elif act.target == "enemy":
        for m in opp.alive():
            m.take_damage(act.attack or 1)


def _act_GIVE_DIVINE_SHIELD(act: Action, src: Minion, own, opp, rng) -> None:
    _grant_keyword(_resolve_target(act, src, own, rng), "DIVINE_SHIELD")


def _act_GIVE_POISONOUS(act: Action, src: Minion, own, opp, rng) -> None:
    _grant_keyword(_resolve_target(act, src, own, rng), "POISONOUS")


def _act_GIVE_TAUNT(act: Action, src: Minion, own, opp, rng) -> None:
    _grant_keyword(_resolve_target(act, src, own, rng), "TAUNT")


def _act_GIVE_REBORN(act: Action, src: Minion, own, opp, rng) -> None:
    _grant_keyword(_resolve_target(act, src, own, rng), "REBORN")


def _act_GIVE_WINDFURY(act: Action, src: Minion, own, opp, rng) -> None:
    _grant_keyword(_resolve_target(act, src, own, rng), "WINDFURY")


def _act_TRANSFORM(act: Action, src: Minion, own, opp, rng) -> None:
    # Used for "transform into golden" effects. ``act.summon_card_id`` points to
    # the post-transformation card; we keep position and divine-shield state.
    if not act.summon_card_id:
        return
    from .tokens import lookup_token

    tok = lookup_token(act.summon_card_id)
    if tok is None:
        return
    src.card_id = tok.card_id
    src.attack = tok.attack
    src.health = tok.health
    src.max_health = tok.max_health
    src.is_golden = tok.is_golden


def _act_KILL(act: Action, src: Minion, own: Board, opp: Board, rng: random.Random) -> None:
    target = _resolve_target(act, src, own, rng, opp_board=opp)
    if target is not None:
        target.divine_shield = False
        target.health = 0


def _resolve_target(
    act: Action,
    src: Minion,
    own: Board,
    rng: random.Random,
    opp_board: Board | None = None,
) -> Minion | None:
    """Map ``act.target`` to a concrete minion."""
    t = act.target or "self"
    if t == "self":
        return src
    if t == "friendly":
        cands = [m for m in own.iter_friendlies_of(src)]
        return cands[0] if cands else None
    if t == "random_friendly":
        cands = [m for m in own.iter_friendlies_of(src)]
        return rng.choice(cands) if cands else None
    if t == "enemy" and opp_board is not None:
        cands = opp_board.alive()
        return cands[0] if cands else None
    if t == "random_enemy" and opp_board is not None:
        cands = opp_board.alive()
        return rng.choice(cands) if cands else None
    return None


ACTIONS: dict[str, ActionFn] = {
    "BUFF_SELF": _act_BUFF_SELF,
    "BUFF_FRIENDLY": _act_BUFF_FRIENDLY,
    "BUFF_RANDOM_FRIENDLY": _act_BUFF_RANDOM_FRIENDLY,
    "SUMMON": _act_SUMMON,
    "DEAL_DAMAGE": _act_DEAL_DAMAGE,
    "GIVE_DIVINE_SHIELD": _act_GIVE_DIVINE_SHIELD,
    "GIVE_POISONOUS": _act_GIVE_POISONOUS,
    "GIVE_TAUNT": _act_GIVE_TAUNT,
    "GIVE_REBORN": _act_GIVE_REBORN,
    "GIVE_WINDFURY": _act_GIVE_WINDFURY,
    "TRANSFORM": _act_TRANSFORM,
    "KILL": _act_KILL,
}


def execute(action: Action, src: Minion, own: Board, opp: Board, rng: random.Random) -> None:
    """Look up and run a single action. Unknown types are conservatively skipped."""
    fn = ACTIONS.get(action.type)
    if fn is None:
        return
    fn(action, src, own, opp, rng)
