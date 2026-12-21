import subprocess

import pytest
import requests
import yt_dlp
from internals.core.Convertion import speak_to_text as stt
from internals.core.Convertion import whisper_client
from internals.core.Downloading import video
from internals.core.links import parse_link
from internals.core.recipe import RecipeError, TransientError


@pytest.fixture
def ydl(monkeypatch, tmp_path):
    class Fake:
        calls, info, error = [], {}, None

        def __init__(self, options):
            Fake.options = options

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def extract_info(self, url, download):
            Fake.calls.append((url, download))
            if Fake.error:
                raise Fake.error
            return Fake.info

    Fake.calls = []
    monkeypatch.setattr(video.yt_dlp, "YoutubeDL", Fake)
    return Fake


REEL = "https://www.instagram.com/reel/ABC/"


def test_instagram_has_description(ydl, tmp_path):
    ydl.info = {"description": "200 g de farine", "requested_downloads": [{"filepath": "/w/video.m4a"}]}
    result = video.fetch_video(parse_link(REEL), str(tmp_path))
    assert (result.path, result.description) == ("/w/video.m4a", "200 g de farine")
    assert ydl.calls == [(REEL, True)]
    assert ydl.options["outtmpl"].startswith(str(tmp_path))


def test_carousel_uses_first_video(ydl, tmp_path):
    ydl.info = {
        "description": "Ma recette",
        "entries": [{"requested_downloads": [{"filepath": "/w/1.mp4"}]}, {}],
    }
    result = video.fetch_video(parse_link(REEL), str(tmp_path))
    assert (result.path, result.description) == ("/w/1.mp4", "Ma recette")


def test_share_link_is_resolved(ydl, tmp_path, monkeypatch):
    final = "https://www.instagram.com/reel/XYZ/"
    monkeypatch.setattr(video, "fetch_public", lambda url: (final, ""))
    ydl.info = {"requested_downloads": [{"filepath": "/w/v.mp4"}]}
    result = video.fetch_video(parse_link("https://www.instagram.com/share/reel/ABC"), str(tmp_path))
    assert ydl.calls == [(final, True)]
    assert result.description == ""


@pytest.mark.parametrize("info", [None, {}, {"entries": []}])
def test_nothing_downloaded(ydl, tmp_path, info):
    ydl.info = info
    with pytest.raises(RecipeError, match="Vidéo inaccessible"):
        video.fetch_video(parse_link(REEL), str(tmp_path))


def test_download_error(ydl, tmp_path):
    ydl.error = yt_dlp.utils.DownloadError("login required")
    with pytest.raises(RecipeError, match="Vidéo inaccessible"):
        video.fetch_video(parse_link(REEL), str(tmp_path))


@pytest.fixture
def tools(monkeypatch):
    """Faux ffprobe/ffmpeg."""

    class Tools:
        streams, commands, ffmpeg_fails = "0\n", [], False

    def run(command, **kwargs):
        Tools.commands.append(command)
        if command[0] == "ffmpeg":
            if Tools.ffmpeg_fails:
                raise subprocess.CalledProcessError(1, command)
            open(command[-1], "wb").close()
        return subprocess.CompletedProcess(command, 0, stdout=Tools.streams)

    Tools.commands = []
    monkeypatch.setattr(stt.subprocess, "run", run)
    return Tools


def test_no_audio_returns_empty(tools, tmp_path, monkeypatch):
    tools.streams = ""
    monkeypatch.setattr(whisper_client.requests, "post", lambda *a, **k: pytest.fail("Whisper appelé"))
    assert stt.speak_to_text("/w/v.mp4", str(tmp_path)) == ""


def test_transcribes_mono_16k(tools, tmp_path, monkeypatch):
    class Ok:
        status_code = 200

        def json(self):
            return {"text": " Bonjour "}

    monkeypatch.setattr(whisper_client.requests, "post", lambda *a, **k: Ok())
    assert stt.speak_to_text("/w/v.mp4", str(tmp_path)) == "Bonjour"
    ffmpeg = " ".join(tools.commands[-1])
    assert "-ac 1" in ffmpeg and "-ar 16000" in ffmpeg


def test_unreadable_audio(tools, tmp_path):
    tools.ffmpeg_fails = True
    with pytest.raises(RecipeError):
        stt.speak_to_text("/w/v.mp4", str(tmp_path))


def test_whisper_down(tools, tmp_path, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(whisper_client.requests, "post", down)
    with pytest.raises(TransientError):
        stt.speak_to_text("/w/v.mp4", str(tmp_path))


def test_whisper_error_status(tools, tmp_path, monkeypatch):
    class Broken:
        status_code = 500

    monkeypatch.setattr(whisper_client.requests, "post", lambda *a, **k: Broken())
    with pytest.raises(TransientError):
        stt.speak_to_text("/w/v.mp4", str(tmp_path))


# --- vrai yt-dlp, sans réseau ---


@pytest.mark.parametrize(
    "url",
    [
        "https://www.tiktok.com/@chef",
        "https://www.tiktok.com/@chef/live",
        "https://www.instagram.com/chef/",
        "https://www.instagram.com/stories/chef/1/",
    ],
)
def test_profile_or_live_is_refused_without_download(url, tmp_path, monkeypatch):
    def no_network(*a, **k):
        pytest.fail("appel réseau")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "urlopen", no_network)
    with pytest.raises(RecipeError, match="Partage la vidéo elle-même"):
        video.fetch_video(parse_link(url), str(tmp_path))


@pytest.mark.parametrize("url", ["https://www.tiktok.com/@chef/video/1234567890123456789", REEL])
def test_network_outage_is_transient(url, tmp_path, monkeypatch):
    from yt_dlp.networking.exceptions import TransportError

    def down(*a, **k):
        raise TransportError("connexion refusée")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "urlopen", down)
    monkeypatch.setattr("time.sleep", lambda s: None)
    with pytest.raises(TransientError):
        video.fetch_video(parse_link(url), str(tmp_path))


def test_slow_disk_is_transient_not_unreadable(tools, tmp_path, monkeypatch):
    # Disque saturé : ffprobe dépasse son délai. Ce n'est pas la faute de la vidéo.
    def slow(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs.get("timeout"))

    monkeypatch.setattr(stt.subprocess, "run", slow)
    with pytest.raises(TransientError):
        stt.speak_to_text("/w/v.mp4", str(tmp_path))
