"""Backend entry-point.

Boot sequence (mirrors the architecture diagram in the plan):

    detect_build() → content_sync.ensure() → load card_db + ability_registry +
    meta → start log_watcher → start ws_server → periodically refresh content.

Run as::

    python -m hsbg                     # uses default cache/log paths
    hsbg --port 8765                   # CLI entry shipped by pyproject.toml
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import typer
import uvicorn

from .ability_registry import AbilityRegistry
from .advisor import Advisor
from .card_db import load_local
from .content_sync import ContentSync, ContentSyncError, DEFAULT_MANIFEST_URL
from .meta_provider import load_snapshot
from .state_tracker import GameState
from .version_detector import detect_build
from .ws_server import Broadcaster, StatusPayload, create_app

logger = logging.getLogger(__name__)

DEFAULT_CACHE = Path.home() / ".hsbg-assistant" / "content"
REFRESH_INTERVAL_SECONDS = 30 * 60  # check upstream every 30 minutes

app = typer.Typer(help="Hearthstone Battlegrounds Assistant backend")


# ---------------------------------------------------------------------------- boot


async def _bootstrap(
    cache_dir: Path,
    manifest_url: str,
) -> tuple[AbilityRegistry, Advisor, StatusPayload]:
    """Run detect → sync → load and return the ready-to-serve components."""
    build = detect_build()
    detected_build = build.build if build else None
    logger.info("Detected build: %s", detected_build)

    async with ContentSync(cache_dir=cache_dir, manifest_url=manifest_url) as sync:
        try:
            paths = await sync.ensure(detected_build)
        except ContentSyncError as e:
            logger.error("Initial sync failed, attempting rollback: %s", e)
            previous = sync.rollback_to_previous(detected_build or 0)
            if previous is None:
                raise
            paths = await sync.ensure(previous)

    # Load card data through the existing loader (file path → CardDB).
    card_db = load_local(paths.cards)
    logger.info("Card DB: %d cards", len(card_db))

    registry = AbilityRegistry()
    registry.load(paths.abilities, paths.plugins_dir)

    snapshot = load_snapshot(paths.meta) if paths.meta is not None else None
    advisor = Advisor(registry=registry, meta=snapshot)

    status = StatusPayload(
        build=paths.build,
        meta_week=snapshot.week if snapshot else None,
        last_synced_at=datetime.now(timezone.utc),
        online=True,
    )
    return registry, advisor, status


# ---------------------------------------------------------------------------- loops


async def _refresh_loop(
    broadcaster: Broadcaster,
    cache_dir: Path,
    manifest_url: str,
    state: GameState,
) -> None:
    """Periodically re-sync content so the live game patch flows in by itself."""
    while True:
        await asyncio.sleep(REFRESH_INTERVAL_SECONDS)
        if state.in_combat:
            # Don't disrupt a battle by swapping registries mid-fight.
            continue
        try:
            logger.info("Periodic content refresh starting")
            build = detect_build()
            async with ContentSync(cache_dir=cache_dir, manifest_url=manifest_url) as sync:
                paths = await sync.ensure(build.build if build else None)
            snapshot = load_snapshot(paths.meta) if paths.meta else None
            await broadcaster.publish(
                "status",
                StatusPayload(
                    build=paths.build,
                    meta_week=snapshot.week if snapshot else None,
                    last_synced_at=datetime.now(timezone.utc),
                    online=True,
                ).model_dump(mode="json"),
            )
        except Exception as e:  # pragma: no cover - resilience path
            logger.warning("Periodic refresh failed: %s", e)
            await broadcaster.publish(
                "status",
                {"build": None, "meta_week": None, "last_synced_at": None, "online": False},
            )


# ---------------------------------------------------------------------------- CLI


@app.command()
def serve(
    host: str = "127.0.0.1",
    port: int = 8765,
    cache_dir: Path = DEFAULT_CACHE,
    manifest_url: str = DEFAULT_MANIFEST_URL,
    log_level: str = "INFO",
) -> None:
    """Start the backend HTTP/WebSocket service."""
    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    broadcaster = Broadcaster()
    state = GameState()

    @asynccontextmanager
    async def lifespan(_app):
        try:
            _registry, _advisor, status = await _bootstrap(cache_dir, manifest_url)
            await broadcaster.publish("status", status.model_dump(mode="json"))
        except Exception as e:
            logger.exception("bootstrap failed: %s", e)
            await broadcaster.publish(
                "status",
                {
                    "build": None,
                    "meta_week": None,
                    "last_synced_at": None,
                    "online": False,
                },
            )
        refresh_task = asyncio.create_task(
            _refresh_loop(broadcaster, cache_dir, manifest_url, state)
        )
        try:
            yield
        finally:
            refresh_task.cancel()

    fastapi_app = create_app(broadcaster, lifespan=lifespan)

    uvicorn.run(fastapi_app, host=host, port=port, log_level=log_level.lower())


def main() -> None:  # pragma: no cover - thin entry shim
    app()


if __name__ == "__main__":  # pragma: no cover
    main()


__all__ = ["app", "main", "serve"]
