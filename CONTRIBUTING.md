# Contributing

## Setup

```bash
uv sync
cp .env.example .env   # fill in what you need
```

Node.js 22+ and `ffmpeg` are only needed for YouTube downloads.

## Before sending a change

```bash
uv run pytest -q
```

Keep tests offline and mock at module boundaries. If behavior changes, update the
README (user-facing) or `docs/maintenance.md` (operational).

## Commits

Short imperative subject, then a body explaining the why when it isn't obvious. Keep
unrelated changes in separate commits.

## Secrets

Never commit `.env`, `cookies.txt`, tokens, chat IDs, or personal paths. `cookies.txt` is
a YouTube cookie jar and is treated as a credential; export a fresh one locally when
yt-dlp needs it.
