"""D'un lien à une recette."""

from typing import Callable

from internals.core.Convertion.speak_to_text import speak_to_text
from internals.core.Downloading.safe_http import fetch_public
from internals.core.Downloading.Url import RecipbyWebsite, page_text
from internals.core.Downloading.video import fetch_video
from internals.core.links import Link
from internals.core.llm.whisper_ollama import OllamaClient
from internals.core.recipe import Recipe, RecipeError
from internals.Utils.environnement import get_environment


# En dessous, la page ne contient pas de quoi écrire une recette.
MIN_PAGE_TEXT = 200


def _from_website(link: Link, on_step: Callable[[str], None]) -> Recipe:
    url, html = fetch_public(link.url)
    try:
        return RecipbyWebsite.parse_recipe(html, url)
    except RecipeError:
        text = page_text(html)
        if len(text) < MIN_PAGE_TEXT:
            raise
    # Recette écrite en texte libre, comme sur beaucoup de blogs.
    on_step("Extraction de la recette...")
    _, model, ollama_url = get_environment()
    return OllamaClient(ollama_url).extract_recipe("", "", model, page=text)


def process(link: Link, workdir: str, on_step: Callable[[str], None]) -> Recipe:
    on_step("Récupération du contenu...")
    if link.kind == "web":
        return _from_website(link, on_step)

    video = fetch_video(link, workdir)
    on_step("Transcription de l'audio...")
    transcription = speak_to_text(video.path, workdir)
    description = video.description.strip()
    if not transcription and not description:
        raise RecipeError("Ni voix ni description dans cette vidéo.")

    on_step("Extraction de la recette...")
    _, model, ollama_url = get_environment()
    return OllamaClient(ollama_url).extract_recipe(transcription, description, model)
