# Design

Chickadee is a small pipeline wrapped in a Telegram bot. Each stage is a module with a
narrow interface, so the bot, the CLI and the tests share the same code path.

## Pipeline

1. **Fetch** (`src/fetcher.py`) — YouTube URLs go through yt-dlp + transcription;
   everything else through `httpx` + `trafilatura`. Returns `(text, metadata)`.
2. **Route** (`src/router.py`) — a known domain maps directly to a `ContentType`
   (e.g. `arxiv.org` → paper). Ambiguous or unknown URLs fall back to an LLM
   classifier (`src/agent.py::classify`).
3. **Index** (`src/vault_index.py`) — cached list of existing note titles, so the model
   can link to notes that already exist instead of inventing duplicates.
4. **Summarise** (`src/agent.py::summarise`) — one PydanticAI agent per call, with a
   Pydantic output schema chosen by content type.
5. **Render** (`src/renderer.py`) — typed note → Markdown with YAML frontmatter.
6. **Write** (`src/vault.py`) — `{VAULT_PATH}/Inbox/{date}_{slug}.md`.

## LLM access

`src/chain.py` talks to a single OpenAI-compatible gateway (FreeLLM) and tries the
configured model list in order. There is no provider-specific client in this repo; the
gateway owns pooling. `FREELLM_MODEL` is tried first, then each entry of
`FREELLM_FALLBACK_MODELS`. A failed model is logged and the next one is tried; the caller
gets `None` if all fail.

Transcription is separate: `src/transcriber.py` calls OpenRouter directly with
`TRANSCRIPTION_MODEL`, then `TRANSCRIPTION_FALLBACK_MODEL`.

## YouTube downloads

yt-dlp commits to one format during extraction and never re-negotiates. A client whose
media URLs are rejected (HTTP 403) or that YouTube serves SABR-only is therefore fatal
for that whole attempt, so `_download_audio` re-extracts once per player client:
`android`, `web_embedded`, then yt-dlp's maintained `default` set. Every failed attempt's
`download.*` artifacts are removed before the next one, so a partial file from another
format can never be resumed or mistaken for a complete download.

Node.js 22+ is required by the EJS challenge solver. Keeping yt-dlp current matters more
than any client list; see `docs/maintenance.md`.

## Vault

The vault is the only persistent state. Notes go to `Inbox/`; the title index scans the
rest of the vault and is cached for 60 seconds. Nothing else is stored between runs.

## Testing

Unit tests mock at module boundaries and never hit the network. The YouTube client
fallback has a regression test asserting the exact client order and recovery on the
third attempt.
