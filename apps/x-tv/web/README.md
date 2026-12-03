# OpenTV X — client TV autonome (Pi 4, télécommande Samsung)

Nouveau client de salon, écrit depuis zéro. Ce n’est ni l’extension `scripts/pi4/x-tv-extension/` ni la maquette `labs/x-salon/`, qui restent inchangées. Aucun champ de saisie : tout se fait avec ↑ ↓ ← → OK Retour.

## Modes

- **Compte** (par défaut, `index.html`) : uniquement la passerelle même origine
  `GET /api/x/feed` → `{posts:[…], capabilities?:{like:bool, bookmark:bool}}` et `POST /api/x/action` JSON `{postId, kind, desired}`. Configuration, autorisation et protection des écritures appartiennent au serveur d’intégration. Une erreur affiche un message et **Réessayer**, jamais un faux fil. « Non connecté » est affiché tel quel : ce client ne propose aucun parcours de connexion.
- **Capacités** (champ facultatif) : en mode compte, seule la valeur booléenne `true` ouvre J’aime ou Signet. `false` → « … indisponible : le service X connecté ne le permet pas » ; champ absent ou valeur non booléenne (`"true"`, `1`, `null`) → « … indisponible : non activé par le service X connecté ». Une action fermée reste visible (barrée) avec sa raison, n’est pas annoncée dans l’aide, et OK n’envoie rien.
- **Démo** (`index.html?mode=demo`) : publications fictives en mémoire, bandeau « DÉMO » permanent, aucune requête réseau vers l’API, J’aime/Signet locaux. Jamais utilisée comme repli.

## Navigation

| Touche | Fil | Actions (→) | Détail (OK) |
|---|---|---|---|
| ↑ ↓ | publication précédente/suivante (↑ sur la première : Actualiser) ; le son suit la vidéo en lecture du post sélectionné | change de publication, revient au post | — |
| → / ← | → contrôles du post : ▶ Vidéo, Son (si vidéo), J’aime, Signet | parcourt les contrôles, ← sur le premier → post | mêmes contrôles |
| OK | ouvre le détail | une seule action par pression, maintien compris | lecture/pause, son ou action |
| Retour | demande « Quitter X ? » (Rester par défaut) | revient au post | revient au même post du fil |

La sortie est explicite : seul **Quitter X** appelle `onExit` (par défaut événement annulable `opentv:x-exit`, puis `history.back()`). Les événements clavier non fiables (`isTrusted` faux) et la souris sont ignorés.

## Règles d’action

- La cible est figée à la pression : `postId` + `kind` partent avec la requête ; la réponse s’applique à ce post même si la sélection a bougé.
- État `null` = inconnu : OK n’envoie rien (« état inconnu, rien n’a été envoyé »). Pendant un envoi, OK est ignoré.
- `confirmed` + `value` booléen fixe l’état ; `denied` le laisse inchangé ; `accepted`, `unknown`, erreur HTTP/réseau rendent l’état inconnu jusqu’à **Actualiser le fil**.
- Les citations sont affichées `inert`, sans aucun contrôle.

## Interfaces injectées

`createApp({root, data, media, mode, onExit, mediaOrigins})` (`app.mjs`)

- `data.feed()` → `Promise<{posts:[{id, author, text, liked, bookmarked, videoUrl?, quote?}], capabilities?}>` ; `liked`/`bookmarked` booléen ou `null`. Identifiants uniques et non vides, sinon le fil entier est refusé.
- `data.setAction(postId, kind, desired)` → `Promise<{status:'confirmed'|'accepted'|'unknown'|'denied', value?}>`, `kind` ∈ `like`, `bookmark`. Implémentations : `createGatewayData()` et `createDemoData()` (`data.mjs`).
- Média : `app.mjs` importe directement `createMediaController` de `media.mjs` (contrat documenté en tête de ce fichier). **Aucun repli** : si `media.mjs` manque ou n’exporte pas le contrôleur, `main.mjs` affiche « Le client X n’a pas pu démarrer » et ne charge aucun fil.

## Vidéo et son

- Chaque vidéo autorisée est **un** vrai `<video>` dans la carte du post, dans le fil. Elle ne démarre jamais seule (`autoplay` faux, aucun `play()` sur une flèche) : seul OK sur ▶ lance ou met en pause.
- Le contrôleur rend audible la vidéo **déjà en lecture** du post sélectionné et coupe la précédente, sur ↑ ↓ seulement, après un geste réel (politique de lecture par défaut de Chromium, jamais contournée). Une vidéo quittée continue de jouer, muette.
- **Son** (contrôle du post) coupe/rétablit le son de ce post ; le choix tient quand on revient.
- Persistance : → (contrôles), OK (détail : le même élément y est déplacé puis ramené par Retour) et **Actualiser** gardent les éléments en lecture. La zone Actualiser désélectionne (silence) ; la question « Quitter X ? » coupe le son, **Rester** le rend.
- **Quitter X** : `exit({handoff:true})` coupe, met en pause et décharge chaque lecteur avant l’événement de sortie (restitution du périphérique audio pour Regarder ; délai propre de Chromium, voir `../audio/README.md`).
- Médias autorisés : `.mp4` / `.webm`, même origine ou `https://video.twimg.com` (aligné sur la CSP de `index.html`). Tout autre lien affiche « Média non pris en charge » et n’est jamais chargé.

## Vérifier

```
node --test apps/x-tv/web/test/unit.test.mjs
PLAYWRIGHT=/chemin/node_modules/playwright CHROME=/chemin/chromium SHOT_DIR=/hors/du/depot node apps/x-tv/web/test/e2e.mjs
PLAYWRIGHT=… CHROME=… node apps/x-tv/web/test/negative-controls.mjs   # chaque mutant doit faire échouer l’e2e
```

L’e2e lance un vrai Chromium (politique de lecture par défaut, vérifiée sur la ligne de commande, `--mute-audio`) sur la fixture locale `test/fixture-server.mjs` (publications fictives, 127.0.0.1) qui sert le client **assemblé**, `media.mjs` compris. Il génère des clips VP9/Opus (mire + 440/660/330 Hz) avec `ffmpeg` dans un dossier temporaire, mesure le niveau et la fréquence dominante **par élément** `<video>` (analyseur non relié à la sortie), et écrit les captures PNG dans `SHOT_DIR` (refusé dans le dépôt). `negative-controls.mjs` applique chaque mutation à une copie jetable de `web/`. À lancer sous le verrou Chromium partagé. Une fixture ne prouve ni la télécommande physique, ni le son sur la TV, ni le vrai compte, ni la persistance côté X.
