"""D'un lien à une recette."""

from typing import Callable

from internals.core.Convertion.speak_to_text import speak_to_text
from internals.core.Downloading.Url import RecipbyWebsite
from internals.core.Downloading.video import fetch_video
from internals.core.links import Link
from internals.core.llm.whisper_ollama import OllamaClient
from internals.core.recipe import Recipe, RecipeError
from internals.Utils.environnement import get_environment


def process(link: Link, workdir: str, on_step: Callable[[str], None]) -> Recipe:
    on_step("Récupération du contenu...")
    if link.kind == "web":
        return RecipbyWebsite.extract_from_website(link.url)

    video = fetch_video(link, workdir)
    on_step("Transcription de l'audio...")
    transcription = speak_to_text(video.path, workdir)
    description = video.description.strip()
    if not transcription and not description:
        raise RecipeError("Ni voix ni description dans cette vidéo.")

    on_step("Extraction de la recette...")
    _, model, ollama_url = get_environment()
    return OllamaClient(ollama_url).extract_recipe(transcription, description, model)
