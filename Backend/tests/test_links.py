import pytest
from internals.core.links import parse_link


@pytest.mark.parametrize(
    "text,kind,key",
    [
        ("Regarde ! https://vm.tiktok.com/ABC/ trop bon", "tiktok", "https://vm.tiktok.com/ABC"),
        ("https://m.tiktok.com/v/1.html?x=1", "tiktok", "https://m.tiktok.com/v/1.html"),
        ("https://www.instagram.com/reel/ABC/?igsh=x", "instagram", "https://www.instagram.com/reel/ABC"),
        ("https://www.instagram.com/share/reel/ABC", "instagram", "https://www.instagram.com/share/reel/ABC"),
        ("https://www.instagram.com/chef/reel/ABC/", "instagram", "https://www.instagram.com/chef/reel/ABC"),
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
