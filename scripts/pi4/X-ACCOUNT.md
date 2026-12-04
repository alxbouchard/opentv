# Tuile X en mode compte (`OPENTV_X_ACCOUNT`) — migration réversible, NON activée au salon

État : **préparé, désactivé par défaut, non validé en salon, non installé.** Aucun compte X n'est relié : le mode compte
n'est pas « prêt » et ne doit pas être activé au salon tant que le raccord ci-dessous n'est pas livré et validé.

## Ce qui change selon le drapeau

| `OPENTV_X_ACCOUNT` | Tuile « X » (Applications) | Routes | « X · Essai » |
|---|---|---|---|
| `0` (défaut) | `https://x.com/home` dans le profil du kiosque, **comme avant** | `/x-account/`, `/api/x/*` → 404 | inchangée (démo, son drapeau) |
| `1` (+ `OPENTV_X_TV=1`) | même titre, même place ; ouvre `/x-account/` (client X autonome d'OpenTV), jamais x.com | route statique fermée + transport `/api/x/*` | inchangée, toujours distincte |

Retour arrière : remettre `OPENTV_X_ACCOUNT=0` puis `sudo systemctl restart opentv.service` (et recharger `/tv`).
Rien d'autre à défaire : la route ne pose aucun cookie, le client n'utilise aucun stockage web, ne navigue jamais vers
x.com et ne touche pas le profil Chromium ; la session x.com existante reste celle d'avant (testé : en-têtes sans
`Set-Cookie`, sources sans `localStorage`/`sessionStorage`/`indexedDB`/`document.cookie`, aucune requête hors loopback
depuis `/x-account/`). L'extension X du kiosque reste chargée (`OPENTV_X_TV=1`) mais ne s'injecte que sur x.com.

## Aucune démo implicite

`ui/x-account/account.mjs` n'importe pas `createDemoData` et ignore `?mode=demo`. Sans adaptateur de compte,
`/api/x/status` répond `not_configured` (jamais `connected`), le fil n'est même pas demandé et l'écran dit :
« aucun compte relié », comment la connexion se fera **sans clavier** (autorisation officielle de X approuvée sur le
téléphone, rien tapé sur la télé, aucun mot de passe donné à OpenTV) et que **ce parcours n'est pas encore installé**.
Aucune URL n'est affichée ni inventée, aucune connexion n'est simulée. OK ou Échap ramène à `/tv`.

## Contrats d'intégration

**Page ↔ service** (même origine, portes TV : loopback, `Host`, UID du kiosque, clé TV `X-OpenTV-TV` injectée dans
`index.html` comme pour `tv.html`) — contrat du client web (`apps/x-tv/web/README.md`) inchangé :

