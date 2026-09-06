# max-tg-bridge

Bridges messages between Telegram groups and VKontakte "Max" messenger groups: `aiogram` polls Telegram, `pyromax` polls Max; `Bridge` converts both sides into `UnifiedMessage` and forwards media through a shared temp dir.

## Run

```sh
PYTHONPATH=src .venv/bin/python -m src.main
```

- `src/main.py:34` loads `config.json` relative to the current working directory; `init_max_account.py` writes into `config.json` too, so no manual sync needed.
- Workspace uses uv / Python 3.14 (`.python-version`). No `[build-system]`; the authored run mode is `PYTHONPATH=src .venv/bin/python -m src.main` (repo root and `src/` must be on `sys.path`). It is also installable as a global tool: `uv tool install --force .` → `max-tg-bridge` (entry is `main:command`).
- Setup is scripted: `./init.sh` refreshes the Max token then reinstalls the global tool (`uv tool install --force .`, `.` is required — a bare name resolves from PyPI).

## Import convention (gotcha)

All modules use top-level imports (`from models import UnifiedMessage`, `from clients.base import UnifiedClient`). This resolves with `PYTHONPATH=src` from the repo root AND in a `uv tool install` build (setuptools flattens `src/` to top-level). Avoid `src.`-prefixed imports — they break the installed tool.

## MAX token setup

- `uv run ./init_max_account.py` reads key `ENVELOPE_MAX_TOKEN_V11WebSocketTransportWEB` from `tokens.json` and writes it into `config.json` as `max_token`. It prompts for the userbot account password only when `tokens.json` is missing. The script carries PEP 723 inline metadata (pyromax dependency) — note `uv tool run` does NOT support running scripts (uv 0.11), use `uv run`.
- `config.json.example` is currently invalid JSON (missing comma after the `max_token` line) — do not copy it verbatim.

## Secrets

`config.json` and `tokens.json` hold live tokens and are gitignored. Never commit or log full tokens (client code already truncates them).

## Flow / architecture

- Both clients poll; messages become `UnifiedMessage` (`src/models.py`) with media downloaded to `temp_dir` (default `/tmp/max-tg-bot`).
- `Bridge` maps chat IDs both ways from `config.groups` (`tg_chat_id` <-> `max_chat_id`); messages from unmapped chats are silently ignored (debug log only).
- After a successful forward, `Bridge._cleanup` deletes the temp media files — media does not outlive delivery.
- Caption/name prefix is `[sender_name]: text`. The Max side resolves sender names via `max_api.users` / `get_user()` with a 10-minute TTL cache.

## Logging

`DEBUG=1` env enables debug logging (aiogram/pyromax noise clamped to WARNING) in `main.py`. Note: the PyCharm run config sets `BRIDGE_DEBUG=1`, which the code does not read.

## Quality gates

No tests, linter, formatter, or CI exist. Nothing to run — follow the existing style: one `logger` per module, `logger.debug` on every step, `traceback.format_exc()` in except blocks.