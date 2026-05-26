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

## Quick start

```bash
# 1) install deps
pip install -e backend[dev]
cd frontend && npm install && cd ..

# 2) launch everything (content server :8089 + backend :8766 + Electron overlay)
bash scripts/run-dev.sh
```

What you'll see:

- An overlay window pinned to the top-right of your primary display
- Header bar: `Build 999999 · Meta 2026-W21 · 刚刚同步`
- WS push messages on `ws://127.0.0.1:8766/ws`

```bash
# health
curl http://127.0.0.1:8766/healthz

# status snapshot (build + meta + freshness)
curl http://127.0.0.1:8766/status
```

---

## Tests

```bash
cd backend && PYTHONPATH=src pytest -q
# 17 passed
```

- **Version detector** — 4 tests (build.info / Power.log header / env override)
- **Content manifest** — 5 tests (best-match build picking)
- **Simulator** — 5 tests (vanilla / divine shield / poisonous / reborn / DSL trigger)
- **Golden battles** — 3 JSON-driven regression cases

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
