# Maintenance

## YouTube downloads break

yt-dlp is the moving part. YouTube changes its player regularly, and older yt-dlp builds
start returning "Requested format is not available", SABR-only formats, or HTTP 403.

Diagnose in this order:

1. **Upgrade yt-dlp first.** Most breakage is already fixed upstream.
2. **Compare URLs.** Try the failing URL and a known-good public video in the same
   environment. If both fail, it's the runtime or the version; if only one fails, it's
   the video/extraction path.
3. **Read the warnings.** Format/SABR warnings point at yt-dlp; sign-in or age errors
   point at cookies.
4. **Cookies last.** Refresh `cookies.txt` only for confirmed auth failures. A 403
   alone does not prove a cookie problem.

The retry loop in `src/transcriber.py` tries `android`, `web_embedded`, then yt-dlp's
`default` client set. Don't grow that list; upgrade yt-dlp instead.

## Monthly yt-dlp refresh

`scripts/refresh-ytdlp.sh`:

- takes a lock, so runs can't overlap
- bumps yt-dlp in `uv.lock` and syncs the venv
- exits quietly if yt-dlp is already current
- runs the full test suite
- on success, leaves the update in place and notifies you to rebuild/redeploy
- on failure, restores `uv.lock` and the venv, and notifies you

Log: `~/.local/state/chickadee/ytdlp-refresh.log`
Notification: Telegram when a numeric chat ID and bot token are configured, otherwise
the log only.

Suggested crontab entry (host, not inside the container):

```cron
17 9 1 * * /path/to/chickadee/scripts/refresh-ytdlp.sh
```

The script never deploys. When it reports a new version:

```bash
docker compose build
docker compose up -d
```

Then smoke-test inside the container with the real cookie mount: the reported URL plus a
known-good public video. Keep that check out of the unit suite.

## JS challenge solver cache

yt-dlp caches the EJS solver under `~/.cache/yt-dlp/challenge-solver`. If a version
warning appears, remove that directory and let yt-dlp re-fetch it. The container's cache
is ephemeral, so this is only relevant on the host.

## Cookies

`cookies.txt` is a credential. Keep it out of git and the Docker build context, mount it
read-only, and refresh it only when YouTube asks for sign-in.
