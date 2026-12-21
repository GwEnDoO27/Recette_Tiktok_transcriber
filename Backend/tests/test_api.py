import pytest
from fastapi.testclient import TestClient
from internals.jobs.store import JobStore
from internals.core.recipe import Ingredient, Recipe
from main import create_app

KEY = {"X-API-Key": "secret"}
LINK = "https://vm.tiktok.com/ABC/"


@pytest.fixture
def store(tmp_path):
    return JobStore(str(tmp_path / "t.db"))


@pytest.fixture
def api(store, monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    with TestClient(create_app(store, start_worker=False)) as client:
        yield client


def finish(store, link="a"):
    job = store.submit(link, link)
    store.claim_next()
    return store.complete(job.id, '{"title": "Tarte"}', "Tarte", "Tarte", "# note")


@pytest.mark.parametrize("value", [None, "", "  "])
def test_refuses_to_start_without_key(store, monkeypatch, value):
    monkeypatch.delenv("API_KEY", raising=False)
    if value is not None:
        monkeypatch.setenv("API_KEY", value)
    with pytest.raises(RuntimeError, match="API_KEY"):
        create_app(store, start_worker=False)


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "faux"}, {"X-API-Key": "clé".encode("latin-1")}])
def test_key_required_everywhere(api, headers):
    assert api.post("/api/recipes", json={"link": LINK}, headers=headers).status_code == 401
    assert api.post("/api/sptotxt", json={"link": LINK}, headers=headers).status_code == 401
    assert api.get("/api/inbox", headers=headers).status_code == 401
    assert api.post("/api/inbox/x/ack", headers=headers).status_code == 401
    assert api.get("/api/status/x", headers=headers).status_code == 401


def test_public_surface(api):
    assert api.get("/api/health").status_code == 200
    for path in ("/docs", "/openapi.json", "/api/web/stats"):
        assert api.get(path, headers=KEY).status_code == 404


def test_submit(api, store):
    r = api.post("/api/recipes", json={"link": f"Regarde {LINK}"}, headers=KEY)
    assert r.status_code == 202
    assert r.json()["status"] == "queued"
    assert store.get(r.json()["id"]).link == LINK


def test_submit_without_link(api):
    r = api.post("/api/recipes", json={"link": "bonjour"}, headers=KEY)
    assert (r.status_code, r.json()["detail"]) == (422, "Aucun lien trouvé.")


def test_inbox_and_ack(api, store):
    ok = finish(store)
    bad = store.submit(LINK, LINK)
    store.claim_next()
    store.fail(bad.id, "Vidéo privée.")
    items = api.get("/api/inbox", headers=KEY).json()["items"]
    assert items[0] == {
        "id": ok.id, "kind": "recipe", "title": "Tarte", "filename": "Tarte.md",
        "markdown": "# note", "message": None,
    }
    assert (items[1]["kind"], items[1]["title"]) == ("error", "Recette non récupérée")
    assert "Vidéo privée." in items[1]["message"] and LINK in items[1]["message"]

    for _ in range(2):
        assert api.post(f"/api/inbox/{ok.id}/ack", headers=KEY).status_code == 204
    assert api.post("/api/inbox/inconnu/ack", headers=KEY).status_code == 404
    assert [i["id"] for i in api.get("/api/inbox", headers=KEY).json()["items"]] == [bad.id]


def status(api, id):
    return api.get(f"/api/status/{id}", headers=KEY).json()


def test_old_shortcut_routes(api, store):
    r = api.post("/api/sptotxt", json={"link": LINK}, headers=KEY).json()
    assert r["status"] == "pending"
    id = r["job_id"]
    assert status(api, id)["status"] == "pending"
    store.claim_next()
    assert status(api, id)["status"] == "processing"
    recipe = Recipe(
        title="Tarte",
        category="Dessert",
        cook_time="30 min",
        ingredients=[Ingredient(name="pomme", quantity="2"), Ingredient(name="sucre", quantity=None)],
        steps=["Cuire"],
    )
    store.complete(id, recipe.model_dump_json(), "Tarte", "Tarte", "---\nobsidian")
    result = status(api, id)
    assert result["status"] == "completed"
    # Format d'avant, fait pour Apple Notes : pas de Markdown Obsidian.
    text = result["result"]["formatted_text"]
    assert text.startswith("📝 Tarte\n") and "---" not in text and "[ ]" not in text
    assert "  • 2 pomme\n  • sucre (quantité non précisée)\n" in text
    assert "🔥 Cuisson: 30 min" in text and "  1. Cuire" in text and text.endswith(f"🔗 Lien: {LINK}")
    assert result["result"]["recipe"]["ingredients"] == ["2 pomme", "sucre (quantité non précisée)"]
    store.ack(id)
    assert status(api, id)["status"] == "completed"
    assert api.get("/api/status/inconnu", headers=KEY).status_code == 404


def test_old_status_of_failure_stays_failed_after_ack(api, store):
    job = store.submit("a", "a")
    store.claim_next()
    store.fail(job.id, "x")
    store.ack(job.id)
    assert status(api, job.id) == {"status": "failed", "error": "x"}


def test_startup_recovers_interrupted_jobs(store, monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    job = store.submit("a", "a")
    store.claim_next()
    with TestClient(create_app(store, start_worker=False)):
        assert store.get(job.id).status == "queued"


def test_two_shares_of_one_video_give_the_same_recipe(api, monkeypatch):
    from internals.core import links

    target = {
        "https://vm.tiktok.com/AAA/": "https://www.tiktok.com/@c/video/9",
        "https://vm.tiktok.com/BBB/": "https://www.tiktok.com/@c/video/9",
    }
    monkeypatch.setattr(links, "final_url", lambda url, timeout: target[url])
    a = api.post("/api/sptotxt", json={"link": "https://vm.tiktok.com/AAA/"}, headers=KEY).json()
    b = api.post("/api/sptotxt", json={"link": "https://vm.tiktok.com/BBB/"}, headers=KEY).json()
    assert a["job_id"] == b["job_id"]
