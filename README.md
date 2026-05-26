# hs-bg-assistant

**Real-time desktop assistant for Hearthstone Battlegrounds.** Predicts battle
win-rates with Monte Carlo simulation and gives strategy recommendations
(buy / sell / triple / upgrade / reroll) — *and* keeps itself aligned with
every game patch automatically via a community-maintained content repository.

> 炉石传说酒馆战棋实时助手：战前胜率模拟 + 卡牌策略推荐，内容数据随补丁热更新。

---

## Why this exists

Hearthstone Battlegrounds patches change minion stats, races, hero powers and
sometimes battle rules almost monthly. Tools that hard-code their data become
quietly *wrong* after a single patch. This project takes a different stance:

> **Code is the engine; content is data.** All cards, abilities, hero stats
> and meta weights live in a separate content repository — the client fetches
> the pack that matches the running game build at every boot, verifies SHA-256
> hashes, and hot-loads.

So the *same* binary keeps giving you accurate predictions across patches
without an update.

---

## Architecture

```
┌──────────────────────────────────────────────────┐
│  CONTENT  (data-driven, hot-pull)                │
│   cards.json · abilities.json · heroes.json      │  ← per build
│   meta_snapshot.json                             │  ← per week
│   manifest.json (signed index)                   │
└─────────────────────▲────────────────────────────┘
                      │ HTTPS (CDN / GitHub Pages)
┌─────────────────────┴────────────────────────────┐
│  Local Assistant                                  │
│   ├─ version_detector  探测游戏 build              │
│   ├─ content_sync      下载 + SHA + 回滚            │
│   ├─ card_db           按 build 加载                │
│   ├─ ability_registry  JSON DSL + sandboxed plugins│
│   ├─ meta_provider     Firestone + HSReplay + 国服 │
│   ├─ simulator         事件驱动 Monte Carlo         │
│   ├─ advisor           模拟胜率 + Meta 加权打分     │
│   ├─ log_watcher       Power.log 解析              │
│   ├─ ws_server         推送给 overlay              │
│   └─ Electron overlay  透明置顶 React UI            │
└──────────────────────────────────────────────────┘
```

---

## Repository layout

```
hs-bg-assistant/
├─ backend/              Python service (FastAPI + asyncio)
│  ├─ src/hsbg/          backend package (10 sub-modules)
│  └─ tests/             17 unit + golden-battle regression tests
├─ frontend/             Electron overlay (React + Vite + TypeScript)
│  ├─ electron/          main + preload (透明置顶窗口)
│  └─ src/               React components + WS hook
├─ content-repo/         Community content repository scaffold
│  ├─ manifest.json
│  ├─ builds/<n>/        cards.json · abilities.json · heroes.json
│  ├─ meta/<week>/       weekly snapshot
│  ├─ scripts/           sync_hearthstonejson · aggregate_meta
│  └─ .github/workflows/ 3 CI jobs (sync · aggregate · validate-pr)
├─ scripts/
│  ├─ run-dev.sh         one-command local launcher
│  ├─ validate_abilities_dsl.py
│  └─ validate_plugins.py
└─ README.md
```

> In production the `content-repo/` directory ships as a **separate GitHub
> repository** (`hs-bg-assistant-content`); it sits here as a scaffold for
> easy local testing.

---

## Prerequisites

| Tool | Version | Why |
|------|---------|-----|
| **Python** | 3.11 or newer | backend service |
| **Node.js** | 18 or newer | Electron overlay |
| **npm** | bundled with Node | frontend package manager |
| **curl** | any | health probes in launcher |

Platforms tested: **macOS** (primary), **Windows** (path defaults included),
Linux works for backend-only (no overlay needed).

> The repo does **not** require Hearthstone to be installed for development.
> Set `HSBG_FORCE_BUILD=999999` to bypass game-build detection and use the
> example content pack shipped under `content-repo/`.

Install Python deps:

