"""Mise en forme d'une recette pour Obsidian."""

import json
import re

from internals.core.recipe import Ingredient, Recipe


def _line(text: str) -> str:
    return " ".join(text.split())


def file_stem(title: str) -> str:
    """Nom de fichier sans extension, accepté par iOS et par les liens Obsidian."""
    stem = _line(re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', "", title)).lstrip(". ")
    return stem[:100].rstrip(". ") or "Recette"


def ingredient_text(ingredient: Ingredient) -> str:
    if ingredient.quantity is None:
        return f"{_line(ingredient.name)} (quantité non précisée)"
    return _line(f"{ingredient.quantity} {ingredient.name}")


def render_note(recipe: Recipe, source: str) -> str:
    properties = {
        "categorie": recipe.category,
        "portions": recipe.servings,
        "temps_preparation": recipe.prep_time,
        "temps_cuisson": recipe.cook_time,
        "difficulte": recipe.difficulty,
        "source": source,
    }
    lines = ["---"]
    # Une chaîne JSON est aussi une chaîne YAML valide.
    lines += [
        f"{name}: {json.dumps(value, ensure_ascii=False)}"
        for name, value in properties.items()
        if value
    ]
    lines += ["tags: [recette]", "---", "## Ingrédients"]
    lines += [f"- [ ] {ingredient_text(i)}" for i in recipe.ingredients]
    lines += ["", "## Étapes"]
    lines += [f"{n}. {_line(step)}" for n, step in enumerate(recipe.steps, 1)]
    if recipe.tips:
        lines += ["", "## Astuces"]
        lines += [f"- {_line(tip)}" for tip in recipe.tips]
    return "\n".join(lines) + "\n"
