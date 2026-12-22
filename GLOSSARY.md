# Glossary

- **Chickadee** — this project: a Telegram bot and CLI that turn links into structured
  notes.
- **Note** — the typed summary of one source (`TalkNote`, `ArticleNote`, `PaperNote`,
  `EssayNote`, `RepoNote`, `FieldNote`), defined in `src/models.py`.
- **ContentType** — coarse source category used to pick the note schema and the
  summarisation prompt (`article`, `talk`, `paper`, `essay`, `repo`, `field`).
- **Vault** — the Obsidian directory Chickadee writes into; only `Inbox/` is written,
  the rest is read for the title index.
- **Inbox** — `{vault}/Inbox/`, where rendered notes land as `YYYY-MM-DD_slug.md`.
- **FreeLLM** — the OpenAI-compatible gateway that serves all chat and summarisation
  models. This repo contains no provider-specific LLM client.
- **Vault metadata** — the shared frontmatter fields on every note: tags, shelf life,
  reflections, links, dates.
- **Talk metadata** — title, speaker, categories and upload date harvested from yt-dlp
  for talk notes.
- **Player client** — one of the internal clients yt-dlp impersonates when talking to
  YouTube (e.g. `android`, `web_embedded`, `default`). Each gets a different set of
  formats.
- **SABR** — YouTube's server-side streaming mode. When a client is served SABR-only,
  yt-dlp sees formats without direct URLs and may end up with only storyboard images.
- **EJS** — the external JavaScript challenge solver yt-dlp uses; it needs a JS runtime
  (Node 22+ here) and solver scripts.
- **PO token** — a proof-of-origin token some YouTube clients require; not supplied here.
  Prefer upgrading yt-dlp over chasing clients that need one.