```bash
# from repo root
pip install -e "backend[dev]"    # quotes matter on zsh!
```

Install frontend deps (one-off, ~2 min):

```bash
cd frontend && npm install && cd ..
```

---

## Quick start (one command)

```bash
bash scripts/run-dev.sh
```

This script:

1. kills any previous instances on the chosen ports;
2. starts a static HTTP server at `http://127.0.0.1:8089` serving `content-repo/`;
3. starts the Python backend at `http://127.0.0.1:8766` with
   `HSBG_FORCE_BUILD=999999` and the local manifest URL;
4. runs `npm install` + `vite build` once if needed, then launches the
   Electron overlay window;
5. tails backend logs in the foreground — **press `Ctrl+C` to stop everything**.

Headless mode (no overlay):

```bash
bash scripts/run-dev.sh --no-overlay
```

Override ports through env vars (e.g. when 8766 is taken):

```bash
HSBG_BACKEND_PORT=9000 HSBG_STATIC_PORT=9001 bash scripts/run-dev.sh
```

---

## What you should see

After ~5 seconds the launcher prints:

```
[static] OK    http://127.0.0.1:8089
[backend] OK   http://127.0.0.1:8766
════════════════════════════════════════════════════
  hs-bg-assistant is up. Press Ctrl+C to stop.
════════════════════════════════════════════════════
```

In the overlay window (top-right of the primary display):

- 🟢 header bar: `Build 999999 · Meta 2026-W21 · 刚刚同步`
- Win-rate bar shows *"等待战斗预测…"*
- Advice card shows *"暂无建议"*
- Opponent list shows *"未记录到对手阵容"*

> ⚠️ **Expected**: without a running Hearthstone client and `Power.log`
> stream, the simulator has nothing to predict. The MVP wires the sync/UI
> spine end-to-end; v1.0 will add live log ingestion. See the Roadmap below.

Verify with curl:

```bash
curl http://127.0.0.1:8766/healthz
# {"status":"ok"}

curl http://127.0.0.1:8766/status
# {"build":999999,"meta_week":"2026-W21","last_synced_at":"...","online":true}
```

---

## Keyboard shortcuts

| Shortcut | Action |
|----------|--------|
| `Ctrl+Alt+H` | Toggle overlay click-through (so you can click the buttons inside) |

The overlay is *click-through by default* — your mouse passes through onto
the game underneath. Press the toggle to interact with the overlay itself.

---

## Stopping everything

If you launched via `run-dev.sh`, just press `Ctrl+C`. Otherwise:

```bash
pkill -9 -f "hsbg.main"
pkill -9 -f "http.server 8089"
pkill -9 -f "electron"
```

---

## Manual launch (without the script)

Useful for IDE debugging, or when you only need the backend.

```bash
# Terminal 1 — static content server
cd content-repo
python3 -m http.server 8089 --bind 127.0.0.1

# Terminal 2 — backend
cd backend
HSBG_FORCE_BUILD=999999 PYTHONPATH=src python3 -m hsbg.main \
    --port 8766 \
    --manifest-url http://127.0.0.1:8089/manifest.json \
    --cache-dir /tmp/hsbg-cache \
    --log-level INFO

# Terminal 3 — Electron overlay (optional)
cd frontend
npx vite build
npx electron .
```

Available `hsbg.main` flags:

| Flag | Default | Description |
|------|---------|-------------|
| `--host` | `127.0.0.1` | bind address for the FastAPI server |
| `--port` | `8765` | backend port (the launcher overrides this to 8766) |
| `--manifest-url` | published CDN URL | where to fetch the content manifest |
| `--cache-dir` | `~/.hsbg-assistant/content` | local cache root |
| `--log-level` | `INFO` | uvicorn / hsbg log level |

Environment variables:

| Var | Description |
|-----|-------------|
| `HSBG_FORCE_BUILD` | skip game-build detection, use this number instead |
| `HSBG_BACKEND_PORT` | used by `run-dev.sh` |
| `HSBG_STATIC_PORT` | used by `run-dev.sh` |