- `GET /api/x/status` → `{ok, mode:"compte", state:"not_configured"|"disconnected"|"connected"}`
- `GET /api/x/feed` → `{posts:[{id, author, text, liked, bookmarked, videoUrl?, quote?}], capabilities?:{like, bookmark}}` ;
  `503 not_configured`, `401 auth`, `502 upstream` (aucun détail d'erreur transmis).
- `POST /api/x/action` `{postId, kind:"like"|"bookmark", desired:bool}` (Origin = page, JSON exact, ≤ 512 o) →
  `{status:"confirmed"|"accepted"|"unknown"|"denied", value?}`.
- Côté page : `createGatewayData({fetch: keyedFetch()})` — seule adaptation : l'en-tête de clé et la liste fermée des
  trois chemins. `Sec-Fetch-Site` autre que `same-origin` → 403.

**Service ↔ compte** : `app.x_account_adapter` (Python, **injecté par le code d'assemblage**, jamais chargé depuis
une configuration ; `None` par défaut) :

```
status() -> "connected" | "disconnected"
capabilities() -> {"like": bool, "bookmark": bool}     # droit COURANT d'écrire, relu à chaque action
feed() -> {"posts": [...], "capabilities": {...}}     # lève xaccount.AuthRequired / toute autre exception = upstream
set_action(post_id, kind, desired) -> {"status": ..., "value"?: bool}
```

Portes d'action du service, avant tout appel à `set_action` (en plus du `=== true` du client) : post de premier
niveau du **dernier fil servi** (jamais un post cité), capacité `True` à ce fil **et** maintenant, état servi connu
(booléen) et opposé à `desired`, une seule écriture en vol. Refus = `denied` sans appel. `accepted`/`unknown` rendent
l'état inconnu jusqu'au prochain fil (un 2e OK ne réécrit donc jamais). Aucun identifiant ni texte journalisé.

## Raccord restant (aucun « ready »)

1. **Adaptateur réel** : relier `apps/x-tv/gateway.py` (`AccountGateway`) + `apps/x-tv/provider/x_official`
   (`XOfficialProvider`) à l'interface ci-dessus, les empaqueter dans l'installeur et les instancier dans le service.
   Non fait ici (zones provider/gateway/serveur de dev non modifiées).
2. **Autorisation du compte sans clavier** : parcours OAuth 2.0 PKCE officiel de X approuvé sur le téléphone, stockage
   du jeton côté service (root/opentv, hors Git), révocation. Aucune app X, aucun consentement ni budget approuvé à ce
   jour (voir `apps/x-tv/provider/RAPPORT.md`) ; le fil officiel est chronologique, pas « Pour toi » ; l'écriture
   J'aime n'est pas offerte en libre-service.
3. **Médias X** : la CSP autorise `https://video.twimg.com`, mais la politique Chromium du kiosque
   (`URLBlocklist: *`, `URLAllowlist` sans twimg) n'a pas été modifiée : la lecture de médias X réels sur la Pi est
   **non vérifiée**. Les clips du banc sont servis à une URL de fixture même origine.
4. **Retour physique court** (voir ci-dessous).

## Télécommande : ce qui est vérifié, et la limite de la sortie physique

Vérifié au banc (Chromium complet réel, fichiers installés par `install.sh --root`, vrai service, compte fictif,
`tests/test_x_account.py::TestXAccountTileBrowser`) depuis la **tuile** X de `/tv` :

- OK sur la tuile : le service pose le témoin « X ouvert » puis la page ouvre `/x-account/`.
- ↓ / ↑ : la vidéo sélectionnée démarre **avec le son**, la précédente est coupée **et mise en pause** (niveau et
  fréquence mesurés par lecteur : 440 Hz puis 660 Hz puis 440 Hz) ; post texte = silence ; rafale de 7 flèches = au
  plus un lecteur hors pause ; **aucune écriture** au défilement, aucun clic.
- → : contrôles du post (▶, Son, J'aime) ; **OK tenu** (1 appui + 5 répétitions) = **une seule** écriture.
- OK sur le post : détail (même `<video>`, lecture conservée) ; **Échap** (Retour clavier) : retour au même post du
  fil, vidéo revenue dans sa carte ; Échap au fil : « Quitter X ? » (Rester au focus) ; → Quitter + OK : `/tv`, aucun
  nouveau lecteur ni requête média ensuite.
- **KEY_EXIT 174** sur un périphérique `vc4-hdmi` simulé, vraie aide (`OPENTV_X_BACK=1`) et vraie action root :
  depuis le **détail**, aucune page n'accuse le Retour → après l'attente d'accusé (`ACK_S` = 3 s, mesuré 3,1 s) le
  kiosque est relancé → `/tv`, témoin retiré, aide désarmée. Un 174 venu d'un clavier n'est jamais lu.

**Limite exacte de la sortie physique** : la touche Retour Samsung n'est pas délivrée à la page (Chromium/Wayland) et
le relais de Retour court (`/api/tv/x/remote`) n'accepte que l'origine de l'extension x.com. Dans le mode compte,
**tout Retour physique** (court ou tenu, depuis le fil, le détail ou « Quitter X ? ») **quitte donc X par la relance du
kiosque** : appui court après ≈ 3 s (mesuré au banc) ; appui tenu après ≈ 1 s + 4 s (`HOLD_S` + `EXIT_GRACE_S`, lu
dans le code, non mesuré ici) — jamais un pas en arrière dans le client, jamais l'état restauré ; la lecture en cours
est coupée par la relance. Détail → fil et « Quitter X ? » ne sont atteignables qu'au **clavier** (Échap/Retour
arrière) ou par une télécommande qui envoie ces touches à Chromium — **pas** par le Retour Samsung tel qu'il arrive
aujourd'hui. Relayer ce Retour à la page locale (accusé par document, comme `xremote.js`) est un raccord à faire.

Non vérifié : télécommande Samsung physique, son audible sur la TV et sortie HDMI, passage à « Regarder » après ce
client sur la Pi, vrai compte, persistance côté X, médias `video.twimg.com` réels.

## Tests

```sh
cd scripts/pi4
python3 -m unittest -v tests.test_x_account            # contrat, drapeau, retour arrière, portes (sans navigateur)
OPENTV_TEST_PLAYWRIGHT=…/playwright-core OPENTV_TEST_CHROME_FULL=…/chrome \
  python3 -m unittest -v tests.test_x_account.TestXAccountTileBrowser   # banc Chromium, sous le verrou partagé
```

Le banc exige `node`, `ffmpeg` (clips 440/660 Hz générés dans un dossier temporaire), un Chromium complet et la
politique de lecture par défaut (`--mute-audio`, mesure par analyseur non relié à la sortie).
