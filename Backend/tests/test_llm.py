import json

import pytest
import requests
from internals.core.llm import whisper_ollama
from internals.core.llm.whisper_ollama import OllamaClient
from internals.core.recipe import Recipe, RecipeError, TransientError

GOOD = {
    "title": "Crêpes",
    "ingredients": [{"name": "farine", "quantity": "250 g"}, {"name": "sel", "quantity": None}],
    "steps": ["Mélanger"],
}


@pytest.fixture
def ollama(monkeypatch):
    class Ollama:
        answer, status, sent = json.dumps(GOOD), 200, None

    class Response:
        @property
        def status_code(self):
            return Ollama.status

        def json(self):
            return {"response": Ollama.answer}

    def post(url, json, timeout):
        Ollama.sent = json
        return Response()

    monkeypatch.setattr(whisper_ollama.requests, "post", post)
    return Ollama


def extract(transcription="on mélange", description="250 g de farine"):
    return OllamaClient("http://ollama").extract_recipe(transcription, description, "gemma")


def test_payload(ollama):
    recipe = extract()
    assert recipe.title == "Crêpes" and recipe.ingredients[1].quantity is None
    assert ollama.sent["format"] == Recipe.model_json_schema()
    assert ollama.sent["options"]["num_ctx"] == 8192
    assert "on mélange" in ollama.sent["prompt"] and "250 g de farine" in ollama.sent["prompt"]


def test_schema_does_not_force_invention():
    assert "minItems" not in json.dumps(Recipe.model_json_schema())


def test_long_transcription_keeps_the_instructions_in_context(ollama):
    extract(transcription="mot " * 20000)
    assert len(ollama.sent["prompt"]) < 22000


@pytest.mark.parametrize(
    "answer",
    [
        '{"foo": 1}',
        json.dumps({**GOOD, "steps": "Cuire"}),
        json.dumps({**GOOD, "ingredients": []}),
        json.dumps({**GOOD, "steps": ["  "]}),
        '{"title": "Crê',
    ],
)
def test_invalid_output(ollama, answer):
    ollama.answer = answer
    with pytest.raises(RecipeError, match="Aucune recette exploitable dans cette vidéo."):
        extract()


def test_ollama_down(ollama, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(whisper_ollama.requests, "post", down)
    with pytest.raises(TransientError):
        extract()


def test_ollama_error_status(ollama):
    ollama.status = 500
    with pytest.raises(TransientError):
        extract()


def test_schema_asks_for_every_field():
    # Sinon le modèle omet en silence la catégorie, les temps et les astuces.
    schema = Recipe.model_json_schema()
    assert set(schema["required"]) == set(schema["properties"])


def test_example_has_no_tip_to_copy():
    # Gemma recopiait l'astuce de l'exemple dans de vraies recettes.
    from internals.core.llm.whisper_ollama import PROMPT

    assert '"tips": []' in PROMPT and "moelleux" not in PROMPT


def test_web_page_text(ollama):
    OllamaClient("http://ollama").extract_recipe("", "", "gemma", page="Sablés : 260 g de farine")
    assert "TEXTE DE LA PAGE WEB" in ollama.sent["prompt"] and "260 g de farine" in ollama.sent["prompt"]


def test_web_page_without_recipe(ollama):
    ollama.answer = json.dumps({**GOOD, "ingredients": []})
    with pytest.raises(RecipeError, match="Aucune recette trouvée sur cette page."):
        OllamaClient("http://ollama").extract_recipe("", "", "gemma", page="Accueil")
