"""Strategy advisor.

Given the current game state and the latest meta snapshot, produces ranked
suggestions for the player:

* **Per-shop scoring** — for each minion in the tavern, weight (buy / pass /
  triple-priority) using meta tier + battle simulation deltas.
* **Tavern upgrade vs reroll vs hold** — at the macro level, pick the highest
  expected-placement action given gold and curve.

All weights live in the :class:`MetaSnapshot` (which itself ships in the
content repository) so balance changes follow the live patch cycle without
needing a new release of the assistant.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable

from ..ability_registry import AbilityRegistry
from ..meta_provider import HeroStat, MetaSnapshot
from ..simulator import Board, Minion, monte_carlo

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------- suggestions


@dataclass(slots=True, frozen=True)
class Suggestion:
    """A single ranked piece of advice surfaced to the player."""

    priority: str  # "high", "med", "low"
    text: str
    kind: str  # "buy" | "sell" | "triple" | "upgrade" | "reroll" | "freeze" | "hero"
    target_card_id: str | None = None
    score: float = 0.0


# ---------------------------------------------------------------- scorer


class Advisor:
    """Stateless ranker — call :meth:`score_actions` each time state changes."""

    def __init__(self, registry: AbilityRegistry, meta: MetaSnapshot | None = None) -> None:
        self.registry = registry
        self.meta = meta

    # ------------------------------------------------- public

    def score_actions(
        self,
        own_board: Board,
        shop: list[Minion],
        hand: list[Minion],
        gold: int,
        opponent_board: Board | None = None,
    ) -> list[Suggestion]:
        """Return ranked suggestions for the current turn."""
        suggestions: list[Suggestion] = []
        suggestions.extend(self._triple_opportunities(own_board, shop, hand))
        suggestions.extend(self._buy_recommendations(own_board, shop, opponent_board, gold))
        suggestions.extend(self._macro_actions(own_board, gold))

        # Sort by score descending, then map a coarse priority bucket.
        suggestions.sort(key=lambda s: s.score, reverse=True)
        return suggestions[:6]

    # ------------------------------------------------- triples

    def _triple_opportunities(
        self,
        own_board: Board,
        shop: list[Minion],
        hand: list[Minion],
    ) -> Iterable[Suggestion]:
        """Surface near-triple situations (have 2 of X, buy 3rd from shop)."""
        counts: dict[str, int] = {}
        for m in list(own_board.minions) + list(hand):
            if not m.is_golden:
                counts[m.card_id] = counts.get(m.card_id, 0) + 1
        for shop_minion in shop:
            if counts.get(shop_minion.card_id, 0) >= 2:
                yield Suggestion(
                    priority="high",
                    kind="triple",
                    target_card_id=shop_minion.card_id,
                    text=f"三连机会：买入 {shop_minion.name or shop_minion.card_id} 完成三连",
                    score=10.0,
                )

    # ------------------------------------------------- buys

    def _buy_recommendations(
        self,
        own_board: Board,
        shop: list[Minion],
        opponent_board: Board | None,
        gold: int,
    ) -> Iterable[Suggestion]:
        """For each affordable shop minion, simulate winrate gain if we buy."""
        affordable = [m for m in shop if 3 <= gold]  # tavern minion cost = 3
        if not affordable or opponent_board is None:
            return

        base = monte_carlo(own_board, opponent_board, self.registry, n=200, seed=42).win

        for cand in affordable:
            if len(own_board.minions) >= 7:
                continue
            hypothetical = own_board.clone()
            hypothetical.minions.append(cand.clone())
            wr = monte_carlo(hypothetical, opponent_board, self.registry, n=200, seed=42).win
            delta = wr - base
            score = delta * 100 + self._meta_bonus(cand)
            if score <= 0:
                continue
            prio = "high" if score >= 8 else "med" if score >= 3 else "low"
            yield Suggestion(
                priority=prio,
                kind="buy",
                target_card_id=cand.card_id,
                text=(
                    f"建议买入 {cand.name or cand.card_id}：胜率 "
                    f"+{delta * 100:.1f}%（{base * 100:.0f}% → {wr * 100:.0f}%）"
                ),
                score=score,
            )

    # ------------------------------------------------- macro

    def _macro_actions(self, own_board: Board, gold: int) -> Iterable[Suggestion]:
        """Pure-economy recommendations that don't need a sim run."""
        # Upgrade-curve guidance — encourage moving to the next tier when the
        # gold makes the discounted upgrade trivially cheaper than another turn.
        if own_board.tavern_tier < 6:
            next_tier_cost_rough = max(0, (own_board.tavern_tier + 1) - 1) * 1
            if gold >= next_tier_cost_rough + 3:
                yield Suggestion(
                    priority="med",
                    kind="upgrade",
                    text=f"建议升 {own_board.tavern_tier + 1} 本：金币 {gold} 足以升级后再补一张",
                    score=4.0,
                )
        if gold >= 1 and not own_board.minions:
            yield Suggestion(
                priority="med",
                kind="reroll",
                text="场上空牌：刷新寻找开局核心",
                score=3.0,
            )

    # ------------------------------------------------- helpers

    def _meta_bonus(self, m: Minion) -> float:
        """Add a small bonus based on the meta tier of the source card / hero."""
        if self.meta is None:
            return 0.0
        hero_stat: HeroStat | None = self.meta.heroes.get(m.card_id)
        if hero_stat is None:
            return 0.0
        # Tier 1 (strongest) → +5, Tier 5 (weakest) → +1.
        return max(0.0, 6.0 - hero_stat.tier)


__all__ = ["Advisor", "Suggestion"]
