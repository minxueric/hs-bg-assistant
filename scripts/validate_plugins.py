"""PR gate: run the sandbox source-scan on every plugin file.

Mirrors the runtime check inside :mod:`hsbg.ability_registry`: refuses any
plugin that imports a banned module or accesses a dunder attribute. Walks
``<root>/<build>/plugins/*.py``.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from hsbg.ability_registry import _check_plugin_source

logger = logging.getLogger(__name__)


def validate_dir(root: Path) -> int:
    failed = 0
    files = sorted(root.glob("*/plugins/*.py"))
    if not files:
        logger.info("no plugin files to validate under %s", root)
        return 0
    for path in files:
        try:
            _check_plugin_source(path)
            logger.info("OK   %s", path)
        except Exception as e:
            logger.error("FAIL %s: %s", path, e)
            failed += 1
    return failed


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if len(sys.argv) != 2:
        print("usage: validate_plugins.py <content-builds-dir>", file=sys.stderr)
        return 2
    return 1 if validate_dir(Path(sys.argv[1])) > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
