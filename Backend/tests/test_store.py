import pytest
from internals.jobs.store import JobStore


@pytest.fixture
def s(tmp_path):
    store = JobStore(str(tmp_path / "t.db"))

    def done(job, stem="Tarte"):
        assert store.claim_next().id == job.id
        return store.complete(job.id, "{}", stem, stem, "# note")

    store.done = done
    return store


def test_same_key_in_progress_returns_same_job(s):
    assert s.submit("l", "k").id == s.submit("l", "k").id
    s.claim_next()
    assert s.submit("l", "k").status == "processing"


def test_resend_delivered_recipe_is_ready_without_processing(s):
    j = s.submit("l", "k")
    s.done(j)
    s.ack(j.id)
    assert s.get(j.id).status == "delivered"
    again = s.submit("l", "k")
    assert again.status == "ready" and again.markdown == "# note"
    assert s.claim_next() is None


def test_resend_acked_failure_is_requeued_with_fresh_attempts(s):
    j = s.submit("l", "k")
    s.claim_next()
    s.fail(j.id, "x")
    s.ack(j.id)
    again = s.submit("l", "k")
    assert (again.status, again.attempts, again.error) == ("queued", 0, None)


def test_same_title_gets_distinct_filenames(s):
    a, b = s.submit("a", "a"), s.submit("b", "b")
    assert [s.done(a).filename, s.done(b).filename] == ["Tarte.md", "Tarte (2).md"]


def test_filenames_differing_only_by_case_are_distinct(s):
    a, b = s.submit("a", "a"), s.submit("b", "b")
    assert [s.done(a, "Crêpes").filename, s.done(b, "crêpes").filename] == [
        "Crêpes.md",
        "crêpes (2).md",
    ]


def test_recover_requeues_once_then_fails(s):
    j = s.submit("l", "k")
    s.claim_next()
    s.recover()
    assert s.get(j.id).status == "queued"
    s.claim_next()
    s.recover()
    assert s.get(j.id).status == "failed"


def test_retry_gives_up_after_second_attempt(s):
    j = s.submit("l", "k")
    s.claim_next()
    s.retry(j.id, "Ollama arrêté")
    assert s.get(j.id).status == "queued"
    s.claim_next()
    s.retry(j.id, "Ollama arrêté")
    assert (s.get(j.id).status, s.get(j.id).error) == ("failed", "Ollama arrêté")


def test_inbox_oldest_first_until_acked(s):
    a, b = s.submit("a", "a"), s.submit("b", "b")
    s.done(a)
    s.claim_next()
    s.fail(b.id, "x")
    assert [i.id for i in s.inbox()] == [a.id, b.id]
    assert s.ack(a.id) and s.ack(a.id) and not s.ack("inconnu")
    assert [i.id for i in s.inbox()] == [b.id]


def test_ack_does_not_touch_running_job(s):
    j = s.submit("l", "k")
    assert s.ack(j.id)
    assert s.get(j.id).status == "queued"


def test_jobs_survive_reopening(s, tmp_path):
    j = s.submit("l", "k")
    assert JobStore(str(tmp_path / "t.db")).claim_next().id == j.id


def test_interruption_does_not_use_up_the_retry(s):
    j = s.submit("l", "k")
    s.claim_next()
    s.recover()
    s.claim_next()
    s.retry(j.id, "Whisper démarre")
    assert s.get(j.id).status == "queued"
    s.claim_next()
    s.retry(j.id, "Whisper démarre")
    assert s.get(j.id).status == "failed"


def test_resend_resets_interruptions(s):
    j = s.submit("l", "k")
    for _ in range(2):
        s.claim_next()
        s.recover()
    s.submit("l", "k")
    s.claim_next()
    s.recover()
    assert s.get(j.id).status == "queued"


def test_opens_database_of_first_version(tmp_path):
    import sqlite3

    from internals.jobs import store as module

    path = str(tmp_path / "old.db")
    db = sqlite3.connect(path)
    db.execute("\n".join(l for l in module._SCHEMA.splitlines() if "interruptions" not in l))
    db.execute("INSERT INTO jobs (id, link, key) VALUES ('1', 'l', 'k')")
    db.commit()
    db.close()
    store = JobStore(path)
    store.claim_next()
    store.recover()
    assert store.get("1").status == "queued"


def test_database_syncs_less_often(s):
    import sqlite3

    with s._transaction() as db:
        assert db.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
