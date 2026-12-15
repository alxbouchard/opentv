# OpenTV X — client TV autonome (Pi 4, télécommande Samsung)

**0.9.0 — client X de salon.** `X` garde le site officiel et son profil. `X · Compte` et `X · Essai` partagent désormais une interface 1080p, une publication par écran. Sur le fil, ↑ ↓ change de publication et lance sa vidéo avec le son, ← cible le cœur sans agir, → donne accès aux commandes, OK ouvre le détail, ↑ ↓ y fait défiler le texte. L’essai reste fictif, sans requête X. Le bouton Son respecte la sourdine volontaire du post. Un refus d’autoplay à froid est indiqué et nécessite un geste réel. Aucune modification des réglages audio ni du navigateur.

Le fil autonome est celui des **Abonnements** par ordre antéchronologique, pas « Pour toi ». La connexion seule ne donne ni budget de lecture ni droit d’écriture. Lecture payante désactivée par défaut. Sur l’offre libre-service, pas de J’aime par API ([changement du 20 avril 2026](https://docs.x.com/changelog)). Quand le fil autorisé fournit une cible vérifiée, ← puis OK sur « Aimer sur iPhone » affiche un QR local vers [l’intention de X](https://docs.x.com/x-for-websites/web-intents/overview). Seul le propriétaire décide sur son téléphone. La TV ne navigue pas sur X, ne marque pas le post comme aimé et ne déduit aucun succès du scan. Retour ferme le QR. Ce chemin nécessite un post réel déjà chargé : avec le budget fermé, utiliser la tuile X actuelle.

Nouveau client de salon, écrit depuis zéro. Ce n’est ni l’extension `scripts/pi4/x-tv-extension/` ni la maquette `labs/x-salon/`, qui restent inchangées. Aucun champ de saisie : tout se fait avec ↑ ↓ ← → OK Retour.

## Navigation et charge

Sur les longs fils, fenêtre glissante de trois cartes au maximum : la sélection et ses voisines ; les petits lots (cinq messages ou moins) restent montés. Les changements de focus ne remplacent pas le lecteur. Quitter la fenêtre décharge le média mais conserve le choix de sourdine. Une modale interrompt le son et la vidéo ; fermer la modale reprend seulement une lecture qu’elle a interrompue. L’arrière-plan reste silencieux. La source privilégie un MP4 jusqu’à 3 Mbit/s, à défaut le débit valide le plus faible. Photos via `pbs.twimg.com/media/` uniquement dans le client Compte du Pi. Ni les citations ni les republications ne fournissent de cible de substitution.

Le banc `node test/salon.browser.mjs` (mêmes variables que `test/e2e.mjs`) simule 100 publications vidéo en local. Mesure entre événement clavier et prochain `requestAnimationFrame` après lecture de la géométrie, pas le décodage, la latence HDMI ou la fluidité du Pi. `server/browser_check.py` teste deux droits fictifs distincts, avec relecture des écritures sur FakeX seulement. Ne pas présenter ces résultats comme un J’aime réel ni comme une mesure sur iPhone.

## Modes

- **Compte** (par défaut, `index.html`) : uniquement la passerelle même origine
  `GET /api/x/feed` → `{posts:[…], capabilities?:{like:bool, bookmark:bool}}` et `POST /api/x/action` JSON `{postId, kind, desired}`. Configuration, autorisation et protection des écritures appartiennent au serveur d’intégration. Une erreur affiche un message et **Réessayer**, jamais un faux fil. « Non connecté » est affiché tel quel : ce client ne propose aucun parcours de connexion.
- **Capacités** (champ facultatif) : en mode compte, seule la valeur booléenne `true` ouvre J’aime ou Signet. `false` → « … indisponible : le service X connecté ne le permet pas » ; champ absent ou valeur non booléenne (`"true"`, `1`, `null`) → « … indisponible : non activé par le service X connecté ». Une action fermée reste visible (barrée) avec sa raison, n’est pas annoncée dans l’aide, et OK n’envoie rien.
- **Démo** (`index.html?mode=demo`) : publications fictives en mémoire, bandeau « DÉMO » permanent, aucune requête réseau vers l’API, J’aime/Signet locaux. Jamais utilisée comme repli.

## Hôte OpenTV Pi (tuile « X · Compte », à côté de la tuile X qui ouvre x.com)

`scripts/pi4/ui/x-account/account.mjs` sert ces modules **tels quels** sur `/x-account/` quand `OPENTV_X_ACCOUNT=1` (défaut 0) : mode compte seulement, transport `/api/x/*` du service TV avec la clé TV, aucune démo. L’hôte gère la connexion (QR local de l’URL officielle de X, Annuler) et passe un `menu` « Compte X » (Revenir au fil · Déconnecter le compte X · Quitter X). Contrats, prérequis et limites (Retour physique Samsung) : [`scripts/pi4/X-ACCOUNT.md`](../../../scripts/pi4/X-ACCOUNT.md).

**Menu d’hôte facultatif** : `createApp({…, menu: {label, title, choices:[{id, label, danger?}], onChoose(id)}})`. Un second contrôle d’en-tête (→ depuis « Actualiser », ou à côté de « Réessayer » sur un écran d’état) ouvre une fenêtre de choix, flèches + OK seulement ; le choix 0 referme sans rien appeler, les autres appellent `onChoose(id)` une fois. La lecture est coupée pendant la fenêtre (comme « Quitter X ? »). Sans `menu`, rien ne change (« X · Essai »).

## Navigation

| Touche | Fil | Actions (→) | Détail (OK) |
|---|---|---|---|
| ↑ ↓ | publication précédente/suivante (↑ sur la première : Actualiser) ; la vidéo du post sélectionné démarre avec le son, la précédente est mise en pause | change de publication, revient au post | — |
| → / ← | ← raccourci cœur si proposé ; → contrôles du post : ▶ Vidéo, Son (si vidéo), J’aime, Signet | parcourt les contrôles, ← sur le premier → post | mêmes contrôles |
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

- Chaque vidéo autorisée est **un** vrai `<video>` dans la carte du post, dans le fil (attribut `autoplay` jamais posé).
- **Lecture à la sélection** (contrôleur `playOnSelect: true`) : quand ↑ ↓ sélectionne un post vidéo, la vidéo précédente est coupée **puis mise en pause**, puis celle du post choisi démarre aussitôt **son actif**, sans OK. Une seule vidéo joue à la fois. Post texte, zone Actualiser, Quitter X : silence, tout en pause. Un seul `play()` par changement de sélection : focus des contrôles (→ ←), rendu, détail, Actualiser ou question de sortie ne relancent jamais.
- OK sur ▶/❚❚ met en pause ou reprend à la main ; une pause manuelle tient tant que la sélection ne change pas (re-sélectionner le post le relance).
- **Refus honnête** : si Chromium refuse `play()` (politique de lecture par défaut, jamais contournée, p. ex. fil dont le premier post est une vidéo, au chargement sans activation), la vidéo reste en pause et muette, la carte affiche « Lecture refusée · une touche la relance », et un seul nouvel essai a lieu au premier vrai geste si la sélection n'a pas changé. Aucun geste n'est fabriqué ; le `play()` interrompu par une sélection plus récente (défilement rapide) n'est pas un refus.
- **Son** (contrôle du post) coupe/rétablit le son de ce post ; le choix tient quand on revient (la vidéo redémarre alors muette).
- Persistance : → (contrôles) et OK (détail : le même élément y est déplacé puis ramené par Retour) gardent la lecture ; **Actualiser** garde les mêmes éléments (aucun redémarrage). La zone Actualiser désélectionne (silence, pause) ; la question « Quitter X ? » coupe le son, **Rester** le rend.
- **Quitter X** : `exit({handoff:true})` coupe, met en pause et décharge chaque lecteur avant l’événement de sortie (restitution du périphérique audio pour Regarder ; délai propre de Chromium, voir `../audio/README.md`). Aucun nouveau lecteur n’est créé ensuite dans la page (ni `<video>`, ni requête média).
- Médias autorisés : `.mp4` / `.webm`, même origine ou `https://video.twimg.com` (aligné sur la CSP de `index.html`). Tout autre lien affiche « Média non pris en charge » et n’est jamais chargé.

## Vérifier

```
node --test apps/x-tv/web/test/unit.test.mjs
PLAYWRIGHT=/chemin/node_modules/playwright CHROME=/chemin/chromium SHOT_DIR=/hors/du/depot node apps/x-tv/web/test/e2e.mjs
PLAYWRIGHT=… CHROME=… node apps/x-tv/web/test/negative-controls.mjs   # chaque mutant doit faire échouer l’e2e
```

L’e2e lance un vrai Chromium (politique de lecture par défaut, vérifiée sur la ligne de commande, `--mute-audio`) sur la fixture locale `test/fixture-server.mjs` (publications fictives, 127.0.0.1) qui sert le client **assemblé**, `media.mjs` compris. Il génère des clips VP9/Opus (mire + 440/660/330 Hz) avec `ffmpeg` dans un dossier temporaire, mesure le niveau et la fréquence dominante **par élément** `<video>` (analyseur non relié à la sortie), l’avance de `currentTime`, l’exclusivité (une seule vidéo hors pause), le refus réel de `play()` au chargement sans activation (`NotAllowedError` relevé par une sonde passive, lecture CDP `userGesture:false`), le défilement rapide et la sortie sans nouveau lecteur. Il rejoue aussi **« X · Essai »** (`/x-trial/`, même liste fermée et même CSP que `scripts/pi4/opentv_pi/xtrial.py`, `trial.mjs` livré) avec les **clips d’origine** de `demo-media/`, au repos : ↓ Aurore audible, ↓ Lac audible (Aurore en pause), ↑ Aurore revient avec son et image, zéro OK. Il écrit les captures PNG dans `SHOT_DIR` (refusé dans le dépôt). `negative-controls.mjs` applique chaque mutation à une copie jetable de `web/`. À lancer sous le verrou Chromium partagé. Une fixture ne prouve ni la télécommande physique, ni le son sur la TV, ni le vrai compte, ni la persistance côté X.
