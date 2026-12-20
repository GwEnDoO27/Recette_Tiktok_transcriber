# Envoyer et oublier : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Partager une vidéo depuis l'iPhone sans attendre, et retrouver la recette dans Obsidian.

**Architecture:** L'API enregistre chaque lien dans SQLite et répond aussitôt. Un unique thread traite la file. L'iPhone relève une boîte de réception, enregistre les fichiers, puis acquitte chacun.

**Tech Stack:** Python 3.12, FastAPI, sqlite3 (bibliothèque standard), pydantic, yt-dlp, ffmpeg, Ollama, Whisper, pytest.

**Spec:** `docs/superpowers/specs/2026-12-20-envoyer-et-oublier-design.md`

## Global Constraints

- Toutes les routes sauf `GET /api/health` exigent `X-API-Key` ; sans `API_KEY`, le serveur refuse de démarrer.
- Un seul job traité à la fois ; 2 tentatives au maximum.
- Ni Redis, ni Celery. Aucun fichier du frontend supprimé ou modifié.
- GTX 1060 : garder l'image CUDA 11.8 et l'index PyTorch `cu118`.
- Messages destinés à l'utilisateur en français.
- Tests sans réseau ni GPU, lancés depuis `Backend/` avec `python -m pytest`, dans un venv hors du dépôt.

## Review Focus

1. Le texte partagé contient du texte autour du lien → le lien seul est utilisé (tâche 2).
2. Un échec acquitté puis renvoyé → retraité, pas remis vide dans la boîte (tâche 1).
3. Titre avec `/`, `:`, guillemets ou emoji → nom de fichier et propriétés valides (tâche 4).
4. Ollama ou Whisper momentanément arrêté → nouvelle tentative, puis erreur claire (tâche 6).
5. Deux recettes différentes de même titre → deux noms de fichier distincts (tâche 1).

## Fichiers

| Fichier (sous `Backend/` sauf mention) | Rôle |
|---|---|
| `internals/jobs/store.py` | Jobs SQLite et transitions d'état |
| `internals/jobs/worker.py` | Thread unique de traitement |
| `internals/core/links.py` | Extraction, type et clé d'un lien |
| `internals/core/Downloading/safe_http.py` | HTTP limité aux adresses publiques |
| `internals/core/Downloading/video.py` | Vidéo et métadonnées ; remplace `Tiktok.py`, `Insta.py`, `downloader.py` |
| `internals/core/recipe.py` | Modèle `Recipe` et erreurs |
| `internals/Utils/obsidian.py` | Rendu Markdown et nom de fichier |
| `internals/pipeline.py` | Lien → `Recipe` ; remplace `Utils/extract.py` |
| `routers/auth.py`, `routers/inbox.py`, `routers/recipes.py` | Clé API, boîte de réception, envoi et routes de transition |

---

### Task 1: Base saine et stockage des jobs

**Files:**
- Create: `internals/jobs/__init__.py`, `internals/jobs/store.py`, `tests/test_store.py`, `requirements-dev.txt` (pytest, httpx, pyyaml), `.dockerignore` (`.env`, `__pycache__`, `tests`, `*_videos`)
- Modify: `.gitignore` racine (dernière ligne → `__pycache__/`) ; Delete: `.Dockerignore`, `.pyc` suivis par git

**Interfaces:**
- Produces: `Job` (dataclass : `id, link, key, status, step, attempts, title, filename, markdown, recipe_json, error`)
- Produces: `JobStore(path: str)` avec `submit(link: str, key: str) -> Job`, `get(id: str) -> Job | None`, `claim_next() -> Job | None`, `set_step(id: str, step: str) -> None`, `complete(id: str, recipe_json: str, title: str, stem: str, markdown: str) -> Job`, `fail(id: str, error: str) -> None`, `retry(id: str, error: str) -> None`, `recover() -> None`, `inbox() -> list[Job]`, `ack(id: str) -> bool`

