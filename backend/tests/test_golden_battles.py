"""Golden-battle regression suite.

Each ``golden_battles/*.json`` file describes one battle and the win/tie/loss
expectations it should produce.  Failing this suite means either:

* a code change altered the simulator's behavior in a way that's visible from
  the outside — re-run the case manually, update the expected band, and
  document why, **or**
* a content update introduced an effect that's no longer matched correctly
  by the engine, in which case the fix lives in the content repo.

This is how we keep "胜率预测必须实时反映最新游戏更新" honest.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from hsbg.ability_registry import AbilityRegistry
from hsbg.simulator import Board, Minion, monte_carlo

GOLDEN_DIR = Path(__file__).parent / "golden_battles"


def _to_minion(d: dict) -> Minion:
    return Minion(
        card_id=d["card_id"],
        name=d.get("name", ""),
        attack=d.get("attack", 0),
        health=d.get("health", 0),
        max_health=d.get("max_health", d.get("health", 0)),
        race=d.get("race"),
        tier=d.get("tier", 1),
        is_golden=d.get("is_golden", False),
        taunt=d.get("taunt", False),
        divine_shield=d.get("divine_shield", False),
        poisonous=d.get("poisonous", False),
        reborn=d.get("reborn", False),
        windfury=d.get("windfury", False),
    )


def _to_board(d: dict) -> Board:
    return Board(
        minions=[_to_minion(m) for m in d.get("minions", [])],
        hero_id=d.get("hero_id", ""),
        tavern_tier=d.get("tavern_tier", 1),
        hp=d.get("hp", 30),
    )


@pytest.mark.parametrize("path", sorted(GOLDEN_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_golden_battle(path: Path) -> None:
    spec = json.loads(path.read_text(encoding="utf-8"))
    own = _to_board(spec["own"])
    opp = _to_board(spec["opp"])
    registry = AbilityRegistry()  # vanilla — golden tests need only base rules
    stats = monte_carlo(own, opp, registry, n=500, seed=12345)

    expected = spec["expected"]
    if "min_win" in expected:
        assert stats.win >= expected["min_win"], f"{path.name}: win {stats.win:.2f} < {expected['min_win']}"
    if "max_win" in expected:
        assert stats.win <= expected["max_win"], f"{path.name}: win {stats.win:.2f} > {expected['max_win']}"
    if "min_tie" in expected:
        assert stats.tie >= expected["min_tie"], f"{path.name}: tie {stats.tie:.2f} < {expected['min_tie']}"
    if "min_tie_or_better" in expected:
        no_loss = stats.win + stats.tie
        assert no_loss >= expected["min_tie_or_better"], (
            f"{path.name}: tie-or-better {no_loss:.2f} < {expected['min_tie_or_better']}"
        )
    if "min_loss" in expected:
        assert stats.loss >= expected["min_loss"], (
            f"{path.name}: loss {stats.loss:.2f} < {expected['min_loss']}"
        )
