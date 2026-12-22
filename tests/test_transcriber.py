"""Tests for src/transcriber.py — mock at the boundary."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.exceptions import FetchError, ParseError
from src.models import YouTubeMetadata
from src.transcriber import _PLAYER_CLIENTS


@pytest.fixture
def mock_yt_metadata():
    return YouTubeMetadata(
        title="Test Video",
        channel="TestChannel",
        upload_date="20260515",
        view_count=1000,
        like_count=50,
        channel_follower_count=10000,
        categories=["Science & Technology"],
    )


@pytest.fixture
def make_ytdl():
    """Build a mock YoutubeDL context whose extract_info writes an audio file.

    Files are written into *dest* — the tempdir _download_audio glob-searches —
    so the mock has to place them there rather than relative to the cwd.

    With partial=True the file is written *before* exc is raised, modelling a
    download that got part-way through and then failed. That leftover is what
    the stale-file cleanup between client attempts exists to handle.
    """
    import yt_dlp as yt_dlp_mod

    def build(dest, name="download.m4a", info=None, exc=None, partial=False):
        def extract_info(*_args, **_kwargs):
            target = Path(dest) / name
            if partial:
                target.write_bytes(b"fake audio")
                target.with_name(target.name + ".part").write_bytes(b"partial")
            if exc is not None:
                raise exc
            target.write_bytes(b"fake audio")
            return info if info is not None else {"title": "T", "channel": "C"}

        ydl = MagicMock()
        ydl.extract_info.side_effect = extract_info
        return MagicMock(__enter__=MagicMock(return_value=ydl))

    build.DownloadError = yt_dlp_mod.utils.DownloadError
    return build


class TestDownloadAudio:
    @patch("src.transcriber.yt_dlp.YoutubeDL")
    def test_success(self, mock_ydl_cls, mock_yt_metadata, tmp_path):
        audio_file = tmp_path / "download.m4a"
        audio_file.write_bytes(b"fake audio")

        mock_info = {
            "title": "Test Video",
            "channel": "TestChannel",
            "upload_date": "20260515",
            "view_count": 1000,
            "like_count": 50,
            "channel_follower_count": 10000,
            "categories": ["Science & Technology"],
        }
        mock_ydl = MagicMock()
        mock_ydl.extract_info.return_value = mock_info
        mock_ydl_cls.return_value.__enter__.return_value = mock_ydl

        with patch("src.transcriber.tempfile.mkdtemp", return_value=str(tmp_path)):
            from src.transcriber import download_audio
            path, metadata = download_audio("https://www.youtube.com/watch?v=abc123")

        assert path.suffix == ".m4a"
        assert metadata.title == "Test Video"
        assert metadata.channel == "TestChannel"
        assert metadata.upload_date == "20260515"

    @patch("src.transcriber.yt_dlp.YoutubeDL")
    def test_download_error(self, mock_ydl_cls):
        import yt_dlp as yt_dlp_mod
        mock_ydl = MagicMock()
        mock_ydl.extract_info.side_effect = yt_dlp_mod.utils.DownloadError("geo-blocked")
        mock_ydl_cls.return_value.__enter__.return_value = mock_ydl

        from src.transcriber import download_audio
        with pytest.raises(FetchError, match="yt-dlp failed"):
            download_audio("https://www.youtube.com/watch?v=blocked")

        # Every configured player client is tried before giving up.
        assert mock_ydl_cls.call_count == len(_PLAYER_CLIENTS)

    @patch("src.transcriber.yt_dlp.YoutubeDL")
    def test_falls_back_to_next_player_client(self, mock_ydl_cls, make_ytdl, tmp_path):
        """A 403 on the first client must be recovered by the second."""
        info = {"title": "Test Video", "channel": "TestChannel"}
        mock_ydl_cls.side_effect = [
            make_ytdl(tmp_path, exc=make_ytdl.DownloadError(
                "unable to download video data: HTTP Error 403: Forbidden")),
            make_ytdl(tmp_path, info=info),
        ]

        with patch("src.transcriber.tempfile.mkdtemp", return_value=str(tmp_path)):
            from src.transcriber import download_audio
            path, metadata = download_audio("https://www.youtube.com/watch?v=abc123")

        assert path.suffix == ".m4a"
        assert metadata.title == "Test Video"
        assert mock_ydl_cls.call_count == 2

        # The retry must target a different player client than the one that failed.
        # yt-dlp takes player_client as a list, so each attempt's value is [client].
        used = [c.args[0]["extractor_args"]["youtube"]["player_client"]
                for c in mock_ydl_cls.call_args_list]
        assert used == [[client] for client in _PLAYER_CLIENTS[:2]]

    @patch("src.transcriber.yt_dlp.YoutubeDL")
    def test_falls_back_to_default_client(self, mock_ydl_cls, make_ytdl, tmp_path):
        """SABR-only responses from the pinned clients must be recovered by `default`."""
        exc = make_ytdl.DownloadError(
            "[youtube] abc123: Requested format is not available. "
            "Use --list-formats for a list of available formats"
        )
        mock_ydl_cls.side_effect = [
            make_ytdl(tmp_path, exc=exc),
            make_ytdl(tmp_path, exc=exc),
            make_ytdl(tmp_path, info={"title": "Test Video", "channel": "TestChannel"}),
        ]

        with patch("src.transcriber.tempfile.mkdtemp", return_value=str(tmp_path)):
            from src.transcriber import download_audio
            path, metadata = download_audio("https://www.youtube.com/watch?v=abc123")

        assert path.suffix == ".m4a"
        assert metadata.title == "Test Video"

        # Exact order: the pinned clients first, yt-dlp's maintained set last.
        used = [c.args[0]["extractor_args"]["youtube"]["player_client"]
                for c in mock_ydl_cls.call_args_list]
        assert used == [["android"], ["web_embedded"], ["default"]]

    @patch("src.transcriber.yt_dlp.YoutubeDL")
    def test_partial_download_discarded_before_retry(self, mock_ydl_cls, make_ytdl, tmp_path):
        """A truncated file from a failed attempt must not be picked up by a later one."""
        mock_ydl_cls.side_effect = [
            make_ytdl(tmp_path, name="download.webm", partial=True,
                      exc=make_ytdl.DownloadError("HTTP Error 403: Forbidden")),
            make_ytdl(tmp_path, name="download.m4a"),
        ]

        with patch("src.transcriber.tempfile.mkdtemp", return_value=str(tmp_path)):
            from src.transcriber import download_audio
            path, metadata = download_audio("https://www.youtube.com/watch?v=abc123")

        assert path.suffix == ".m4a"
        # The stale .webm and its .part file are gone, and they were really
        # there to begin with.
        assert not (tmp_path / "download.webm").exists()
        assert not (tmp_path / "download.webm.part").exists()

    @patch("src.transcriber.yt_dlp.YoutubeDL")
    def test_tempdir_removed_on_failure(self, mock_ydl_cls, tmp_path):
        """download_audio owns the tempdir it creates, including on the failure path."""
        import yt_dlp as yt_dlp_mod
        workdir = tmp_path / "work"
        workdir.mkdir()
        mock_ydl = MagicMock()
        mock_ydl.extract_info.side_effect = yt_dlp_mod.utils.DownloadError("nope")
        mock_ydl_cls.return_value.__enter__.return_value = mock_ydl

        with patch("src.transcriber.tempfile.mkdtemp", return_value=str(workdir)):
            from src.transcriber import download_audio
            with pytest.raises(FetchError):
                download_audio("https://www.youtube.com/watch?v=blocked")

        assert not workdir.exists()


class TestTranscribeAudio:
    @patch("src.transcriber._openrouter_chat")
    @patch("src.transcriber._audio_to_data_uri", return_value="data:audio/m4a;base64,abc")
    def test_success(self, mock_uri, mock_chat, tmp_path):
        audio_file = tmp_path / "test.m4a"
        audio_file.write_bytes(b"fake audio content")
        mock_chat.return_value = "This is the transcript."

        from src.transcriber import transcribe_audio
        result = transcribe_audio(audio_file)
        assert result == "This is the transcript."

    @patch("src.transcriber._openrouter_chat")
    @patch("src.transcriber._audio_to_data_uri", return_value="data:audio/m4a;base64,abc")
    def test_empty_transcription(self, mock_uri, mock_chat, tmp_path):
        audio_file = tmp_path / "test.m4a"
        audio_file.write_bytes(b"fake audio content")
        mock_chat.return_value = ""

        from src.transcriber import transcribe_audio
        with pytest.raises(ParseError, match="empty"):
            transcribe_audio(audio_file)


class TestFetchYouTubeTranscript:
    @patch("src.transcriber.transcribe_audio")
    @patch("src.transcriber.download_audio")
    def test_orchestration(self, mock_download, mock_transcribe, tmp_path):
        audio_file = tmp_path / "download.m4a"
        audio_file.write_bytes(b"fake audio")

        metadata = YouTubeMetadata(title="Test", channel="Ch")
        mock_download.return_value = (audio_file, metadata)
        mock_transcribe.return_value = "Hello world transcript"

        from src.transcriber import fetch_youtube_transcript
        transcript, meta = fetch_youtube_transcript("https://youtube.com/watch?v=abc")

        assert transcript == "Hello world transcript"
        assert meta.title == "Test"
        mock_transcribe.assert_called_once_with(audio_file)

    @patch("src.transcriber.transcribe_audio")
    @patch("src.transcriber.download_audio")
    def test_cleanup_on_failure(self, mock_download, mock_transcribe, tmp_path):
        audio_file = tmp_path / "download.m4a"
        audio_file.write_bytes(b"fake audio")

        metadata = YouTubeMetadata(title="Test", channel="Ch")
        mock_download.return_value = (audio_file, metadata)
        mock_transcribe.side_effect = ParseError("empty transcription")

        from src.transcriber import fetch_youtube_transcript
        with pytest.raises(ParseError):
            fetch_youtube_transcript("https://youtube.com/watch?v=abc")

        # Temp directory should be cleaned up by finally block
        assert not tmp_path.exists()
