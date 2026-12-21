import pytest
from internals import pipeline
from internals.core.Downloading.video import Video
from internals.core.links import parse_link
from internals.core.recipe import Ingredient, Recipe, RecipeError

RECIPE = Recipe(title="x", ingredients=[Ingredient(name="sel", quantity="")], steps=["Cuire"])
VIDEO = parse_link("https://www.tiktok.com/@chef/video/1")


@pytest.fixture
def world(monkeypatch):
    class World:
        description, transcription, asked = "", "", []

    World.asked, World.pages = [], []

    def extract(self, transcription, description, model, page=""):
        if page:
            World.pages.append(page)
        else:
            World.asked.append((transcription, description))
        return RECIPE

    monkeypatch.setattr(pipeline, "fetch_video", lambda link, d: Video("/w/v", World.description))
    monkeypatch.setattr(pipeline, "speak_to_text", lambda path, d: World.transcription)
    monkeypatch.setattr(pipeline.OllamaClient, "extract_recipe", extract)
    return World


def run(link):
    steps = []
    return pipeline.process(link, "/w", steps.append), steps


def test_silent_video_uses_description(world):
    world.description = "200 g de farine"
    recipe, steps = run(VIDEO)
    assert recipe is RECIPE
    assert world.asked == [("", "200 g de farine")]
    assert len(steps) == 3


def test_nothing_to_read(world):
    with pytest.raises(RecipeError, match="Ni voix ni description dans cette vidéo."):
        run(VIDEO)
    assert world.asked == []


@pytest.fixture
def page(world, monkeypatch):
    def serve(html):
        monkeypatch.setattr(pipeline, "fetch_public", lambda url: (url, html))

    return serve


def test_structured_website_skips_llm(world, page, monkeypatch):
    page("<html>recette structurée</html>")
    monkeypatch.setattr(pipeline.RecipbyWebsite, "parse_recipe", staticmethod(lambda html, url: RECIPE))
    recipe, _ = run(parse_link("https://site.fr/r"))
    assert recipe is RECIPE and world.asked == []


BLOG = "<article><h1>Sablés</h1><p>" + "260 g de farine, 1 oeuf. Mélange puis cuis 12 min. " * 5 + "</p></article>"


def test_free_text_website_goes_to_llm(world, page):
    page(BLOG)
    recipe, steps = run(parse_link("https://blog.fr/sables"))
    assert recipe is RECIPE
    assert world.pages and "260 g de farine" in world.pages[0]
    assert steps[-1] == "Extraction de la recette..."


def test_page_without_text_is_refused_without_llm(world, page):
    page("<html><body><nav>Accueil</nav><p>Bienvenue</p></body></html>")
    with pytest.raises(RecipeError, match="Aucune recette trouvée sur cette page."):
        run(parse_link("https://site.fr/"))
    assert world.pages == []
