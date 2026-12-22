"""YouTube audio download and transcription.

Sync module — wrap calls with asyncio.to_thread() in async contexts.
Adapted from dk-transcribe-summarize skill.
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests
import yt_dlp

from src.config import settings
from src.exceptions import FetchError, ParseError
from src.models import YouTubeMetadata

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Audio containers to look for, best first.
_AUDIO_GLOBS = ("*.m4a", "*.mp3", "*.wav", "*.webm", "*.opus")

# YouTube player clients to try, in order.
#
# yt-dlp commits to a single format during extraction and never re-negotiates, so a
# client whose media URLs get rejected at download time (HTTP 403) or which YouTube
# has forced onto SABR-only streaming is fatal for that whole attempt. Pinning a list
# of clients in one call is therefore NOT a fallback — the first client's failure ends
# the download. The only real recovery is to re-extract with a different client, which
# is what download_audio does by looping over these.
#
# `android` and `web_embedded` come first: they recovered earlier 403s (see the
# commit that introduced this loop). They are not guaranteed to serve media
# formats, though — YouTube sometimes answers them SABR-only, leaving nothing but
# storyboard images, and no format selector can find audio in that.
#
# `default` is yt-dlp's maintained client set, tried last so it only runs when both
# pinned clients fail. Its members vary by yt-dlp version, login state and JS
# runtime support, so don't assume specific clients.
#
# `mweb` was dropped: it was the least reliable of the three, returning 403 on some
# runs and succeeding on others.
_PLAYER_CLIENTS = ("android", "web_embedded", "default")


def _find_audio(tempdir: Path) -> Path | None:
    """Return the downloaded audio file in *tempdir*, best container first."""
    for pattern in _AUDIO_GLOBS:
        candidates = list(tempdir.glob(pattern))
        if candidates:
            return candidates[0]
    return None


def _download_audio(url: str, tempdir: Path) -> tuple[Path, YouTubeMetadata]:
    """Download best audio into *tempdir*. Caller owns *tempdir*'s lifetime."""
    outtmpl = str(tempdir / "download.%(ext)s")

    # Cookie strategy: prefer file (works in Docker), fallback to browser (local dev)
    # yt-dlp writes its cookiejar back to cookiefile on exit, so we must give it
    # a writable copy — the Docker mount of cookies.txt is read-only.
    cookie_file = Path("/app/cookies.txt")  # Docker path
    if not cookie_file.exists():
        cookie_file = Path(__file__).parent.parent / "cookies.txt"  # Local dev path

    cookiefile_arg: str | None = None
    if cookie_file.exists():
        writable_cookie = tempdir / "cookies.txt"
        writable_cookie.write_bytes(cookie_file.read_bytes())
        cookiefile_arg = str(writable_cookie)

    base_opts = {
        "format": "bestaudio/best",
        "outtmpl": outtmpl,
        "retries": 10,
        "fragment_retries": 10,
        "socket_timeout": 30,
        "noplaylist": True,
        "quiet": True,
        **({"cookiefile": cookiefile_arg} if cookiefile_arg else {"cookiesfrombrowser": ("brave",)}),
        "js_runtimes": {"node": {}},
        "remote_components": ["ejs:github"],
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "192"},
            {"key": "FFmpegMetadata", "add_metadata": True},
        ],
    }

    info = None
    failures: list[str] = []
    for client in _PLAYER_CLIENTS:
        ydl_opts = {
            **base_opts,
            "extractor_args": {"youtube": {"player_client": [client]}},
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
            break
        except yt_dlp.utils.DownloadError as exc:
            failures.append(f"{client}: {exc}")
            # Drop everything the failed attempt left behind (final files,
            # .part files, fragment state): a later attempt must not resume
            # bytes from a different format under the shared output name.
            for stale in tempdir.glob("download.*"):
                stale.unlink(missing_ok=True)
            logger.warning(
                "yt-dlp failed with player_client=%s (%s)",
                client,
                exc,
            )

    if info is None:
        raise FetchError(
            f"yt-dlp failed for all player clients ({', '.join(_PLAYER_CLIENTS)}): "
            + " | ".join(failures)
        )

    audio_path = _find_audio(tempdir)
    if audio_path is None:
        raise FetchError(f"yt-dlp did not produce an audio file in {tempdir}")

    title = info.get("title", audio_path.stem) if info else audio_path.stem
    channel = info.get("channel", "") if info else ""

    metadata = YouTubeMetadata(
        title=title,
        channel=channel,
        upload_date=info.get("upload_date") if info else None,
        view_count=info.get("view_count") if info else None,
        like_count=info.get("like_count") if info else None,
        channel_follower_count=info.get("channel_follower_count") if info else None,
        categories=info.get("categories", []) if info else [],
    )

    logger.info("Downloaded audio: %s (%s)", title, audio_path.name)
    return audio_path, metadata


def download_audio(url: str) -> tuple[Path, YouTubeMetadata]:
    """Download best audio from YouTube via yt-dlp.

    Returns (audio_path, metadata). Caller is responsible for cleanup.
    Raises FetchError on download failure.
    """
    tempdir = Path(tempfile.mkdtemp(prefix="yt_audio_"))
    try:
        return _download_audio(url, tempdir)
    except Exception:
        # fetch_youtube_transcript only cleans up once download_audio has returned,
        # so failures would otherwise leak the tempdir (and its cookie copy).
        shutil.rmtree(tempdir, ignore_errors=True)
        raise


def _compress_audio(path: Path) -> Path:
    """Re-encode audio to a small speech-optimized MP3 for API upload."""
    out_path = path.with_suffix(".compressed.mp3")
    cmd = [
        "ffmpeg", "-y", "-i", str(path),
        "-vn", "-ar", "16000", "-ac", "1",
        "-codec:a", "libmp3lame", "-b:a", "8k",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_path


def _audio_to_data_uri(path: Path) -> str:
    """Encode audio file as a base64 data URI for multimodal API calls."""
    mime, _ = mimetypes.guess_type(str(path))
    if mime is None:
        ext = path.suffix.lower()
        mime = {
            ".mp3": "audio/mpeg",
            ".m4a": "audio/mp4",
            ".wav": "audio/wav",
        }.get(ext, "audio/mpeg")
    data = path.read_bytes()
    b64 = base64.b64encode(data).decode()
    return f"data:{mime};base64,{b64}"


def _openrouter_chat(messages: list, max_tokens: int = 10000, temperature: float = 0) -> str:
    """Call OpenRouter API with retry logic and model fallback."""
    api_key = settings.OPENROUTER_API_KEY
    if not api_key:
        raise FetchError("OPENROUTER_API_KEY is not set")

    models = list(dict.fromkeys(
        m for m in (settings.TRANSCRIPTION_MODEL, settings.TRANSCRIPTION_FALLBACK_MODEL) if m
    ))
    last_err = None
    for model in models:
        for attempt in range(1, 6):
            resp = requests.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "provider": {"sort": "price"},
                },
                timeout=300,
            )
            data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            if resp.ok and "choices" in data and data["choices"]:
                break
            err_msg = (
                data.get("error", {}).get("message", resp.text[:300])
                if isinstance(data.get("error"), dict)
                else str(data.get("error", resp.text[:300]))
            )
            last_err = f"HTTP {resp.status_code}: {err_msg}"
            logger.warning("OpenRouter %s attempt %d/5 failed: %s", model, attempt, last_err)
            if attempt < 5:
                wait = 10 * attempt
                time.sleep(wait)
        else:
            logger.warning("OpenRouter model %s exhausted, trying fallback", model)
            continue
        break
    else:
        raise FetchError(f"OpenRouter transcription failed for {models}: {last_err}")

    msg = data["choices"][0]["message"]
    content = msg.get("content") or msg.get("reasoning") or ""
    for prefix in ("Transcription:", "Transcript:", "Here is the transcription:"):
        if content.startswith(prefix):
            content = content[len(prefix):]
            break
    return content.strip()


