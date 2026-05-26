"""Aggregate weekly meta snapshot from multiple sources.

This script is the offline equivalent of the in-app :mod:`meta_provider`: it
calls each provider, weights their results, and writes a single
``meta/<ISO_WEEK>/snapshot.json`` for the assistant to download via
``content_sync``. Designed to run inside the content repo's GitHub Actions.

To avoid coupling Actions to the backend repo we keep this script
self-contained: the aggregation math is duplicated here in a simplified form.
"""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
META_DIR = REPO_ROOT / "meta"

PROVIDER_WEIGHTS = {"firestone": 0.45, "hsreplay": 0.35, "cn_community": 0.20}


def iso_week_id(now: datetime) -> str:
    year, week, _ = now.isocalendar()
    return f"{year}-W{week:02d}"


def fetch_firestone() -> dict[str, dict]:
    """Stub: return empty until the production URL is wired in."""
    return {}


def fetch_hsreplay() -> dict[str, dict]:
    return {}


def fetch_cn_community() -> dict[str, dict]:
    return {}


def aggregate(*provider_data: tuple[str, dict[str, dict]]) -> dict[str, dict]:
    """Weighted average of avg_placement + max(play_rate) across providers."""
    heroes: dict[str, dict] = {}
    for name, data in provider_data:
        weight = PROVIDER_WEIGHTS.get(name, 0.0)
        for hero_id, stat in data.items():
            agg = heroes.setdefault(
                hero_id,
                {
                    "tier": 0.0,
                    "avg_placement": 0.0,
                    "play_rate": 0.0,
                    "_total_weight": 0.0,
                },
            )
            agg["tier"] += stat.get("tier", 3) * weight
            agg["avg_placement"] += stat.get("avg_placement", 4.5) * weight
            agg["play_rate"] = max(agg["play_rate"], stat.get("play_rate", 0.0))
            agg["_total_weight"] += weight
    # Normalise.
    for hero_id, agg in heroes.items():
        w = agg.pop("_total_weight") or 1.0
        agg["tier"] = round(agg["tier"] / w)
        agg["avg_placement"] = round(agg["avg_placement"] / w, 2)
    return heroes


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    week = iso_week_id(datetime.now(timezone.utc))
    out_dir = META_DIR / week
    out_dir.mkdir(parents=True, exist_ok=True)

    data = aggregate(
        ("firestone", fetch_firestone()),
        ("hsreplay", fetch_hsreplay()),
        ("cn_community", fetch_cn_community()),
    )

    snapshot = {
        "schema": 1,
        "week": week,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "advisor_weights": {
            "winrate_weight": 0.65,
            "meta_weight": 0.25,
            "heuristic_weight": 0.10,
        },
        "heroes": data,
        "comps": [],
    }
    out = out_dir / "snapshot.json"
    out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("wrote %s (%d heroes)", out, len(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
