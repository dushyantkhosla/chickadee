# AGENTS.md

Guidance for coding agents working in this repository.

## Layout

- `src/` — application code. `bot.py` is the Telegram entrypoint; `main.py` is the
  pipeline and CLI entrypoint.
- `tests/` — pytest suite mirroring `src/`.
- `scripts/` — host maintenance scripts (not shipped in the image).
- `docs/` — runbooks and ADRs.
- `Dockerfile` / `docker-compose.yml` — single-container deployment.

## Commands

```bash
uv sync                       # install dependencies
uv run pytest -q              # tests (offline, no network)
uv run python -m src.main <url> --dry-run
uv run python -m src.bot
docker compose build && docker compose up -d
```

## Rules

- **Never commit secrets.** `.env` and `cookies.txt` are gitignored; `cookies.txt` is also
  excluded from the Docker build context. Use `.env.example` for placeholders. Don't put
  tokens, chat IDs, private hosts, or personal paths in docs or tests.
- **Keep tests offline.** Mock at module boundaries (see `tests/test_transcriber.py` and
  `tests/test_fetcher.py`). No live YouTube, Telegram, or LLM calls in the suite.
- **Async boundaries.** Sync helpers such as the transcriber are called through
  `asyncio.to_thread` from async code.
- **YouTube downloads.** Prefer upgrading yt-dlp over adding hardcoded player clients.
  `src/transcriber.py` retries extraction per client because yt-dlp commits to one format
  per attempt; `default` is the maintained last resort. Node.js 22+ is required for the
  EJS challenge solver (the Dockerfile copies Node from `node:24-slim`).
- **Notes are typed.** Add or change note shapes in `src/models.py` and update
  `src/renderer.py` plus its tests together.
- **Update docs with behavior.** README for user-facing changes, `docs/maintenance.md`
  for operational ones.

## Maintenance

`scripts/refresh-ytdlp.sh` refreshes yt-dlp in `uv.lock`, runs the tests, and notifies.
It is scheduled monthly from the host crontab and never deploys by itself. On a YouTube
failure, upgrade yt-dlp before touching the player-client list.
