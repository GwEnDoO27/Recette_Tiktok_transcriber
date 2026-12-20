"""Téléchargement des vidéos TikTok et Instagram."""

import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import yt_dlp  # type: ignore

from internals.core.Downloading.safe_http import fetch_public
from internals.core.links import Link
from internals.core.recipe import RecipeError

UNAVAILABLE = "Vidéo inaccessible : elle est peut-être privée, supprimée ou bloquée."


@dataclass(frozen=True)
class Video:
    path: str
    description: str


def fetch_video(link: Link, workdir: str) -> Video:
    """Télécharge le son (ou la vidéo à défaut) et la description en un appel."""
    url = link.url
    if link.kind == "instagram" and re.match(r"/share/", urlsplit(url).path):
        url, _ = fetch_public(url)

    options = {
        "outtmpl": os.path.join(workdir, "video.%(autonumber)s.%(ext)s"),
        "format": "bestaudio/best",
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
        "socket_timeout": 30,
        "retries": 5,
        "extractor_retries": 3,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True) or {}
    except yt_dlp.utils.YoutubeDLError as e:
        print(f"yt-dlp: {e}")
        raise RecipeError(UNAVAILABLE)

    # Un carrousel Instagram contient plusieurs médias : on garde le premier.
    for media in [info, *(info.get("entries") or [])]:
        downloads = (media or {}).get("requested_downloads")
        if downloads:
            description = info.get("description") or media.get("description") or ""
            return Video(path=downloads[0]["filepath"], description=description)
    raise RecipeError(UNAVAILABLE)
