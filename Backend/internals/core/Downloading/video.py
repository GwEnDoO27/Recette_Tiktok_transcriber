"""Téléchargement des vidéos TikTok et Instagram."""

import os
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

import yt_dlp  # type: ignore
from yt_dlp.networking.exceptions import HTTPError, TransportError  # type: ignore

from internals.core.Downloading.safe_http import fetch_public
from internals.core.links import Link
from internals.core.recipe import RecipeError, TransientError

UNAVAILABLE = "Vidéo inaccessible : elle est peut-être privée, supprimée ou bloquée."
NOT_A_VIDEO = "Ce lien n'est pas une vidéo. Partage la vidéo elle-même, pas un profil ou un live."
# Noms exacts des extracteurs yt-dlp. Sans cette liste, un lien de profil
# téléchargerait toutes les vidéos du compte.
EXTRACTORS = ["TikTok", r"vm\.tiktok", "Instagram"]


def _is_outage(error: Optional[BaseException]) -> bool:
    """Cherche une panne réseau derrière l'erreur de yt-dlp."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, HTTPError):
            return error.status == 429 or error.status >= 500
        if isinstance(error, TransportError):
            return True
        exc_info = getattr(error, "exc_info", None) or (None, None)
        error = getattr(error, "cause", None) or exc_info[1] or error.__cause__
    return False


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
        "allowed_extractors": EXTRACTORS,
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
        if "No suitable extractor" in str(e):
            raise RecipeError(NOT_A_VIDEO)
        if _is_outage(e):
            raise TransientError(f"{link.kind.capitalize()} ne répond pas pour le moment.")
        raise RecipeError(UNAVAILABLE)

    # Un carrousel Instagram contient plusieurs médias : on garde le premier.
    for media in [info, *(info.get("entries") or [])]:
        downloads = (media or {}).get("requested_downloads")
        if downloads:
            description = info.get("description") or media.get("description") or ""
            return Video(path=downloads[0]["filepath"], description=description)
    raise RecipeError(UNAVAILABLE)
