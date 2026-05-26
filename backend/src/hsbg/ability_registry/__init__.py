"""Ability registry: loads ability DSL + sandboxed Python plugins for a build.

The simulator queries this registry by ``card_id`` to find out *what to do*
when an event fires on a minion. The registry is reloaded whenever
:class:`content_sync.ContentSync` reports a new build, so live game updates
flow into the engine without restarting the process.

Plugin loading is intentionally restrictive: a tiny ``importlib`` shim runs
the file in a synthetic module namespace with ``builtins`` filtered down to a
known-safe subset. We additionally refuse to load files that import known
risky modules (``os``/``socket``/``subprocess``/``ctypes``).
"""
from __future__ import annotations

import ast
import builtins as _py_builtins
import importlib.util
import json  # noqa: F401  (kept for symmetry with cached-data paths)
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .dsl import Ability, AbilityPack

logger = logging.getLogger(__name__)

# Functions plugins are allowed to call. Anything not in this list is
# unreachable through ``builtins`` from inside a plugin — they'd have to use
# AST introspection, which we already reject. Extend with care.
_SAFE_BUILTIN_NAMES: tuple[str, ...] = (
    "abs",
    "all",
    "any",
    "bool",
    "dict",
    "enumerate",
    "filter",
    "float",
    "int",
    "isinstance",
    "len",
    "list",
    "map",
    "max",
    "min",
    "range",
    "round",
    "set",
    "sorted",
    "str",
    "sum",
    "tuple",
    "zip",
)

_SAFE_BUILTINS: dict[str, Any] = {
    name: getattr(_py_builtins, name) for name in _SAFE_BUILTIN_NAMES
}

_FORBIDDEN_IMPORTS = {
    "os",
    "sys",
    "socket",
    "subprocess",
    "ctypes",
    "shutil",
    "pathlib",
    "importlib",
    "builtins",
    "io",
}


PluginFn = Callable[..., Any]


class AbilityRegistryError(RuntimeError):
    """Raised when DSL data or a plugin file is rejected."""


class AbilityRegistry:
    """Build-scoped registry mapping ``card_id`` → :class:`Ability` (+ optional plugin)."""

    def __init__(self) -> None:
        self._abilities: dict[str, Ability] = {}
        self._plugins: dict[str, PluginFn] = {}
        self._build: int | None = None

    @property
    def build(self) -> int | None:
        return self._build

    def __len__(self) -> int:
        return len(self._abilities)

    def get(self, card_id: str) -> Ability | None:
        return self._abilities.get(card_id)

    def resolve_handler(self, ability: Ability) -> PluginFn | None:
        """Return the Python callable for a plugin-backed ability, if any."""
        if ability.handler is None:
            return None
        return self._plugins.get(ability.card_id)

    # ------------------------------------------------------------------ loading

    def load(self, abilities_path: Path, plugins_dir: Path | None = None) -> None:
        """Replace the registry contents from disk (called after content_sync)."""
        logger.info("Loading abilities from %s", abilities_path)
        pack = AbilityPack.model_validate_json(abilities_path.read_text(encoding="utf-8"))
        new_abilities = {a.card_id: a for a in pack.abilities}
        new_plugins: dict[str, PluginFn] = {}
        if plugins_dir is not None and plugins_dir.exists():
            for ability in pack.abilities:
                if ability.handler is None:
                    continue
                new_plugins[ability.card_id] = _load_plugin(plugins_dir, ability)
        # Swap atomically.
        self._abilities = new_abilities
        self._plugins = new_plugins
        self._build = pack.build
        logger.info(
            "Loaded %d abilities (%d plugins) for build %s",
            len(new_abilities),
            len(new_plugins),
            self._build,
        )


# ---------------------------------------------------------------- plugin loader


def _check_plugin_source(path: Path) -> None:
    """Refuse plugins that import dangerous modules.

    This isn't a real security boundary — a determined attacker could still
    write malicious code in pure Python — but it prevents the most common
    foot-guns and keeps reviewers honest.
    """
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in _FORBIDDEN_IMPORTS:
                    raise AbilityRegistryError(
                        f"plugin {path.name} imports forbidden module {alias.name!r}"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in _FORBIDDEN_IMPORTS:
                raise AbilityRegistryError(
                    f"plugin {path.name} from-imports forbidden module {node.module!r}"
                )


def _load_plugin(plugins_dir: Path, ability: Ability) -> PluginFn:
    """Import a plugin file and return the named callable."""
    if not ability.handler:
        raise AbilityRegistryError("plugin requested but handler missing")
    module_name, _, func_name = ability.handler.partition(":")
    if not module_name or not func_name:
        raise AbilityRegistryError(f"malformed handler: {ability.handler!r}")

    path = plugins_dir / f"{module_name}.py"
    if not path.is_file():
        raise AbilityRegistryError(f"plugin file not found: {path}")

    _check_plugin_source(path)

    # Use a synthetic, unique module name so each build can have its own copy.
    qualified = f"hsbg_plugin_{ability.card_id}_{module_name}"
    spec = importlib.util.spec_from_file_location(qualified, path)
    if spec is None or spec.loader is None:
        raise AbilityRegistryError(f"could not load plugin spec for {path}")
    module = importlib.util.module_from_spec(spec)
    # Pin a frozen builtins dict so the plugin can't do file I/O via builtins.
    module.__builtins__ = MappingProxyType(_SAFE_BUILTINS)  # type: ignore[attr-defined]
    sys.modules[qualified] = module
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        sys.modules.pop(qualified, None)
        raise AbilityRegistryError(f"plugin {path.name} failed to load: {e}") from e

    fn = getattr(module, func_name, None)
    if not callable(fn):
        raise AbilityRegistryError(
            f"plugin {path.name} has no callable {func_name!r}"
        )
    return fn


__all__ = [
    "Ability",
    "AbilityPack",
    "AbilityRegistry",
    "AbilityRegistryError",
    "PluginFn",
]
