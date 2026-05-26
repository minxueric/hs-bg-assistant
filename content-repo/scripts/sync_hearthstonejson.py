"""Pull the latest HearthstoneJSON dumps into the content repo.

Discovers fresh build numbers via the HearthstoneJSON ``v1`` API index, then
materialises one ``cards.json`` per build under ``builds/<n>/`` and updates
``manifest.json`` accordingly. Designed to run from the content repo root
inside a GitHub Actions job.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "manifest.json"
BUILDS_DIR = REPO_ROOT / "builds"

LOCALE = "zhCN"
INDEX_URL = "https://api.hearthstonejson.com/v1/"
CARDS_URL_TMPL = "https://api.hearthstonejson.com/v1/{build}/{locale}/cards.json"


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def discover_known_builds(client: httpx.Client) -> list[int]:
    """Best-effort: list every build directory HearthstoneJSON publishes."""
    # The index endpoint returns an HTML listing; we look for "v1/<digits>/".
    resp = client.get(INDEX_URL, timeout=30)
    resp.raise_for_status()
    import re

    builds = sorted({int(m) for m in re.findall(r"/v1/(\d+)/", resp.text)})
    return builds


def fetch_cards(client: httpx.Client, build: int) -> bytes:
    url = CARDS_URL_TMPL.format(build=build, locale=LOCALE)
    logger.info("Fetching %s", url)
    resp = client.get(url, timeout=60)
    resp.raise_for_status()
    return resp.content


def load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return {
        "schema": 1,
        "signature": None,
        "generated_at": "",
        "builds": {},
        "meta_latest": {"week": "", "url": "", "sha256": "0" * 64},
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    BUILDS_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()

    with httpx.Client(follow_redirects=True) as client:
        builds = discover_known_builds(client)
        if not builds:
            logger.error("could not discover any builds — bailing out")
            return 1
        new_builds = [b for b in builds if str(b) not in manifest["builds"]]
        logger.info("Discovered %d builds, %d new", len(builds), len(new_builds))

        for build in new_builds:
            try:
                payload = fetch_cards(client, build)
            except httpx.HTTPError as e:
                logger.warning("skip %s: %s", build, e)
                continue
            build_dir = BUILDS_DIR / str(build)
            build_dir.mkdir(parents=True, exist_ok=True)
            cards_path = build_dir / "cards.json"
            cards_path.write_bytes(payload)
            digest = _sha256(payload)
            manifest["builds"][str(build)] = {
                "cards": {
                    "url": CARDS_URL_TMPL.format(build=build, locale=LOCALE),
                    "sha256": digest,
                },
                # Abilities + heroes start empty; community PRs fill them in.
                "abilities": {
                    "url": f"https://cdn.example.com/builds/{build}/abilities.json",
                    "sha256": "0" * 64,
                },
                "heroes": {
                    "url": f"https://cdn.example.com/builds/{build}/heroes.json",
                    "sha256": "0" * 64,
                },
            }

    manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("manifest now lists %d builds", len(manifest["builds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
