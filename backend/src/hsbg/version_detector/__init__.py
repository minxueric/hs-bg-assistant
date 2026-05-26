"""Game version detection.

Identifies the running Hearthstone client's build number so that the content
sync layer can pull the matching cards/abilities/heroes data pack.

Detection sources (in order of preference):
  1. `.build.info` inside the Hearthstone install root (CSV; field "Version")
  2. `Hearthstone_Data/buildinfo` (newer clients, plain text "version=...")
  3. `BuildNumber=` line at the head of the most recent `Power.log`
  4. Explicit override (e.g. user setting / env var HSBG_FORCE_BUILD)

We never reach into game memory or read protected files — only public locations
on disk that the user owns. If everything fails we return ``None`` and the rest
of the system falls back to "latest known good" content.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(slots=True, frozen=True)
class GameBuild:
    """Identifies a specific Hearthstone client release."""

    build: int
    patch: str | None = None  # e.g. "28.0.3"; optional / best-effort
    source: str = "unknown"  # which detector populated this record
    detected_at: datetime = datetime.now(timezone.utc)


_DEFAULT_INSTALL_PATHS = [
    # Windows
    Path("C:/Program Files (x86)/Hearthstone"),
    Path("C:/Program Files/Hearthstone"),
    # macOS
    Path("/Applications/Hearthstone"),
    Path.home() / "Applications/Hearthstone",
]

# Power.log lives under different prefixes on Win vs macOS
_DEFAULT_LOG_DIRS = [
    Path.home() / "AppData/Local/Blizzard/Hearthstone/Logs",  # Windows
    Path.home() / "Library/Logs/Blizzard/Hearthstone",  # macOS
]

_BUILD_LINE_RE = re.compile(r"BuildNumber\s*=\s*(\d+)", re.IGNORECASE)
_BUILDINFO_VERSION_RE = re.compile(r"version\s*=\s*([\d.]+)", re.IGNORECASE)


def _detect_from_build_info(install_dir: Path) -> GameBuild | None:
    """Parse Blizzard's `.build.info` CSV (header row + values row).

    Layout example::

        Branch!STRING:0|Active!DEC:1|Build Key!HEX:16|...|Version!STRING:0
        us|1|abcdef|...|28.0.3.182456
    """
    p = install_dir / ".build.info"
    if not p.exists():
        return None
    try:
        text = p.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
        if len(text) < 2:
            return None
        headers = [h.split("!")[0].strip() for h in text[0].split("|")]
        values = text[1].split("|")
        row = dict(zip(headers, values))
        version = row.get("Version") or row.get("version")
        if not version:
            return None
        # Version looks like "28.0.3.182456" — build is the last dotted token.
        parts = version.split(".")
        build = int(parts[-1])
        patch = ".".join(parts[:-1]) if len(parts) > 1 else None
        return GameBuild(build=build, patch=patch, source=str(p))
    except (OSError, ValueError, IndexError) as e:
        logger.debug("failed to parse %s: %s", p, e)
        return None


def _detect_from_buildinfo_txt(install_dir: Path) -> GameBuild | None:
    """Parse the newer ``Hearthstone_Data/buildinfo`` plain-text file."""
    p = install_dir / "Hearthstone_Data" / "buildinfo"
    if not p.exists():
        return None
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
        m = _BUILDINFO_VERSION_RE.search(text)
        if not m:
            return None
        parts = m.group(1).split(".")
        return GameBuild(
            build=int(parts[-1]),
            patch=".".join(parts[:-1]) if len(parts) > 1 else None,
            source=str(p),
        )
    except (OSError, ValueError) as e:
        logger.debug("failed to parse %s: %s", p, e)
        return None


def _detect_from_power_log(log_dir: Path) -> GameBuild | None:
    """Parse the ``BuildNumber=`` header at the top of the most recent Power.log."""
    if not log_dir.exists():
        return None
    candidates = sorted(
        log_dir.glob("**/Power.log"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    for log in candidates:
        try:
            with log.open("r", encoding="utf-8", errors="ignore") as fh:
                # The header sits within the first ~50 lines
                for _ in range(50):
                    line = fh.readline()
                    if not line:
                        break
                    m = _BUILD_LINE_RE.search(line)
                    if m:
                        return GameBuild(build=int(m.group(1)), source=str(log))
        except OSError as e:
            logger.debug("failed to read %s: %s", log, e)
            continue
    return None


def detect_build(
    install_dirs: list[Path] | None = None,
    log_dirs: list[Path] | None = None,
    override_env: str = "HSBG_FORCE_BUILD",
) -> GameBuild | None:
    """Return the best-effort detected build, or ``None`` if every source fails."""
    forced = os.environ.get(override_env)
    if forced and forced.isdigit():
        logger.info("Build forced via %s=%s", override_env, forced)
        return GameBuild(build=int(forced), source=f"env:{override_env}")

    for install in install_dirs or _DEFAULT_INSTALL_PATHS:
        for detector in (_detect_from_build_info, _detect_from_buildinfo_txt):
            result = detector(install)
            if result is not None:
                logger.info("Detected build %s from %s", result.build, result.source)
                return result

    for log_dir in log_dirs or _DEFAULT_LOG_DIRS:
        result = _detect_from_power_log(log_dir)
        if result is not None:
            logger.info("Detected build %s from %s", result.build, result.source)
            return result

    logger.warning("Could not detect Hearthstone build — falling back to latest")
    return None
