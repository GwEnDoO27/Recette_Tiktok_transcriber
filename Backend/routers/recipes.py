"""Envoi d'un lien, et anciennes routes du premier raccourci iPhone."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from internals.core.links import parse_link, resolve_share
from internals.core.recipe import Recipe
from internals.jobs.store import Job
from internals.Utils.formatter import format_recipe_for_display
from internals.Utils.obsidian import ingredient_text
from routers.auth import require_api_key

recipes = APIRouter(dependencies=[Depends(require_api_key)])


class VideoRequest(BaseModel):
    link: str


def _submit(request: Request, text: str) -> Job:
    try:
        link = resolve_share(parse_link(text))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return request.app.state.store.submit(link.url, link.key)


@recipes.post("/recipes", status_code=202)
def submit_recipe(body: VideoRequest, request: Request):
    job = _submit(request, body.link)
    return {"id": job.id, "status": job.status}


# Routes de transition, à retirer quand l'ancien raccourci ne servira plus.


@recipes.post("/sptotxt")
def submit_video(body: VideoRequest, request: Request):
    job = _submit(request, body.link)
    return {
        "job_id": job.id,
        "status": "pending",
        "message": "Traitement lancé. Utilisez GET /status/{job_id} pour vérifier l'avancement.",
    }


@recipes.get("/status/{job_id}")
def get_job_status(job_id: str, request: Request):
    job = request.app.state.store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job introuvable")
    if job.status in ("queued", "processing"):
        status = "pending" if job.status == "queued" else "processing"
        return {"status": status, "current_step": job.step}
    if job.recipe_json is None:
        return {"status": "failed", "error": job.error}
    # Mêmes réponses qu'avant : le raccourci met formatted_text dans Apple Notes.
    parsed = Recipe.model_validate_json(job.recipe_json)
    recipe = parsed.model_dump()
    recipe["ingredients"] = [ingredient_text(i) for i in parsed.ingredients]
    return {
        "status": "completed",
        "result": {"recipe": recipe, "formatted_text": format_recipe_for_display(recipe, job.link)},
    }
