"""Reconnaissance des liens partagés depuis l'iPhone."""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

Kind = Literal["tiktok", "instagram", "web"]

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
        # Les paramètres de partage changent à chaque envoi.
        key = urlunsplit((parts.scheme.lower(), host, parts.path.rstrip("/"), "", ""))
    return Link(url=url, kind=kind, key=key)
