"""File d'attente et boîte de réception persistantes (SQLite)."""

import os
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator, List, Optional

MAX_ATTEMPTS = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    link TEXT NOT NULL,
    key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'queued',
    step TEXT NOT NULL DEFAULT 'En attente...',
    attempts INTEGER NOT NULL DEFAULT 0,
    interruptions INTEGER NOT NULL DEFAULT 0,
    title TEXT,
    filename TEXT,
    filename_key TEXT UNIQUE,
    markdown TEXT,
    recipe_json TEXT,
    error TEXT
)
"""

_COLUMNS = (
    "id, link, key, status, step, attempts, title, filename, markdown, recipe_json, error"
)


@dataclass(frozen=True)
class Job:
    id: str
    link: str
    key: str
    status: str
    step: str
    attempts: int
    title: Optional[str]
    filename: Optional[str]
    markdown: Optional[str]
    recipe_json: Optional[str]
    error: Optional[str]


class JobStore:
    """États : queued -> processing -> ready | failed -> delivered."""

    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with self._transaction() as db:
            db.execute(_SCHEMA)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
            if "interruptions" not in columns:
                db.execute(
                    "ALTER TABLE jobs ADD COLUMN interruptions INTEGER NOT NULL DEFAULT 0"
                )

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA journal_mode=WAL")
            # Sûr en WAL, et beaucoup moins d'écritures forcées sur le disque.
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        finally:
            db.close()

    @staticmethod
    def _find(db: sqlite3.Connection, column: str, value: str) -> Optional[Job]:
        row = db.execute(
            f"SELECT {_COLUMNS} FROM jobs WHERE {column} = ?", (value,)
        ).fetchone()
        return Job(**row) if row else None

    def submit(self, link: str, key: str) -> Job:
        """Ajoute un lien, ou réutilise le job existant pour ce même lien."""
        with self._transaction() as db:
            job = self._find(db, "key", key)
            if job is None:
                db.execute(
                    "INSERT INTO jobs (id, link, key) VALUES (?, ?, ?)",
                    (str(uuid.uuid4()), link, key),
                )
            elif job.status in ("failed", "delivered"):
                if job.recipe_json is not None:
                    db.execute("UPDATE jobs SET status = 'ready' WHERE id = ?", (job.id,))
                else:
                    db.execute(
                        "UPDATE jobs SET status = 'queued', step = 'En attente...',"
                        " attempts = 0, interruptions = 0, error = NULL WHERE id = ?",
                        (job.id,),
                    )
            return self._find(db, "key", key)

    def get(self, id: str) -> Optional[Job]:
        with self._transaction() as db:
            return self._find(db, "id", id)

    def claim_next(self) -> Optional[Job]:
        with self._transaction() as db:
            row = db.execute(
                "SELECT id FROM jobs WHERE status = 'queued' ORDER BY seq LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            db.execute(
                "UPDATE jobs SET status = 'processing', attempts = attempts + 1 WHERE id = ?",
                (row["id"],),
            )
            return self._find(db, "id", row["id"])

    def set_step(self, id: str, step: str) -> None:
        with self._transaction() as db:
            db.execute("UPDATE jobs SET step = ? WHERE id = ?", (step, id))

    def complete(
        self, id: str, recipe_json: str, title: str, stem: str, markdown: str
    ) -> Job:
        with self._transaction() as db:
            filename = self._free_filename(db, stem)
            db.execute(
                "UPDATE jobs SET status = 'ready', step = 'Terminé', error = NULL,"
                " recipe_json = ?, title = ?, filename = ?, filename_key = ?, markdown = ?"
                " WHERE id = ?",
                (recipe_json, title, filename, filename.casefold(), markdown, id),
            )
            return self._find(db, "id", id)

    @staticmethod
    def _free_filename(db: sqlite3.Connection, stem: str) -> str:
        # iCloud ne distingue pas toujours les majuscules : on compare sans la casse.
        number = 1
        while True:
            filename = f"{stem}.md" if number == 1 else f"{stem} ({number}).md"
            if not db.execute(
                "SELECT 1 FROM jobs WHERE filename_key = ?", (filename.casefold(),)
            ).fetchone():
                return filename
            number += 1

    def fail(self, id: str, error: str) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE jobs SET status = 'failed', error = ? WHERE id = ?", (error, id)
            )

    def retry(self, id: str, error: str) -> None:
        """Remet le job en file, ou l'abandonne après la dernière tentative."""
        with self._transaction() as db:
            db.execute(
                "UPDATE jobs SET error = ?,"
                " status = CASE WHEN attempts < ? THEN 'queued' ELSE 'failed' END"
                " WHERE id = ?",
                (error, MAX_ATTEMPTS, id),
            )

    def recover(self) -> None:
        """À appeler au démarrage : reprend les jobs coupés par un arrêt.

        Un arrêt ne compte pas comme une tentative, mais un job qui fait tomber
        le serveur deux fois est abandonné.
        """
        with self._transaction() as db:
            db.execute(
                "UPDATE jobs SET error = 'Traitement interrompu à plusieurs reprises.',"
                " attempts = attempts - 1, interruptions = interruptions + 1,"
                " status = CASE WHEN interruptions + 1 < ? THEN 'queued' ELSE 'failed' END"
                " WHERE status = 'processing'",
                (MAX_ATTEMPTS,),
            )

    def inbox(self) -> List[Job]:
        with self._transaction() as db:
            rows = db.execute(
                f"SELECT {_COLUMNS} FROM jobs WHERE status IN ('ready', 'failed') ORDER BY seq"
            ).fetchall()
            return [Job(**row) for row in rows]

    def ack(self, id: str) -> bool:
        with self._transaction() as db:
            db.execute(
                "UPDATE jobs SET status = 'delivered'"
                " WHERE id = ? AND status IN ('ready', 'failed')",
                (id,),
            )
            return self._find(db, "id", id) is not None