- [ ] **Step 1:** Créer la branche `envoyer-et-oublier`. Commiter seuls, et tels quels, les changements déjà présents dans `Url.py` et `dockerfile.whisper`, puis la spec et le plan. Laisser `frontend/` non suivi.
- [ ] **Step 2: Écrire les tests** (`s` = `JobStore(tmp_path/"t.db")` ; `done(j, stem="Tarte")` = `claim_next` puis `complete`)

```python
def test_same_key_in_progress_returns_same_job(s):
    assert s.submit("l", "k").id == s.submit("l", "k").id

def test_resend_delivered_recipe_is_ready_without_processing(s):
    j = s.submit("l", "k"); done(j); s.ack(j.id)
    assert s.submit("l", "k").status == "ready" and s.claim_next() is None

def test_resend_acked_failure_is_requeued_with_fresh_attempts(s):
    j = s.submit("l", "k"); s.claim_next(); s.fail(j.id, "x"); s.ack(j.id)
    again = s.submit("l", "k")
    assert (again.status, again.attempts, again.error) == ("queued", 0, None)

def test_same_title_gets_distinct_filenames(s):
    a, b = s.submit("a", "a"), s.submit("b", "b")
    assert [done(a).filename, done(b).filename] == ["Tarte.md", "Tarte (2).md"]

def test_recover_requeues_once_then_fails(s):
    j = s.submit("l", "k"); s.claim_next(); s.recover()
    assert s.get(j.id).status == "queued"
    s.claim_next(); s.recover()
    assert s.get(j.id).status == "failed"

def test_inbox_oldest_first_until_acked(s):
    a, b = s.submit("a", "a"), s.submit("b", "b"); done(a); s.claim_next(); s.fail(b.id, "x")
    assert [i.id for i in s.inbox()] == [a.id, b.id]
    assert s.ack(a.id) and s.ack(a.id) and not s.ack("inconnu")
    assert [i.id for i in s.inbox()] == [b.id]
```
- [ ] **Step 3:** `python -m pytest tests/test_store.py` → échec, module absent.
- [ ] **Step 4:** Implémenter `JobStore`. Une connexion par opération, mode WAL, `key` unique. `claim_next` incrémente `attempts` dans une transaction `BEGIN IMMEDIATE`. `retry` remet en file si `attempts < 2`, sinon appelle `fail`. `ack` ne change que `ready` et `failed`, et renvoie `True` pour tout job existant.
- [ ] **Step 5:** Relancer → PASS. Commit `feat: add persistent job store`.

### Task 2: Liens

**Files:** Create: `internals/core/links.py`, `tests/test_links.py`

**Interfaces:**
- Produces: `Link(url: str, kind: Literal["tiktok","instagram","web"], key: str)` ; `parse_link(text: str) -> Link`, lève `ValueError("Aucun lien trouvé.")`

- [ ] **Step 1: Écrire les tests**

```python
@pytest.mark.parametrize("text,kind,key", [
  ("Regarde ! https://vm.tiktok.com/ABC/ trop bon", "tiktok", "https://vm.tiktok.com/ABC"),
  ("https://m.tiktok.com/v/1.html?x=1", "tiktok", "https://m.tiktok.com/v/1.html"),
  ("https://www.instagram.com/reel/ABC/?igsh=x", "instagram", "https://www.instagram.com/reel/ABC"),
  ("https://www.instagram.com/share/reel/ABC", "instagram", "https://www.instagram.com/share/reel/ABC"),
  ("https://www.instagram.com/chef/reel/ABC/", "instagram", "https://www.instagram.com/chef/reel/ABC"),
  ("https://site.fr/r?id=3", "web", "https://site.fr/r?id=3"),
  ("https://tiktok.com.pirate.fr/x", "web", "https://tiktok.com.pirate.fr/x"),
])
def test_parse(text, kind, key):
    l = parse_link(text); assert (l.kind, l.key) == (kind, key)

@pytest.mark.parametrize("text", ["", "bonjour", "file:///etc/passwd"])
def test_no_link(text):
    with pytest.raises(ValueError): parse_link(text)
```
- [ ] **Step 2:** Lancer → échec. **Step 3:** Implémenter en comparant le nom d'hôte via `urlsplit`, jamais par préfixe de texte. **Step 4:** Relancer → PASS. **Step 5:** Commit `feat: parse shared links`.

