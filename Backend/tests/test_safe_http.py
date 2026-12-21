import socket

import pytest
import requests
from internals.core.Downloading import safe_http
from internals.core.Downloading.safe_http import fetch_public, final_url
from internals.core.recipe import RecipeError, TransientError


class Response:
    def __init__(self, status=200, body=b"<p>ok</p>", headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}

    def iter_content(self, size):
        for i in range(0, len(self.body), size):
            yield self.body[i : i + size]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


@pytest.fixture
def web(monkeypatch):
    """Faux DNS et faux Web : pages[url] -> Response, hosts[nom] -> IP."""
    pages, hosts, asked = {}, {}, []

    def resolve(host, port, *a, **k):
        ip = hosts.get(host, host)
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (ip, port))]

    def get(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        asked.append(url)
        return pages[url]

    monkeypatch.setattr(safe_http.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(safe_http.requests, "get", get)
    web.pages, web.hosts, web.asked = pages, hosts, asked
    return web


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "10.0.0.1", "169.254.1.1", "[::1]", "[::ffff:127.0.0.1]", "interne.fr"],
)
def test_rejects_private(web, host):
    web.hosts["interne.fr"] = "192.168.1.2"
    with pytest.raises(RecipeError):
        fetch_public(f"http://{host}/")
    assert web.asked == []


def test_rejects_other_schemes(web):
    with pytest.raises(RecipeError):
        fetch_public("file:///etc/passwd")


def test_follows_relative_redirect(web):
    web.hosts["site.fr"] = "93.184.216.34"
    web.pages["https://site.fr/a"] = Response(302, headers={"Location": "/b"})
    web.pages["https://site.fr/b"] = Response(body="<p>Crème</p>".encode())
    assert fetch_public("https://site.fr/a") == ("https://site.fr/b", "<p>Crème</p>")


def test_rejects_redirect_to_private(web):
    web.hosts["site.fr"] = "93.184.216.34"
    web.pages["https://site.fr/a"] = Response(302, headers={"Location": "http://127.0.0.1/"})
    with pytest.raises(RecipeError):
        fetch_public("https://site.fr/a")
    assert web.asked == ["https://site.fr/a"]


def test_redirect_loop(web):
    web.hosts["site.fr"] = "93.184.216.34"
    web.pages["https://site.fr/a"] = Response(302, headers={"Location": "/a"})
    with pytest.raises(RecipeError):
        fetch_public("https://site.fr/a")
    assert len(web.asked) == 6


def test_too_large(web):
    web.hosts["site.fr"] = "93.184.216.34"
    web.pages["https://site.fr/a"] = Response(body=b"a" * (5 * 1024 * 1024 + 1))
    with pytest.raises(RecipeError, match="volumineuse"):
        fetch_public("https://site.fr/a")


def test_site_errors(web, monkeypatch):
    web.hosts["site.fr"] = "93.184.216.34"
    web.pages["https://site.fr/a"] = Response(403)
    web.pages["https://site.fr/b"] = Response(503)
    with pytest.raises(RecipeError, match="403"):
        fetch_public("https://site.fr/a")
    with pytest.raises(TransientError):
        fetch_public("https://site.fr/b")

    def down(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(safe_http.requests, "get", down)
    with pytest.raises(TransientError):
        fetch_public("https://site.fr/a")


def test_dns_outage_is_transient_but_unknown_site_is_final(monkeypatch):
    def fail(code):
        def resolve(*a, **k):
            raise socket.gaierror(code, "dns")

        monkeypatch.setattr(safe_http.socket, "getaddrinfo", resolve)

    fail(socket.EAI_AGAIN)
    with pytest.raises(TransientError):
        fetch_public("https://site.fr/a")
    fail(socket.EAI_NONAME)
    with pytest.raises(RecipeError, match="introuvable"):
        fetch_public("https://site.fr/a")


class Unread(Response):
    def iter_content(self, size):
        pytest.fail("le corps de la page a été lu")


def test_final_url_follows_redirects_without_reading_pages(web):
    web.hosts["vm.tiktok.com"] = web.hosts["www.tiktok.com"] = "93.184.216.34"
    web.pages["https://vm.tiktok.com/A/"] = Unread(301, headers={"Location": "https://www.tiktok.com/@c/video/1"})
    web.pages["https://www.tiktok.com/@c/video/1"] = Unread(200)
    assert final_url("https://vm.tiktok.com/A/", timeout=5) == "https://www.tiktok.com/@c/video/1"


def test_final_url_refuses_private_hops(web):
    web.hosts["vm.tiktok.com"] = "93.184.216.34"
    web.pages["https://vm.tiktok.com/A/"] = Unread(301, headers={"Location": "http://10.0.0.1/"})
    with pytest.raises(RecipeError):
        final_url("https://vm.tiktok.com/A/", timeout=5)
