"""Garde-fous contre les valeurs inventées par le LLM."""

import re
from typing import Optional, Set

from internals.core.recipe import Recipe

# "un/une/one" sont exclus : trop fréquents pour prouver quoi que ce soit.
_WORDS = {
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
    "neuf": 9, "dix": 10, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30,
    "quarante": 40, "cinquante": 50, "soixante": 60,
    "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60,
}
# Au-delà, aucun four domestique : le modèle a mal converti des degrés Fahrenheit.
_MAX_CELSIUS = 300


def _numbers(text: str) -> Set[int]:
    found = {int(n) for n in re.findall(r"\d+", text)}
    return found | {_WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in _WORDS}


def ground(recipe: Recipe, source: str) -> Recipe:
    """Retire les durées et portions absentes de la source, corrige les °F."""
    known = _numbers(source)
    # "degrés" en français désigne des °C ; "degrees" en anglais, non.
    celsius_in_source = re.search(r"°\s*c\b|celsius|degr[ée]s?\b", source, re.IGNORECASE)

    def check(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value if {int(n) for n in re.findall(r"\d+", value)} <= known else None

    def temperature(match: re.Match) -> str:
        if int(match.group(1)) > _MAX_CELSIUS and not celsius_in_source:
            return f"{match.group(1)}°F"
        return match.group()

    return recipe.model_copy(
        update={
            "prep_time": check(recipe.prep_time),
            "cook_time": check(recipe.cook_time),
            "servings": check(recipe.servings),
            "steps": [re.sub(r"(\d+)\s*°\s*C\b", temperature, s) for s in recipe.steps],
        }
    )
