import pytest
from internals.core.links import parse_link


@pytest.mark.parametrize(
    "text,kind,key",
    [
        ("Regarde ! https://vm.tiktok.com/ABC/ trop bon", "tiktok", "https://vm.tiktok.com/ABC"),
        ("https://www.tiktok.com/@chef/video/7123456789?is_from_webapp=1", "tiktok", "tiktok:7123456789"),
        ("https://www.tiktok.com/video/7123456789", "tiktok", "tiktok:7123456789"),
        ("https://m.tiktok.com/v/1.html?x=1", "tiktok", "https://m.tiktok.com/v/1.html"),
        ("https://www.instagram.com/reel/ABC/?igsh=x", "instagram", "instagram:ABC"),
        ("https://www.instagram.com/p/ABC/", "instagram", "instagram:ABC"),
        ("https://www.instagram.com/share/reel/ABC", "instagram", "https://www.instagram.com/share/reel/ABC"),
        ("https://www.instagram.com/chef/reel/ABC/", "instagram", "instagram:ABC"),
        ("https://site.fr/r?id=3", "web", "https://site.fr/r?id=3"),
        ("https://tiktok.com.pirate.fr/x", "web", "https://tiktok.com.pirate.fr/x"),
    ],
)
def test_parse(text, kind, key):
    link = parse_link(text)
    assert (link.kind, link.key) == (kind, key)


def test_url_is_kept_intact_for_download():
    assert parse_link("Voir https://vm.tiktok.com/ABC/?a=1.").url == "https://vm.tiktok.com/ABC/?a=1"


@pytest.mark.parametrize("text", ["", "bonjour", "file:///etc/passwd", "http://", "http://[oups"])
def test_no_link(text):
    with pytest.raises(ValueError, match="Aucun lien trouvé."):
        parse_link(text)


from internals.core import links
from internals.core.links import resolve_share
from internals.core.recipe import RecipeError, TransientError


@pytest.fixture
def redirects(monkeypatch):
    table = {}

    def final_url(url, timeout):
        assert timeout <= 5
        result = table[url]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(links, "final_url", final_url)
    return table


def test_short_links_of_one_video_share_a_key(redirects):
    redirects["https://vm.tiktok.com/AAA/"] = "https://www.tiktok.com/@chef/video/7123?_r=1"
    redirects["https://vm.tiktok.com/BBB/"] = "https://www.tiktok.com/@chef/video/7123?_r=2"
    a = resolve_share(parse_link("https://vm.tiktok.com/AAA/"))
    b = resolve_share(parse_link("https://vm.tiktok.com/BBB/"))
    assert a.key == b.key == parse_link("https://www.tiktok.com/@chef/video/7123").key
    assert a.url == "https://www.tiktok.com/@chef/video/7123?_r=1"


def test_instagram_share_link(redirects):
    redirects["https://www.instagram.com/share/reel/XYZ"] = "https://www.instagram.com/reel/REAL/"
    assert resolve_share(parse_link("https://www.instagram.com/share/reel/XYZ")).key == "instagram:REAL"


@pytest.mark.parametrize(
    "outcome",
    [
        TransientError("lent"),
        RecipeError("adresse interdite"),
        "https://www.tiktok.com/login",
        "https://site.fr/ailleurs",
    ],
)
def test_unresolved_short_link_is_kept_as_is(redirects, outcome):
    redirects["https://vm.tiktok.com/AAA/"] = outcome
    link = parse_link("https://vm.tiktok.com/AAA/")
    assert resolve_share(link) == link


def test_direct_links_are_not_resolved(redirects):
    for text in ("https://www.tiktok.com/@chef/video/7123", "https://site.fr/r"):
        link = parse_link(text)
        assert resolve_share(link) == link