### Task 3: Récupération des contenus

**Files:**
- Create: `internals/core/recipe.py`, `internals/core/Downloading/safe_http.py`, `internals/core/Downloading/video.py`, `tests/test_safe_http.py`, `tests/test_video.py`, `tests/test_website.py`
- Modify: `internals/core/Downloading/Url.py`, `internals/core/Convertion/speak_to_text.py`, `whisper_client.py`, `requirements.txt` (retirer `moviepy`)

**Interfaces:**
- Consumes: `Link`
- Produces (`recipe.py`): `Ingredient(name: str, quantity: str | None)` ; `Recipe(title: str, category, servings, prep_time, cook_time, difficulty: str | None = None, ingredients: list[Ingredient], steps: list[str], tips: list[str] = [])`, titre, ingrédients et étapes non vides ; `RecipeError(Exception)` définitive ; `TransientError(Exception)` à réessayer
- Produces: `fetch_public(url: str) -> tuple[str, str]` (URL finale, HTML)
- Produces: `Video(path: str, description: str)` ; `fetch_video(link: Link, workdir: str) -> Video`
- Produces: `speak_to_text(path: str, workdir: str) -> str`, `""` si aucune piste audio
- Produces: `RecipbyWebsite.extract_from_website(url: str) -> Recipe`

Convention : `quantity=None` signifie non précisée ; `quantity=""` signifie déjà incluse dans `name` (cas des sites).

- [ ] **Step 1: Écrire les tests** (DNS, HTTP, yt-dlp et ffmpeg simulés)
  - `test_rejects_private` : `127.0.0.1`, `10.0.0.1`, `169.254.1.1`, `[::1]`, et un nom résolu vers `192.168.1.2` → `RecipeError`
  - `test_rejects_redirect_to_private` : 302 public vers `http://127.0.0.1` → `RecipeError`
  - `test_too_large` : plus de 5 Mo → `RecipeError`
  - `test_instagram_has_description` : `info={"description": "200 g de farine"}` → `Video.description` identique, un seul appel `extract_info(download=True)`
  - `test_share_link_is_resolved` : `/share/reel/ABC` redirigé vers `/reel/XYZ/` → yt-dlp reçoit ce second lien
  - `test_download_error` : `DownloadError` → `RecipeError` dont le message contient « Vidéo inaccessible »
  - `test_no_audio_returns_empty` : ffprobe sans piste audio → `""`, Whisper non appelé
  - `test_whisper_down` : connexion refusée → `TransientError`
  - `test_website_steps_not_numbered` : `<ol class="steps"><li>Couper</li><li>Cuire</li></ol>` avec une liste d'ingrédients → `steps == ["Couper", "Cuire"]`
  - `test_page_without_recipe` → `RecipeError("Aucune recette trouvée sur cette page.")`
- [ ] **Step 2:** Lancer → échecs.
- [ ] **Step 3:** Implémenter `fetch_public` : http(s), toutes les IP résolues avec `ipaddress.is_global`, redirections suivies à la main (5 au plus) et revérifiées, délai 20 s.
- [ ] **Step 4:** Implémenter `fetch_video` : un appel yt-dlp, format `bestaudio/best`, sortie dans `workdir`, chemin réel lu dans `requested_downloads`. Supprimer `Tiktok.py`, `Insta.py`, `downloader.py`.
- [ ] **Step 5:** Adapter `speak_to_text` (ffprobe, puis ffmpeg en WAV mono 16 kHz), le client Whisper (délai 1800 s, le premier lancement télécharge le modèle) et `Url.py` (`fetch_public`, `supported_only=False`, retour `Recipe`).
- [ ] **Step 6:** Relancer → PASS. Commit `fix: make content fetching safe and complete`.

### Task 4: Note Obsidian

**Files:** Create: `internals/Utils/obsidian.py`, `tests/test_obsidian.py`

**Interfaces:**
- Consumes: `Recipe`
- Produces: `file_stem(title: str) -> str` ; `render_note(recipe: Recipe, source: str) -> str`

