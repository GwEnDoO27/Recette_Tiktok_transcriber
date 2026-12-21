"""Reconnaissance des liens partagés depuis l'iPhone."""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from internals.core.Downloading.safe_http import final_url
from internals.core.recipe import RecipeError, TransientError

Kind = Literal["tiktok", "instagram", "web"]

# Identifiant de la vidéo dans les adresses complètes.
_VIDEO_ID = {
    "tiktok": re.compile(r"^(?:/@[^/]+)?/video/(\d+)"),
    "instagram": re.compile(r"^(?:/[^/]+)?/(?:reels?|p|tv)/([\w-]+)"),
}
# Un lien court change à chaque partage : on suit sa redirection.
RESOLVE_TIMEOUT = 5

_URL = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)


@dataclass(frozen=True)
class Link:
    url: str
    kind: Kind
    key: str  # identifie le contenu, pour ne pas traiter deux fois le même lien


def _is_host(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def parse_link(text: str) -> Link:
    """Trouve le premier lien http(s) dans le texte partagé."""
    match = _URL.search(text)
    if not match:
        raise ValueError("Aucun lien trouvé.")
    url = match.group().rstrip(".,;!)»'")
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        host = None
    if not host:
        raise ValueError("Aucun lien trouvé.")

    kind: Kind = "web"
    if _is_host(host, "tiktok.com"):
        kind = "tiktok"
    elif _is_host(host, "instagram.com"):
        kind = "instagram"

    if kind == "web":
        key = url
    else:
        video_id = _VIDEO_ID[kind].match(parts.path)
        if video_id and not parts.path.startswith("/share/"):
            key = f"{kind}:{video_id.group(1)}"
        else:
            # Les paramètres de partage changent à chaque envoi.
            key = urlunsplit((parts.scheme.lower(), host, parts.path.rstrip("/"), "", ""))
    return Link(url=url, kind=kind, key=key)


def resolve_share(link: Link) -> Link:
    """Remplace un lien court par celui de la vidéo, pour reconnaître un renvoi."""
    if link.kind == "web" or not link.key.startswith("http"):  # déjà identifiée
        return link
    try:
        resolved = parse_link(final_url(link.url, timeout=RESOLVE_TIMEOUT))
    except (RecipeError, TransientError, ValueError) as e:
        print(f"Lien court non résolu ({link.url}): {e}")
        return link
    if resolved.kind != link.kind or resolved.key.startswith("http"):
        return link
    return resolved
