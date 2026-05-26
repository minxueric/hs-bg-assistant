"""PR gate: validate every ``abilities.json`` in the content repo.

Walks ``<root>/<build>/abilities.json``, parses each one with the same Pydantic
schema the runtime uses, and emits a compact report. Non-zero exit code means
the PR cannot be merged.

Usage::

    python scripts/validate_abilities_dsl.py content/builds
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from hsbg.ability_registry.dsl import AbilityPack

logger = logging.getLogger(__name__)


def validate_dir(root: Path) -> int:
    failed = 0
    files = sorted(root.glob("*/abilities.json"))
    if not files:
        logger.warning("no abilities.json files found under %s", root)
        return 0
    for path in files:
        try:
            AbilityPack.model_validate_json(path.read_text(encoding="utf-8"))
            logger.info("OK   %s", path)
        except Exception as e:
            logger.error("FAIL %s: %s", path, e)
            failed += 1
    return failed


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if len(sys.argv) != 2:
        print("usage: validate_abilities_dsl.py <content-builds-dir>", file=sys.stderr)
        return 2
    return 1 if validate_dir(Path(sys.argv[1])) > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
