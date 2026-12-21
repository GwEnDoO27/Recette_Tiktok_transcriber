from typing import Optional

import requests  # type: ignore
from pydantic import ValidationError

from internals.core.grounding import ground
from internals.core.recipe import Recipe, RecipeError, TransientError

TIMEOUT = (5, 600)
CONTEXT_TOKENS = 8192
MAX_ANSWER_TOKENS = 3000
# Au-delà, Ollama couperait le prompt sans prévenir.
MAX_TRANSCRIPTION = 12000
MAX_DESCRIPTION = 4000

PROMPT = """Tu es un expert en extraction de recettes de cuisine à partir de vidéos TikTok et Instagram.

CONTEXTE: Les vidéos de cuisine contiennent souvent du bruit (hésitations, répétitions, appels à l'action).
Ton rôle est d'extraire UNIQUEMENT le contenu culinaire pertinent.
Si la vidéo ne contient aucune recette, renvoie des listes "ingredients" et "steps" vides.

RÈGLES D'EXTRACTION:

1. TITRE:
   - Déduis un titre clair si non explicitement mentionné
   - Utilise les ingrédients principaux (ex: "Gâteau au chocolat", "Salade César")

2. INGRÉDIENTS:
   - Standardise les quantités: g, kg, ml, L, c. à soupe, c. à café
   - Conserve "une pincée", "un peu de", "au goût" si mentionné
   - "quantity" contient la quantité et l'unité (ex: "200 g de", "3", "1 c. à soupe de"), "name" l'ingrédient seul
   - Reprends toutes les quantités de la description, même "1 citron" ("quantity": "1", "name": "citron")
   - Si la quantité n'est pas donnée: "quantity" vaut null. Ne l'invente JAMAIS
   - Regroupe les ingrédients identiques

3. ÉTAPES:
   - Commence chaque étape par un verbe d'action (Mélanger, Cuire, Préchauffer, etc.)
   - Sois concis mais précis (température, durée, technique)
   - Ignore les répétitions et hésitations
   - Numérotation logique (préparation → cuisson → finition)

4. CONTENU À IGNORER:
   - Appels à l'action ("like", "abonne-toi", "partage", "commente")
   - Transitions non-culinaires ("alors", "du coup", "voilà")
   - Répétitions et hésitations ("euh", "donc euh", redites)

5. MÉTADONNÉES:
   - Utilise null (pas de guillemets) si l'info n'est pas dans la transcription
   - Ne JAMAIS inventer ou supposer des informations

FORMAT DE SORTIE (exemple fictif, n'en reprends aucun contenu):
{
    "title": "Cookies au chocolat",
    "category": "Dessert",
    "servings": null,
    "prep_time": null,
    "cook_time": "12 min",
    "difficulty": "Facile",
    "ingredients": [
        {"name": "farine", "quantity": "200 g de"},
        {"name": "œuf", "quantity": "1"},
        {"name": "pépites de chocolat", "quantity": null}
    ],
    "steps": [
        "Préchauffer le four à 180°C",
        "Mélanger la farine et l'œuf",
        "Cuire 12 minutes"
    ],
    "tips": []
}
"tips" ne contient que des conseils dits dans la vidéo, sinon une liste vide.
"category" est l'une de ces valeurs: Entrée, Plat, Dessert, Boisson, Snack, Accompagnement, Sauce.
"""

DESCRIPTION = """
DESCRIPTION DE LA VIDÉO (plus fiable que la transcription pour les quantités, à utiliser en priorité):
"""

PAGE = """
TEXTE DE LA PAGE WEB À ANALYSER:
"""

TRANSCRIPTION = """
TRANSCRIPTION À ANALYSER:
"""


class OllamaClient:
    def __init__(self, base_url: str = "http://localhost:11434"):
        self.api_generate = f"{base_url}/api/generate"

    def _generate(self, prompt: str, model: str, format: Optional[dict]) -> str:
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": format,
            "options": {
                "temperature": 0.2,
                "num_ctx": CONTEXT_TOKENS,
                "num_predict": MAX_ANSWER_TOKENS,
            },
        }
        try:
            response = requests.post(self.api_generate, json=payload, timeout=TIMEOUT)
            if response.status_code != 200:
                print(f"Ollama: status {response.status_code}")
                raise TransientError("L'extraction de la recette a échoué.")
            return response.json().get("response", "")
        except requests.RequestException as e:
            print(f"Ollama: {e}")
            raise TransientError("Le modèle d'extraction ne répond pas.")

    def extract_recipe(
        self, transcription: str, description: str, model: str, page: str = ""
    ) -> Recipe:
        prompt = PROMPT
        if page:
            prompt += PAGE + page[:MAX_TRANSCRIPTION] + "\n"
        if description:
            prompt += DESCRIPTION + description[:MAX_DESCRIPTION] + "\n"
        if transcription:
            prompt += TRANSCRIPTION + transcription[:MAX_TRANSCRIPTION] + "\n"

        answer = self._generate(prompt, model, Recipe.model_json_schema())
        try:
            recipe = Recipe.model_validate_json(answer)
        except ValidationError as e:
            print(f"Réponse du LLM refusée: {e}")
            if page:
                raise RecipeError("Aucune recette trouvée sur cette page.")
            raise RecipeError("Aucune recette exploitable dans cette vidéo.")
        return ground(recipe, f"{description}\n{transcription}\n{page}")
