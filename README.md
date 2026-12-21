# Recipe Transcriber - TikTok, Instagram & Web

Partage une vidéo de cuisine (TikTok, Instagram) ou une page de recette depuis ton iPhone, et retrouve la recette écrite dans Obsidian. Tout tourne chez toi : transcription par Whisper, mise en forme par un LLM local (Ollama).

## Fonctionnement

```
iPhone : raccourci « Envoyer recette »
   │  POST /api/recipes          (réponse immédiate)
   ▼
Backend ── file d'attente SQLite ── un job à la fois
   │   ├─ vidéo : yt-dlp ─► Whisper (GPU) ─► Ollama
   │   └─ site  : recipe-scrapers
   ▼
Boîte de réception
   ▲  GET /api/inbox, puis acquittement
   │
iPhone : automatisation « À l'ouverture d'Obsidian » ─► coffre iCloud
```

| Service  | Techno                     | Port         | Rôle                                   |
|----------|----------------------------|--------------|----------------------------------------|
| Backend  | FastAPI (Python 3.12)      | 60801 local  | API, file d'attente, téléchargement    |
| Whisper  | Whisper turbo + CUDA 11.8  | 9000 local   | Transcription audio (GPU)              |
| Ollama   | gemma3 (configurable)      | 11434 (hôte) | Extraction structurée de la recette    |
| Frontend | Next.js                    | 60802        | Maquette, non démarrée par défaut      |

- Une recette acceptée survit aux redémarrages et reste disponible jusqu'à son acquittement.
- Un lien déjà traité est renvoyé sans nouveau traitement. Un échec renvoyé est retenté.
- La description de la vidéo est utilisée en plus de l'audio, ou seule si la vidéo est muette.
- Les durées et portions dont les chiffres n'apparaissent pas dans la vidéo sont retirées. Les quantités, elles, dépendent du LLM : à relire avant de cuisiner.

## Prérequis

- **Docker** & **Docker Compose**
- **GPU NVIDIA** avec [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)
- **Ollama** installé et lancé sur la machine hôte

```bash
# Vérifier que Ollama tourne
curl http://localhost:11434/api/tags

# Télécharger le modèle utilisé
ollama pull gemma3:latest
```

## Installation & Lancement

### 1. Cloner le projet

```bash
git clone <url-du-repo>
cd Recette_Tiktok_transcriber
```

### 2. Configurer l'environnement

Créer le fichier `Backend/.env` :

```env
API_KEY=une-longue-cle-aleatoire
OLLAMA_MODEL_PRIMARY="gemma3:latest"
```

Générer une clé : `openssl rand -hex 32`. Sans `API_KEY`, le backend refuse de démarrer.

### 3. Lancer avec Docker Compose

```bash
docker compose up -d --build
```

À la première vidéo, Whisper télécharge son modèle (~1,6 Go pour `turbo`, le modèle par défaut) dans `/mnt/nvme/recettes/whisper-cache` : elle prend donc plus de temps. Pour un autre modèle : `WHISPER_MODEL=medium docker compose up -d`.

Après une mise à jour de TikTok ou d'Instagram, si les téléchargements échouent, mettre yt-dlp à jour :

```bash
docker compose build --no-cache backend && docker compose up -d backend
```

### Réseau

Backend et Whisper utilisent le réseau de l'hôte et n'écoutent que sur `127.0.0.1`, comme Ollama. Rien n'est donc joignable de l'extérieur sans un reverse proxy HTTPS (nginx, par exemple) qui transmet vers `http://localhost:60801`.

## Configurer l'iPhone

Remplacer `https://ADRESSE` par l'adresse HTTPS du backend (port 60801), et `CLE` par la valeur de `API_KEY`. Les noms des actions peuvent varier selon la version d'iOS.

### 0. Vérifier l'accès au coffre

1. Créer un dossier `Recettes` dans le coffre Obsidian.
2. Nouveau raccourci : **Texte** (`# Test`) → **Définir le nom** (`Test.md`) → **Enregistrer le fichier**, « Demander où enregistrer » désactivé, dossier `Recettes` du coffre, remplacement désactivé.
3. Le lancer : la note doit apparaître dans Obsidian.
4. Ajouter au début **Obtenir le fichier du dossier** (dossier `Recettes`, chemin `Test.md`, « Erreur si introuvable » désactivé) et **Afficher le résultat**. Relancer : le fichier doit être trouvé.

Si le dossier du coffre n'est pas sélectionnable, voir « Solution de repli » ci-dessous.

### 1. Raccourci « Envoyer recette »