- [ ] **Step 1: Écrire les tests**

```python
def test_note():
    r = Recipe(title='Pâtes "citron"', category="Plat", servings="2: grandes",
               ingredients=[Ingredient(name="spaghetti", quantity="200 g"),
                            Ingredient(name="parmesan", quantity=None),
                            Ingredient(name="1 citron", quantity="")],
               steps=["Cuire", "Servir"])
    note = render_note(r, "https://x.fr/a")
    props = yaml.safe_load(note.split("---")[1])
    assert props == {"categorie": "Plat", "portions": "2: grandes",
                     "source": "https://x.fr/a", "tags": ["recette"]}
    assert "- [ ] 200 g spaghetti\n- [ ] parmesan (quantité non précisée)\n- [ ] 1 citron\n" in note
    assert "## Étapes\n1. Cuire\n2. Servir\n" in note
    assert "## Astuces" not in note

@pytest.mark.parametrize("title,stem", [
  ("Bœuf / carottes: facile?", "Bœuf carottes facile"), ("..[Tarte]#1", "Tarte1"), ("???", "Recette")])
def test_stem(title, stem): assert file_stem(title) == stem

def test_stem_length(): assert len(file_stem("a" * 300)) == 100
```
- [ ] **Step 2:** Lancer → échec. **Step 3:** Implémenter ; valeurs des propriétés écrites avec `json.dumps(..., ensure_ascii=False)`, noms de propriétés selon la spec. **Step 4:** Relancer → PASS. **Step 5:** Commit `feat: render Obsidian notes`.

### Task 5: Extraction fiable et pipeline

**Files:**
- Create: `internals/pipeline.py`, `tests/test_llm.py`, `tests/test_pipeline.py`
- Modify: `internals/core/llm/whisper_ollama.py` ; Delete: `internals/Utils/extract.py`

**Interfaces:**
- Consumes: tâches 2 et 3
- Produces: `OllamaClient.extract_recipe(transcription: str, description: str, model: str) -> Recipe` ; `process(link: Link, workdir: str, on_step: Callable[[str], None]) -> Recipe`

- [ ] **Step 1: Écrire les tests**
  - `test_payload` : `format == Recipe.model_json_schema()`, `options["num_ctx"] == 8192`
  - `test_invalid_output` : `{"foo": 1}`, `steps` en texte, ingrédients vides → `RecipeError("Aucune recette exploitable dans cette vidéo.")`
  - `test_ollama_down` → `TransientError`
  - `test_silent_video_uses_description` : transcription `""`, description remplie → LLM appelé avec la description
  - `test_nothing_to_read` : les deux vides → `RecipeError("Ni voix ni description dans cette vidéo.")`, LLM non appelé
  - `test_website_skips_llm`
- [ ] **Step 2:** Lancer → échecs.
- [ ] **Step 3:** Implémenter. Garder les règles du prompt actuel, en adaptant son format et son exemple à `Ingredient` ; y ajouter : `quantity` vaut null si elle n'est pas donnée, ne jamais l'inventer.
- [ ] **Step 4:** Relancer → PASS. Commit `feat: validate recipe extraction`.

### Task 6: Worker et API

**Files:**
- Create: `internals/jobs/worker.py`, `routers/auth.py`, `routers/inbox.py`, `tests/test_worker.py`, `tests/test_api.py`
- Modify: `main.py`, `routers/recipes.py`, `routers/health.py`, `internals/Utils/environnement.py`

**Interfaces:**
- Consumes: `JobStore`, `parse_link`, `process`, `render_note`, `file_stem`
- Produces: `Worker(store, process, retry_delay: float = 30)` avec `run_once() -> bool`, `start()`, `stop()` ; `create_app(store: JobStore | None = None, start_worker: bool = True) -> FastAPI`

- [ ] **Step 1: Écrire les tests du worker**
  - succès → `ready`, note et nom de fichier remplis
  - `RecipeError("x")` → `failed`, erreur `x`
  - `TransientError` deux fois → `queued`, puis `failed`
  - exception imprévue → `failed`, « Erreur interne pendant le traitement. », et le job suivant est traité
  - le dossier temporaire n'existe plus après succès comme après échec
