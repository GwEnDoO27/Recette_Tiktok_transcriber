# Envoyer et oublier : conception

Statut : validé le 2026-12-20

## Intention
Depuis l'iPhone, partager une vidéo de cuisine et retrouver la recette dans Obsidian
(coffre stocké sur iCloud). Obsidian remplace Apple Notes comme destination (validé).
Aujourd'hui le raccourci attend la fin du traitement ; l'attente est longue et le casse parfois.

## Objectifs
- Le raccourci d'envoi se termine dès que le serveur a enregistré le lien.
- Une recette acceptée n'est jamais perdue : raccourci interrompu, redémarrage, plusieurs envois.
- Un échec est visible et explique sa cause.

## Hors périmètre
Frontend, bibliothèque web, lecture du texte à l'écran, traduction, passage à faster-whisper.

## À éviter
- Un raccourci qui attend ou interroge le serveur en boucle.
- Une note vide ou fausse présentée comme une réussite.

## Contrainte
Le coffre est sur iCloud, sans accès fiable depuis un serveur Linux : c'est l'iPhone qui y dépose les fichiers.

## Approches
| Approche | Compromis |
|---|---|
| A. Garder l'attente, fiabiliser le serveur | Peu de changements, mais le raccourci casse toujours. Écartée : l'attente est le problème. |
| B1. Notification ntfy, puis appui pour créer la note | Prévient dès que c'est prêt, mais ajoute un service et un appui par recette. |
| B2. Boîte de réception relevée à l'ouverture d'Obsidian | Ni service ni appui en plus, mais pas d'alerte quand c'est prêt. **Retenue.** |

B (ne plus attendre) découle du besoin exprimé. B2 plutôt que B1 : validé.
B1 peut s'ajouter plus tard sur la même boîte de réception.
Écriture directe par le serveur (Obsidian Headless) : écartée, elle demande Obsidian Sync.

## Parcours
1. **Raccourci « Envoyer recette »** (feuille de partage) : `POST /api/recipes`, affiche « Recette envoyée », fin.
2. **Serveur** : traite les liens un par un.
3. **Automatisation « À l'ouverture d'Obsidian »**, en exécution immédiate : `GET /api/inbox`.
   Pour chaque élément : recette → enregistrer `markdown` sous `filename` dans le dossier `Recettes` du coffre ; échec → afficher une notification. Puis acquitter l'élément.

## API
Toutes les routes sauf `/api/health` exigent l'en-tête `X-API-Key` (`API_KEY` dans `Backend/.env`).
Sans `API_KEY` configurée, le serveur refuse de démarrer.

- `POST /api/recipes` `{"link": "..."}` → 202 `{"id", "status"}`. Le premier lien http(s) du texte reçu est utilisé.
- `GET /api/inbox` → `{"items": [{"id", "kind": "recipe"|"error", "title", "filename", "markdown", "message"}]}`, du plus ancien au plus récent.
- `POST /api/inbox/{id}/ack` → 204, sans effet si déjà acquitté.
- `/api/sptotxt` et `/api/status/{id}` gardent leurs réponses actuelles, sur la nouvelle file, le temps de la transition.
  L'ancien raccourci devra seulement envoyer la clé.

Acquitter après chaque fichier enregistré : une coupure peut créer au pire un doublon, jamais une perte.

## File et stockage
- SQLite sur un volume Docker, un seul processus de traitement (un seul GPU).
- États : `queued` → `processing` → `ready` ou `failed` → `delivered` après acquittement.
- Au démarrage, les jobs `processing` repassent en `queued` ; échec définitif après 2 tentatives.
- Même lien (sans paramètres de suivi pour TikTok/Instagram) : en cours → même job ; déjà réussi → remis
  dans la boîte sans retraitement ; échoué → relancé.

## Corrections incluses
- Dossier temporaire par job, toujours supprimé.
- Description Instagram récupérée ; métadonnées et vidéo en un seul appel yt-dlp.
- Vidéo muette ou transcription vide : on continue avec la description ; échec clair s'il n'y a rien.
- Liens Instagram `/share/...` et `/compte/reel/...`, et `m.tiktok.com`, reconnus.
- Sites : http(s) et adresses publiques uniquement, redirections comprises ; `supported_only=False`.
- Réponse du LLM contrainte par un schéma JSON puis validée ; `num_ctx` explicite.
  Sans ingrédients ou sans étapes : échec, pas de recette vide.
- Whisper : `/health` répond pendant une transcription ; le modèle est réellement libéré de la VRAM.
- Numérotation des étapes sans doublon.

## Format de note
- Fichier `.md` nommé d'après le titre, sans caractères interdits ; suffixe si une autre recette porte déjà ce nom.
- Propriétés : `categorie`, `portions`, `temps_preparation`, `temps_cuisson`, `difficulte`, `source`, `tags: [recette]`.
  Une propriété inconnue est omise.
- Corps : ingrédients en cases à cocher, étapes numérotées, astuces.
  Une quantité absente est indiquée comme non précisée.
- Un fichier existant n'est jamais écrasé, pour préserver les modifications faites dans Obsidian.

## À vérifier en premier sur l'iPhone
L'action « Enregistrer le fichier » de Raccourcis doit pouvoir viser le dossier du coffre sans rien demander,
et son comportement quand le fichier existe déjà doit être connu.
Solution de repli : ouvrir `obsidian://new` avec le nom et le contenu de la note.

## Choix techniques à relire
- `/api/web/*` n'est plus exposé et le frontend sort du démarrage par défaut (profil Compose). Aucun fichier supprimé.
- Pas de Redis ni de Celery : un volume personnel ne le justifie pas.

## Vérification
- Tests automatiques : file, reprise après redémarrage, doublons, clé API, boîte et acquittement,
  liens, validation du LLM, vidéo sans voix.
- Essai réel sur la machine : un TikTok, un Reel Instagram, un site, puis trois envois d'affilée.
- Essai sur l'iPhone avec les deux raccourcis, guidé par une notice pas à pas dans le README.

## Laissé au développeur
Organisation des modules, schéma SQL exact, textes précis des erreurs.
