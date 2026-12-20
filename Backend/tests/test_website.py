import json

import pytest
from internals.core.Downloading import Url
from internals.core.Downloading.Url import RecipbyWebsite
from internals.core.recipe import Ingredient, RecipeError


def page(monkeypatch, html):
    monkeypatch.setattr(Url, "fetch_public", lambda url: (url, html))
    return RecipbyWebsite.extract_from_website("https://inconnu.fr/r")


def test_website_steps_not_numbered(monkeypatch):
    recipe = page(
        monkeypatch,
        "<html><h1>Tarte</h1><ul class='ingredients'><li>1 <b>pomme</b></li></ul>"
        "<ol class='steps'><li>Couper</li><li>Cuire</li></ol></html>",
    )
    assert recipe.title == "Tarte"
    assert recipe.ingredients == [Ingredient(name="1 pomme", quantity="")]
    assert recipe.steps == ["Couper", "Cuire"]


def test_unknown_site_with_structured_data(monkeypatch):
    data = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": "Crêpes",
        "recipeIngredient": ["250 g de farine"],
        "recipeInstructions": [
            {"@type": "HowToStep", "text": "Mélanger"},
            {"@type": "HowToStep", "text": "Cuire"},
        ],
        "recipeYield": "4",
        "cookTime": "PT20M",
    }
    recipe = page(
        monkeypatch,
        f"<html><script type='application/ld+json'>{json.dumps(data)}</script></html>",
    )
    assert (recipe.title, recipe.cook_time) == ("Crêpes", "20 min")
    assert recipe.prep_time is None
    assert recipe.ingredients == [Ingredient(name="250 g de farine", quantity="")]
    assert recipe.steps == ["Mélanger", "Cuire"]
    assert "4" in recipe.servings


def test_page_without_recipe(monkeypatch):
    with pytest.raises(RecipeError, match="Aucune recette trouvée sur cette page."):
        page(monkeypatch, "<html><h1>Accueil</h1><p>Bienvenue</p></html>")