def transcribe_audio(audio_path: Path) -> str:
    """Transcribe audio via OpenRouter multimodal API.

    Returns transcription text. Raises ParseError on empty result,
    FetchError on API errors.
    """
    raw_size = audio_path.stat().st_size
    estimated_b64 = raw_size * 4 // 3
    if estimated_b64 > 6_000_000:
        logger.info("Audio is large (%d bytes), compressing for API upload...", raw_size)
        audio_path = _compress_audio(audio_path)

    raw_bytes = audio_path.read_bytes()
    ext = audio_path.suffix.lower().lstrip(".")
    fmt = {"m4a": "mp4", "mp3": "mp3", "wav": "wav", "webm": "webm", "ogg": "ogg", "opus": "ogg"}.get(ext, "mp3")
    audio_b64 = base64.b64encode(raw_bytes).decode()
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "input_audio", "input_audio": {"data": audio_b64, "format": fmt}},
                {
                    "type": "text",
                    "text": "Transcribe this audio. Output only the transcription, no commentary.",
                },
            ],
        }
    ]
    transcript = _openrouter_chat(messages, max_tokens=10000)
    if not transcript.strip():
        raise ParseError("Transcription returned empty")
    return transcript


def fetch_youtube_transcript(url: str) -> tuple[str, YouTubeMetadata]:
    """Download audio from YouTube and transcribe it.

    Returns (transcript_text, metadata). Cleans up temp files.
    Raises FetchError or ParseError on failure.
    """
    audio_path = None
    tempdir = None
    try:
        audio_path, metadata = download_audio(url)
        tempdir = audio_path.parent
        logger.info("Transcribing %s ...", metadata.title)
        transcript = transcribe_audio(audio_path)
        logger.info("Transcribed %s — %d words", metadata.title, len(transcript.split()))
        return transcript, metadata
    finally:
        if tempdir and tempdir.exists():
            shutil.rmtree(tempdir, ignore_errors=True)