- [ ] **Step 2: Écrire les tests de l'API**
  - `create_app()` sans `API_KEY` → `RuntimeError`
  - sans clé ou mauvaise clé → 401 sur `/api/recipes`, `/api/inbox`, `/api/sptotxt`, `/api/status/x` ; `/api/health` → 200 ; `/docs` et `/api/web/stats` → 404
  - `POST /api/recipes` → 202 avec `id` et `status` ; sans lien → 422 « Aucun lien trouvé. »
  - boîte : recette avec `kind="recipe"`, `title`, `filename`, `markdown` ; échec avec `kind="error"`, `title` « Recette non récupérée » et `message` contenant l'erreur et le lien
  - acquittement → 204 deux fois de suite ; identifiant inconnu → 404
  - transition : `/api/sptotxt` renvoie `job_id` et `status="pending"` ; `/api/status/{id}` donne `pending|processing|completed|failed`, avec `result.recipe` et `result.formatted_text` (la note Markdown)
- [ ] **Step 3:** Lancer → échecs.
- [ ] **Step 4:** Implémenter. Clé comparée avec `secrets.compare_digest` ; `recover()` et `start()` dans le lifespan ; chemin `DB_PATH`, par défaut `/data/recettes.db` ; CORS et documentation publique retirés. Garder `web.py` et `formatter.py` sur disque sans les importer ; mettre en tête de `web.py` un commentaire indiquant qu'il dépend de l'ancien pipeline.
- [ ] **Step 5:** `python -m pytest` → tout PASS. Commit `feat: add submit and inbox API`.

### Task 7: Service Whisper

**Files:** Modify: `Whisper/main.py`, `Whisper/dockerfile.whisper` ; Create: `Whisper/tests/test_main.py`

- [ ] **Step 1: Écrire les tests** (faux modules `torch` et `whisper`)
  - `test_health_during_transcription` : `/health` répond en moins de 1 s pendant une transcription de 3 s
  - `test_model_released_before_empty_cache` : la référence faible vers le modèle est morte quand `empty_cache` est appelé, en cas de succès et d'exception
- [ ] **Step 2:** Lancer → les deux échouent.
- [ ] **Step 3:** Rendre `transcribe` synchrone (`def`, lecture via `file.file`) pour que FastAPI l'exécute dans un thread. Supprimer la référence locale au modèle avant `gc.collect()` et `empty_cache()`. Dans le Dockerfile, copier `requirements.txt` après l'installation de PyTorch.
- [ ] **Step 4:** Relancer → PASS. Commit `fix: keep Whisper responsive and free VRAM`.

### Task 8: Déploiement, notice et essai réel

**Files:** Modify: `compose.yml`, `README.md`, `Backend/requirements.txt`

- [ ] **Step 1:** `compose.yml` : volume `recipe-data:/data`, frontend sous `profiles: ["frontend"]`. Figer les versions de `requirements.txt`, sauf yt-dlp qui doit suivre TikTok et Instagram.
- [ ] **Step 2:** Ajouter à `Backend/.env` une `API_KEY` générée par `openssl rand -hex 32`, sans l'afficher. `docker compose config --quiet` → aucune erreur.
- [ ] **Step 3:** README : corriger l'architecture et les routes ; décrire pas à pas les deux raccourcis, dont la vérification « Enregistrer le fichier » et le repli `obsidian://new`.
- [ ] **Step 4:** `docker compose up -d --build` → `backend` et `whisper` en `healthy`.
- [ ] **Step 5:** Avec des liens fournis par l'utilisateur : un TikTok, un Reel, un site, puis trois envois d'affilée. Attendu : tous dans `/api/inbox`, aucun 503. Relever la durée de chaque étape et, avec `ollama ps`, la part de Gemma sur le GPU.
- [ ] **Step 6:** Redémarrer le backend pendant un traitement → le job reprend et aboutit.
- [ ] **Step 7:** Commit `docs: document deployment and iPhone shortcuts`. L'utilisateur teste les raccourcis sur son iPhone.