1. Dans les détails du raccourci, activer **Afficher dans la feuille de partage**, pour les URL et le texte.
2. **Obtenir le contenu de l'URL** : `https://ADRESSE/api/recipes`
   - Méthode `POST`, en-tête `X-API-Key` = `CLE`
   - Corps JSON : `link` (texte) = Entrée de raccourci
3. **Obtenir la valeur du dictionnaire** : clé `status`.
4. **Si** cette valeur existe : **Afficher la notification** « Recette envoyée ». **Sinon** : « Envoi refusé ».

### 2. Raccourci « Recevoir recettes »

1. **Obtenir le contenu de l'URL** : `https://ADRESSE/api/inbox`, méthode `GET`, en-tête `X-API-Key` = `CLE`.
2. **Obtenir la valeur du dictionnaire** : clé `items`.
3. **Répéter avec chaque élément** :
   1. Lire la valeur `kind` de l'élément.
   2. **Si** `kind` est `recipe` :
      - lire `markdown` et le placer dans une action **Texte** ;
      - **Définir le nom** avec la valeur `filename` ;
      - **Obtenir le fichier du dossier** : dossier `Recettes`, chemin = valeur `filename`, « Erreur si introuvable » désactivé ;
      - **Si** le résultat **n'a aucune valeur** : **Enregistrer le fichier** dans le dossier `Recettes`, sans demander ;
      - **Sinon** : **Afficher la notification** « Déjà dans le coffre » avec la valeur `title`.
   3. **Sinon** : **Afficher la notification** avec la valeur `message`.
   4. Lire `id`, puis **Obtenir le contenu de l'URL** : `https://ADRESSE/api/inbox/ID/ack`, méthode `POST`, même en-tête.

L'acquittement vient en dernier : si le raccourci est coupé, la recette sera proposée de nouveau. La vérification du fichier évite alors d'écraser tes modifications, ou de bloquer la file sur une erreur.

### 3. Automatisation

Dans Raccourcis → **Automatisation** → **App** → Obsidian → **Est ouverte** → **Exécuter immédiatement**, lancer « Recevoir recettes ».

### Solution de repli

Si **Enregistrer le fichier** ne peut pas viser le coffre, le remplacer par **Ouvrir l'URL** :

```
obsidian://new?vault=COFFRE&file=Recettes/NOM&content=CONTENU
```

`NOM` (`filename` sans `.md`) et `CONTENU` (`markdown`) doivent passer par l'action **Encoder l'URL**.

### Ancien raccourci

Il continue de fonctionner avec `/api/sptotxt` et `/api/status/{job_id}`, à condition d'ajouter l'en-tête `X-API-Key` à ses deux requêtes.

## API

Toutes les routes exigent l'en-tête `X-API-Key`, sauf `/api/health`.

| Méthode | Route                    | Description                                  |
|---------|--------------------------|----------------------------------------------|
| `POST`  | `/api/recipes`           | Envoyer un lien (`{"link": "..."}`)          |
| `GET`   | `/api/inbox`             | Recettes prêtes et échecs non acquittés      |
| `POST`  | `/api/inbox/{id}/ack`    | Acquitter un élément                         |
| `GET`   | `/api/health`            | État du service                              |
| `POST`  | `/api/sptotxt`           | Ancien raccourci : envoyer un lien           |
| `GET`   | `/api/status/{job_id}`   | Ancien raccourci : suivre un job             |

## Tests

```bash
cd Backend && pip install -r requirements-dev.txt && python -m pytest
cd ../Whisper && python -m pytest tests   # mêmes dépendances, plus python-multipart
```

## Structure du projet

```
.
├── Backend/
│   ├── main.py                  # create_app()
│   ├── routers/                 # API : envoi, boîte de réception, clé
│   ├── internals/
│   │   ├── jobs/                # File SQLite et traitement
│   │   ├── pipeline.py          # D'un lien à une recette
│   │   ├── core/                # Liens, téléchargement, transcription, LLM
│   │   └── Utils/obsidian.py    # Mise en forme de la note
│   └── tests/
├── Whisper/                     # Service de transcription (GPU)
└── compose.yml
```

## Configuration GPU

Ce projet est configuré pour une **NVIDIA GeForce GTX 1060** (Pascal, sm_61) :
- Image Docker : `nvidia/cuda:11.8.0-runtime-ubuntu22.04`
- PyTorch : index `cu118` (les builds CUDA 12.x ne supportent pas sm_61)
- Le service Whisper gère le chargement/déchargement du modèle pour optimiser l'utilisation VRAM

Pour une GPU plus récente (Ampere, Ada Lovelace...), vous pouvez utiliser une image CUDA 12.x et l'index PyTorch correspondant.
