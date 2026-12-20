"""Traite la file, un job à la fois : il n'y a qu'un seul GPU."""

import tempfile
import threading
import traceback
from typing import Callable, Optional

from internals.core.links import Link, parse_link
from internals.core.recipe import Recipe, RecipeError, TransientError
from internals.jobs.store import JobStore
from internals.Utils.obsidian import file_stem, render_note

Process = Callable[[Link, str, Callable[[str], None]], Recipe]
POLL_SECONDS = 1


class Worker:
    def __init__(self, store: JobStore, process: Process, retry_delay: float = 60):
        self._store = store
        self._process = process
        self._retry_delay = retry_delay
        self._stopping = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def run_once(self) -> bool:
        """Traite le prochain job ; renvoie False si la file est vide."""
        job = self._store.claim_next()
        if job is None:
            return False
        print(f"Job {job.id}: {job.link}")
        try:
            with tempfile.TemporaryDirectory(prefix="recette-") as workdir:
                recipe = self._process(
                    parse_link(job.link),
                    workdir,
                    lambda step: self._store.set_step(job.id, step),
                )
            self._store.complete(
                job.id,
                recipe.model_dump_json(),
                recipe.title,
                file_stem(recipe.title),
                render_note(recipe, job.link),
            )
            print(f"Job {job.id}: terminé")
        except TransientError as e:
            print(f"Job {job.id}: échec passager: {e}")
            self._store.retry(job.id, str(e))
            self._stopping.wait(self._retry_delay)
        except RecipeError as e:
            print(f"Job {job.id}: échec: {e}")
            self._store.fail(job.id, str(e))
        except Exception:
            traceback.print_exc()
            self._store.fail(job.id, "Erreur interne pendant le traitement.")
        return True

    def _loop(self) -> None:
        while not self._stopping.is_set():
            try:
                busy = self.run_once()
            except Exception:  # base inaccessible, disque plein...
                traceback.print_exc()
                busy = False
            if not busy:
                self._stopping.wait(POLL_SECONDS)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="recettes", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Un job en cours est abandonné ici et repris au prochain démarrage."""
        self._stopping.set()
        if self._thread:
            self._thread.join(timeout=5)

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
