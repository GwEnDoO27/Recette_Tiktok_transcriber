"""Boîte de réception relevée par l'iPhone."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from internals.jobs.store import Job
from routers.auth import require_api_key

inbox = APIRouter(dependencies=[Depends(require_api_key)])


def _item(job: Job) -> dict:
    if job.status == "failed":
        return {
            "id": job.id,
            "kind": "error",
            "title": "Recette non récupérée",
            "filename": None,
            "markdown": None,
            "message": f"{job.error}\n{job.link}",
        }
    return {
        "id": job.id,
        "kind": "recipe",
        "title": job.title,
        "filename": job.filename,
        "markdown": job.markdown,
        "message": None,
    }


@inbox.get("/inbox")
def read_inbox(request: Request):
    return {"items": [_item(job) for job in request.app.state.store.inbox()]}


@inbox.post("/inbox/{job_id}/ack", status_code=204)
def acknowledge(job_id: str, request: Request):
    if not request.app.state.store.ack(job_id):
        raise HTTPException(status_code=404, detail="Recette introuvable.")
    return Response(status_code=204)
