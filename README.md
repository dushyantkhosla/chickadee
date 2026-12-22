# Chickadee

Telegram bot and CLI that turn links into structured Markdown notes in an Obsidian vault.

Send a URL to the bot (or run the CLI): Chickadee fetches the content, decides what kind of
source it is, asks an LLM to summarise it into a typed schema, renders Markdown, and writes
the note to `Inbox/`.

## What it handles

- Articles and blog posts — `httpx` + `trafilatura` text extraction
- YouTube videos and talks — yt-dlp audio download, then transcription
- Papers, essays, GitHub repos, field reports — LLM-classified, summarised per type
- Domain routing for unambiguous hosts; LLM classification for everything else

## Note types

`talk`, `article`, `paper`, `essay`, `repo` and `field` notes share vault metadata
(tags, shelf life, reflections, links) plus type-specific fields. The schemas live in
`src/models.py`; `src/renderer.py` turns them into Markdown.

## Architecture

| Module | Responsibility |
| --- | --- |
| `src/bot.py` | Telegram polling bot, per-chat URL queue, processing, replies |
| `src/main.py` | Pipeline: fetch → route/classify → index vault → summarise → render → write |
| `src/fetcher.py` | URL → text (article extraction or YouTube transcription) |
| `src/transcriber.py` | yt-dlp audio download and OpenRouter transcription |
| `src/router.py` | Domain → `ContentType`, when unambiguous |
| `src/agent.py` | PydanticAI agents for classification and summarisation |
| `src/chain.py` | Model resolution and LLM calls through FreeLLM |
| `src/models.py` | Note schemas, `ContentType`, vault metadata |
| `src/renderer.py` | Typed note → Markdown |
| `src/vault.py` | Write notes to `{vault}/Inbox/` |
| `src/vault_index.py` | Cached index of existing vault titles |
| `src/config.py` | Settings from environment variables |

Data flow:

```
Telegram URL ──► fetch(text, YouTubeMetadata) ──► route/classify
                                                      │
        vault titles ─────────────────────────────────┤
                                                      ▼
                                  summarise → typed Note
                                                      │
                                  render Markdown ──► write Inbox/
```

## Quick start

Requires Python 3.13, [uv](https://docs.astral.sh/uv/), `ffmpeg`, and Node.js 22+ (only for
YouTube challenge solving).

```bash
uv sync
cp .env.example .env      # fill in the values
uv run python -m src.main <url> --dry-run   # CLI, no vault write
uv run python -m src.bot                    # Telegram bot
```

## Configuration

Settings are read from the environment (`.env` is loaded by the bot entrypoint). See
`.env.example` for the full list.

| Variable | Purpose |
| --- | --- |
| `CHICKADEE_TELEGRAM_BOT_TOKEN` | Telegram bot token (required) |
| `CHICKADEE_ALLOWED_CHAT_IDS` | `*` for open access, or comma-separated chat IDs |
| `FREELLM_BASE_URL` | OpenAI-compatible gateway URL |
| `FREELLM_API_KEY` | Gateway API key |
| `FREELLM_MODEL` | Primary model name |
| `FREELLM_FALLBACK_MODELS` | Comma-separated fallbacks, tried in order |
| `OPENROUTER_API_KEY` | Transcription API key |
| `TRANSCRIPTION_MODEL` | Primary transcription model |
| `TRANSCRIPTION_FALLBACK_MODEL` | Fallback transcription model |
| `VAULT_PATH` | Vault root inside the process (default `/app/vault`) |

## Docker

```bash
docker compose build
docker compose up -d
```

The compose file mounts your vault at `/app/vault` and `cookies.txt` read-only at
`/app/cookies.txt`. `cookies.txt` is an exported YouTube cookie jar used by yt-dlp; it is a
secret, is gitignored, and must never be committed.

## Tests

```bash
uv run pytest -q
```

Tests are offline and mock at module boundaries. No live YouTube or LLM calls.

## Maintenance

YouTube changes often break older yt-dlp builds. `scripts/refresh-ytdlp.sh` bumps yt-dlp
in `uv.lock`, runs the test suite, and notifies you; deploying the rebuilt image stays a
manual step. See [docs/maintenance.md](docs/maintenance.md).
