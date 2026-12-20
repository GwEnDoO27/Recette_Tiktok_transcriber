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

    World.asked = []

    def extract(self, transcription, description, model):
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


def test_website_skips_llm(world, monkeypatch):
    monkeypatch.setattr(pipeline.RecipbyWebsite, "extract_from_website", staticmethod(lambda url: RECIPE))
    recipe, _ = run(parse_link("https://site.fr/r"))
    assert recipe is RECIPE and world.asked == []
