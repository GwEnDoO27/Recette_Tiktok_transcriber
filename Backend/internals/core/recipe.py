"""Modèle d'une recette et erreurs du traitement."""

import re
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, field_validator


class RecipeError(Exception):
    """Échec définitif ; le message est montré à l'utilisateur."""


class TransientError(Exception):
    """Échec passager : le job mérite une nouvelle tentative."""


class Ingredient(BaseModel):
    name: str
    # None : quantité non précisée. "" : quantité déjà incluse dans le nom.
    quantity: Optional[str]


def _require_all(schema: dict) -> None:
    """Oblige le LLM à se prononcer sur chaque champ, quitte à répondre null."""
    schema["required"] = list(schema["properties"])


class Recipe(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_all)

    # Les contrôles ci-dessous sont volontairement absents du schéma JSON :
    # imposer une liste non vide au LLM le pousserait à inventer une recette.
    title: str
    category: Optional[str] = None
    servings: Optional[str] = None
    prep_time: Optional[str] = None
    cook_time: Optional[str] = None
    difficulty: Optional[str] = None
    ingredients: List[Ingredient]
    steps: List[str]
    tips: List[str] = []

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("titre vide")
        return value

    @field_validator("ingredients")
    @classmethod
    def _ingredients(cls, value: List[Ingredient]) -> List[Ingredient]:
        value = [i for i in value if i.name.strip()]
        if not value:
            raise ValueError("aucun ingrédient")
        return value

    @field_validator("steps")
    @classmethod
    def _steps(cls, value: List[str]) -> List[str]:
        # La note numérote déjà les étapes.
        value = [re.sub(r"^\d+[.)]\s+", "", step.strip()) for step in value]
        value = [step for step in value if step]
        if not value:
            raise ValueError("aucune étape")
        return value
