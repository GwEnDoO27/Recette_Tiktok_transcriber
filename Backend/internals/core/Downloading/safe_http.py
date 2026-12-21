"""Téléchargement de pages, limité aux adresses publiques d'Internet."""

import ipaddress
import socket
from typing import Any, Callable, Tuple, TypeVar
from urllib.parse import urljoin, urlsplit

import requests  # type: ignore
from bs4.dammit import UnicodeDammit

from internals.core.recipe import RecipeError, TransientError

T = TypeVar("T")
MAX_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = 20
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5",
}


def _check_public(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise RecipeError("Ce lien n'est pas une page web.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
        infos = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError) as e:
        if isinstance(e, socket.gaierror) and e.errno == socket.EAI_AGAIN:
            raise TransientError("Le site ne répond pas.")
        raise RecipeError("Site introuvable.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise RecipeError("Cette adresse n'est pas autorisée.")


def _follow(url: str, timeout: float, read: Callable[[Any], T]) -> Tuple[str, T]:
    """Suit les redirections en vérifiant chaque adresse, puis lit la page avec read."""
    for _ in range(MAX_REDIRECTS + 1):
        _check_public(url)
        try:
            with requests.get(
                url, headers=HEADERS, timeout=timeout, stream=True, allow_redirects=False
            ) as response:
                location = response.headers.get("Location")
                if 300 <= response.status_code < 400 and location:
                    url = urljoin(url, location)
                    continue
                if response.status_code >= 500:
                    raise TransientError("Le site est momentanément indisponible.")
                if response.status_code >= 400:
                    raise RecipeError(
                        f"Le site a refusé la page (erreur {response.status_code})."
                    )
                return url, read(response)
        except requests.RequestException:
            raise TransientError("Le site ne répond pas.")
    raise RecipeError("Trop de redirections.")


def _read_body(response: Any) -> str:
    body = b""
    for chunk in response.iter_content(65536):
        body += chunk
        if len(body) > MAX_BYTES:
            raise RecipeError("Page trop volumineuse.")
    return UnicodeDammit(body, ["utf-8"]).unicode_markup or ""


def fetch_public(url: str) -> Tuple[str, str]:
    """Renvoie l'URL finale et le HTML, en vérifiant chaque redirection."""
    return _follow(url, TIMEOUT, _read_body)


def final_url(url: str, timeout: float) -> str:
    """Adresse finale d'un lien court, sans télécharger la page."""
    return _follow(url, timeout, lambda response: None)[0]
