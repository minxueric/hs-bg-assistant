"""Tests for the version detector.

Uses a temporary directory shaped like a Hearthstone install (.build.info
header + values rows) and verifies the detector walks the configured paths
correctly, prefers .build.info over the Power.log header fallback, and honors
the HSBG_FORCE_BUILD environment override.
"""
from __future__ import annotations

import os
import textwrap
from pathlib import Path

import pytest

from hsbg.version_detector import detect_build


def _make_install(root: Path, version: str) -> None:
    (root / ".build.info").write_text(
        textwrap.dedent(
            f"""\
            Branch!STRING:0|Active!DEC:1|Build Key!HEX:16|Version!STRING:0
            us|1|abcdef|{version}
            """
        )
    )


def test_detects_from_build_info(tmp_path: Path) -> None:
    install = tmp_path / "Hearthstone"
    install.mkdir()
    _make_install(install, "28.0.3.182456")

    result = detect_build(install_dirs=[install], log_dirs=[tmp_path / "missing"])
    assert result is not None
    assert result.build == 182456
    assert result.patch == "28.0.3"


def test_falls_back_to_power_log(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "Power.log").write_text("BuildNumber=182999\nother content\n")

    result = detect_build(install_dirs=[tmp_path / "missing"], log_dirs=[log_dir])
    assert result is not None
    assert result.build == 182999


def test_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HSBG_FORCE_BUILD", "200000")
    result = detect_build(install_dirs=[tmp_path], log_dirs=[tmp_path])
    assert result is not None
    assert result.build == 200000
    assert result.source.startswith("env:")


def test_returns_none_when_nothing_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HSBG_FORCE_BUILD", raising=False)
    assert detect_build(install_dirs=[tmp_path], log_dirs=[tmp_path]) is None
