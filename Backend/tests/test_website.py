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

ING = "<h1>Tarte</h1><ul class='ingredients'><li>200 g farine</li><li>2 oeufs</li></ul>"


@pytest.mark.parametrize(
    "html",
    [
        "<div class='step'>Couper les pommes</div><div class='step'>Étaler la pâte</div><div class='step'>Cuire au four</div>",
        "<div class='steps'><div class='step'>Couper les pommes</div><div class='step'>Étaler la pâte</div><div class='step'>Cuire au four</div></div>",
        "<div class='preparation'><p>Couper les pommes</p><p>Étaler la pâte</p><p>Cuire au four</p></div>",
        "<div class='preparation-time'>Préparation 10 min</div><div class='preparation'><ol><li>Couper les pommes</li><li>Étaler la pâte</li><li>Cuire au four</li></ol></div>",
    ],
)
def test_every_step_block_is_kept(monkeypatch, html):
    assert page(monkeypatch, ING + html).steps == ["Couper les pommes", "Étaler la pâte", "Cuire au four"]


@pytest.mark.parametrize("name", ["recipe", "recipe-steps"])
def test_ingredients_are_never_taken_for_steps(monkeypatch, name):
    with pytest.raises(RecipeError):
        page(monkeypatch, f"<div class='{name}'>{ING}Mélanger le tout puis cuire longuement au four.</div>")


from internals.core.Downloading.Url import page_text


def test_page_text_keeps_the_article_only():
    html = (
        "<html><head><style>p{}</style><script>var x=1</script></head><body>"
        "<nav>Accueil Contact</nav><header>Mon blog</header>"
        "<article><h1>Sablés</h1><p>260 g de farine</p><p>Mélange le beurre</p>"
        "<div id='comments'>Trop bon !</div><form>Ton commentaire</form></article>"
        "<aside>Articles récents</aside><footer>© 2016</footer></body></html>"
    )
    assert page_text(html) == "Sablés\n260 g de farine\nMélange le beurre"


def test_page_text_without_article_uses_the_body():
    assert page_text("<body><nav>Menu</nav><div><p>Cuire 10 min</p></div></body>") == "Cuire 10 min"