---

## Tests

```bash
cd backend
PYTHONPATH=src pytest -q
# 17 passed
```

- **Version detector** — 4 tests (build.info / Power.log header / env override)
- **Content manifest** — 5 tests (best-match build picking)
- **Simulator** — 5 tests (vanilla / divine shield / poisonous / reborn / DSL trigger)
- **Golden battles** — 3 JSON-driven regression cases

---

## Troubleshooting

**`address already in use` on 8089/8766**

Another instance is still alive. Either kill it (`pkill -9 -f hsbg.main`) or
launch on different ports via `HSBG_BACKEND_PORT` / `HSBG_STATIC_PORT`.

**`Could not detect Hearthstone build — falling back to latest`**

You don't have Hearthstone installed (or it's not in the default location).
Set `HSBG_FORCE_BUILD=999999` to use the bundled example pack.

**`sha256 mismatch for ...`**

The local `content-repo/manifest.json` and the artifact under
`content-repo/builds/<n>/` got out of sync. Regenerate hashes:

```bash
cd content-repo
python3 - <<'PY'
import hashlib, json, pathlib
m = json.loads(pathlib.Path("manifest.json").read_text())
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
pack = m["builds"]["999999"]
pack["cards"]["sha256"]     = sha("builds/example/cards.json")
pack["abilities"]["sha256"] = sha("builds/example/abilities.json")
pack["heroes"]["sha256"]    = sha("builds/example/heroes.json")
m["meta_latest"]["sha256"]  = sha("meta/2026-W21/snapshot.json")
pathlib.Path("manifest.json").write_text(json.dumps(m, indent=2, ensure_ascii=False))
PY
rm -rf /tmp/hsbg-cache    # invalidate stale cache
```

**Overlay window is invisible / can't move**

The window is *transparent* and click-through. Look for it pinned to the
top-right of your primary display. Press `Ctrl+Alt+H` to enable mouse
interaction.

**Logs**

The launcher writes everything under `/tmp/hsbg-logs/`:

```
/tmp/hsbg-logs/static.log     # content static server
/tmp/hsbg-logs/backend.log    # hsbg backend (uvicorn + app logs)
/tmp/hsbg-logs/vite-build.log # vite build output
/tmp/hsbg-logs/electron.log   # Electron stdout/stderr
```

---

## Adding a new minion / ability (= keeping up with patches)

1. Open a PR in the [content repo](./content-repo/) that adds a new entry to
   `builds/<new_build>/abilities.json`:

   ```json
   {
     "card_id": "BG_NEW_999",
     "name": "新随从",
     "tags": ["UNDEAD"],
     "triggers": [
       {
         "on": "FRIENDLY_MINION_DIES",
         "filter": { "race": "UNDEAD", "not_self": true },
         "do": { "type": "BUFF_SELF", "attack": 2, "health": 0 }
       }
     ]
   }
   ```

2. CI runs `validate_abilities_dsl.py` + golden battles → if anything regresses
   the PR is blocked.
3. Merge → Actions sign the new manifest and publish; existing clients pick
   the new content up on the next 30-minute refresh.

For abilities the DSL cannot express, drop a `plugins/<n>.py` file with a top-level
`apply(event, board, ctx)` callable; the runtime loads it under an AST
sandbox that forbids `os` / `socket` / `subprocess` / dunder attribute access.

---

## Roadmap

| Phase | Scope | Status |
|------:|-------|:------:|
| MVP   | Version sync · DSL · simulator core · overlay shell | ✅ done |
| v1.0  | DSL coverage 90%+ · live meta provider · log watcher integration | 🚧 |
| v1.5  | Visual DSL editor · user override patches · multi-region meta | 🔭 |

---

## License

MIT.

> "代码是引擎，内容是数据。把所有会随版本变化的东西从代码里赶出去。"

🤖 Built with [Claude Code](https://claude.com/claude-code).
