import pytest
import yaml
from internals.core.recipe import Ingredient, Recipe
from internals.Utils.obsidian import file_stem, render_note


def test_note():
    r = Recipe(
        title='Pâtes "citron"',
        category="Plat",
        servings="2: grandes",
        ingredients=[
            Ingredient(name="spaghetti", quantity="200 g"),
            Ingredient(name="parmesan", quantity=None),
            Ingredient(name="1 citron", quantity=""),
        ],
        steps=["Cuire", "Servir"],
    )
    note = render_note(r, "https://x.fr/a")
    assert note.startswith("---\n")
    props = yaml.safe_load(note.split("---")[1])
    assert props == {
        "categorie": "Plat",
        "portions": "2: grandes",
        "source": "https://x.fr/a",
        "tags": ["recette"],
    }
    assert "- [ ] 200 g spaghetti\n- [ ] parmesan (quantité non précisée)\n- [ ] 1 citron\n" in note
    assert "## Étapes\n1. Cuire\n2. Servir\n" in note
    assert "## Astuces" not in note


def test_all_properties_and_tips():
    r = Recipe(
        title="Cake", prep_time="10 min", cook_time="40 min", difficulty="Facile",
        ingredients=[Ingredient(name="farine", quantity="1 kg")], steps=["Cuire"], tips=["Servir tiède"],
    )
    note = render_note(r, "https://x.fr/a")
    props = yaml.safe_load(note.split("---")[1])
    assert (props["temps_preparation"], props["temps_cuisson"], props["difficulte"]) == (
        "10 min", "40 min", "Facile",
    )
    assert "## Astuces\n- Servir tiède\n" in note


def test_multiline_step_stays_one_item():
    r = Recipe(title="x", ingredients=[Ingredient(name="sel\nfin", quantity="")], steps=["Cuire\n# fort"])
    note = render_note(r, "https://x.fr/a")
    assert "- [ ] sel fin\n" in note and "1. Cuire # fort\n" in note


@pytest.mark.parametrize(
    "title,stem",
    [
        ("Bœuf / carottes: facile?", "Bœuf carottes facile"),
        ("..[Tarte]#1", "Tarte1"),
        ("???", "Recette"),
        ("Tarte 🍓 d'été", "Tarte 🍓 d'été"),
    ],
)
def test_stem(title, stem):
    assert file_stem(title) == stem


def test_stem_length():
    assert len(file_stem("a" * 300)) == 100


def test_steps_already_numbered_by_the_source():
    r = Recipe(
        title="x",
        ingredients=[Ingredient(name="sel", quantity="")],
        steps=["1. Couper", "2) Cuire", "1.5 l d'eau à bouillir", "3 oeufs à battre"],
    )
    assert r.steps == ["Couper", "Cuire", "1.5 l d'eau à bouillir", "3 oeufs à battre"]
