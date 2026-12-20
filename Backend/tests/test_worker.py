import os

import pytest
from internals.core.recipe import Ingredient, Recipe, RecipeError, TransientError
from internals.jobs.store import JobStore
from internals.jobs.worker import Worker

RECIPE = Recipe(title="Tarte / pomme", ingredients=[Ingredient(name="pomme", quantity="1")], steps=["Cuire"])
LINK = "https://site.fr/tarte"


@pytest.fixture
def s(tmp_path):
    return JobStore(str(tmp_path / "t.db"))


def worker(store, outcome, seen=None):
    def process(link, workdir, on_step):
        assert os.path.isdir(workdir)
        if seen is not None:
            seen.append(workdir)
        on_step("Étape")
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return Worker(store, process, retry_delay=0)


def test_success(s):
    j = s.submit(LINK, LINK)
    seen = []
    assert worker(s, RECIPE, seen).run_once() is True
    job = s.get(j.id)
    assert (job.status, job.title, job.filename) == ("ready", "Tarte / pomme", "Tarte pomme.md")
    assert LINK in job.markdown and "- [ ] 1 pomme" in job.markdown
    assert Recipe.model_validate_json(job.recipe_json) == RECIPE
    assert not os.path.exists(seen[0])


def test_idle(s):
    assert worker(s, RECIPE).run_once() is False


def test_recipe_error(s):
    j = s.submit(LINK, LINK)
    seen = []
    worker(s, RecipeError("x"), seen).run_once()
    assert (s.get(j.id).status, s.get(j.id).error) == ("failed", "x")
    assert not os.path.exists(seen[0])


def test_transient_error_is_retried_once(s):
    j = s.submit(LINK, LINK)
    w = worker(s, TransientError("Ollama arrêté"))
    w.run_once()
    assert s.get(j.id).status == "queued"
    w.run_once()
    assert (s.get(j.id).status, s.get(j.id).error) == ("failed", "Ollama arrêté")


def test_unexpected_error_does_not_stop_the_queue(s):
    a, b = s.submit(LINK, "a"), s.submit(LINK, "b")
    worker(s, KeyError("boum")).run_once()
    assert (s.get(a.id).status, s.get(a.id).error) == (
        "failed",
        "Erreur interne pendant le traitement.",
    )
    worker(s, RECIPE).run_once()
    assert s.get(b.id).status == "ready"


def test_thread_processes_jobs_and_stops(s):
    import time

    w = worker(s, RECIPE)
    w.start()
    j = s.submit(LINK, LINK)
    deadline = time.time() + 5
    while s.get(j.id).status != "ready" and time.time() < deadline:
        time.sleep(0.05)
    w.stop()
    assert s.get(j.id).status == "ready"
    assert not w.is_alive()
