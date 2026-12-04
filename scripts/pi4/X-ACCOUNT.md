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
- Témoin négatif : `ui/x-account/remote.mjs` retiré de l'installation, le client marche encore et un **KEY_EXIT 174**
  depuis le détail n'est accusé par aucune page → filet après `ACK_S` (mesuré ≈ 3,1–3,3 s) → `/tv`.

## Retour physique Samsung (KEY_EXIT 174) dans le mode compte

La touche n'est jamais livrée à la page (Chromium/Wayland). La vraie aide `opentv-x-escape` (evdev `vc4-hdmi`, armée
par le témoin « X ouvert ») pose l'appui ; `opentv.service` le relaie avec le **même** `RemoteRelay` que l'extension
x.com, mais par des routes propres au mode compte : `POST /api/x/remote` `{since, page}` et `/api/x/remote/ack`
`{id, result, page}` (drapeau, clé TV, `Sec-Fetch-Site: same-origin`, `Origin` = la page, JSON fermé ≤ 256 o). Les
routes de l'extension (`/api/tv/x/remote*`, `Origin` de l'extension) sont inchangées et refusent la page locale.
`ui/x-account/remote.mjs` (module isolé, chargé à part par `account.mjs`) décide et accuse ; le pas est exécuté par
`createApp().back()` = le **même réducteur** que la touche Retour du client (jamais OK ni flèche : aucune action de
compte, aucune lecture, aucun rechargement).

| Où | Retour court | Retour tenu (≥ `HOLD_S`) |
|---|---|---|
| détail d'un post | fil, **même post** (même `<video>`, lecture conservée) | OpenTV |
| contrôles d'un post (→) | le post | OpenTV |
| fil / écran d'état | « Quitter X ? », **Rester** au focus | OpenTV |
| « Quitter X ? » | Rester (Quitter = choix explicite → + OK) | OpenTV |
| « aucun compte relié », démarrage, erreur | OpenTV | OpenTV |

Garde-fous : document **visible** seulement (masqué : ni attente, ni accusé, ni action) ; un appui à la fois ; action
SEULEMENT après un accusé **accepté** (premier de cet appui, par ce document qui l'a reçu) en ≤ 1 s, document visible et
client dans le **même état** ; un appui antérieur au document n'est jamais rejoué (service : `stale`, pas de relance) ;
jeton de document renouvelé après restauration du cache. **Secours inchangé** : sans accusé (page figée, module absent,
service en panne) l'aide relance le kiosque après `ACK_S` ; tenue accusée mais X toujours ouvert après `EXIT_GRACE_S` :
relance.

Vérifié au banc (`tests/test_x_account_remote.py::TestXAccountRemoteBrowser` : Chromium complet, fichiers installés,
vrai service, vraie aide, octets 174 sur un `vc4-hdmi` simulé, **aucune** touche Retour/Échap envoyée à la page) :
non relié → `/tv` ; détail → fil même post, vidéo revenue dans sa carte et toujours en lecture, même document ;
fil → « Quitter X ? » → Rester → « Quitter X ? » → Quitter (→ + OK) → `/tv` ; appui tenu → `/tv` sans relance ;
appui antérieur au document (1re attente retenue) → `stale`, rien fait, pas de relance ; document masqué → aucun accusé,
rien fait, relance ; page figée 6 s dans le détail → relance à ≈ 3,2 s, accusé tardif refusé (409), aucun pas au dégel.
Accusé reçu ≈ 0,05–0,14 s après l'appui ; aucune relance quand la page accuse. Témoins négatifs : 4 mutants navigateur
(pas sans effet, accusé d'un document masqué, action sans accusé accepté, « Quitter X ? » qui quitte) font échouer le
banc ; 14 mutants du module échouent au harnais Node (`tests/x_account_remote_harness.mjs`).

Limites : visibilité masquée **simulée** dans la page (Chromium headless garde tout onglet « visible ») ; attentes
abandonnées d'un document fermé occupent le service jusqu'à 8 s (au-delà de 2 : `429`, la page réessaie après 1 s ;
un appui dans cet intervalle passe par le filet) ; clé TV tournée (service relancé) : plus d'attente, filet seul.

Non vérifié : télécommande Samsung physique (Retour court compris : banc seulement), son audible sur la TV et sortie HDMI, passage à « Regarder » après ce
client sur la Pi, vrai compte, persistance côté X, médias `video.twimg.com` réels.

## Tests

```sh
cd scripts/pi4
python3 -m unittest -v tests.test_x_account tests.test_x_account_remote   # contrat, portes, harnais + mutants
OPENTV_TEST_PLAYWRIGHT=…/playwright-core OPENTV_TEST_CHROME_FULL=…/chrome \
  python3 -m unittest -v tests.test_x_account.TestXAccountTileBrowser \
  tests.test_x_account_remote.TestXAccountRemoteBrowser   # banc Chromium, sous le verrou partagé
```

Le banc exige `node`, `ffmpeg` (clips 440/660 Hz générés dans un dossier temporaire), un Chromium complet et la
politique de lecture par défaut (`--mute-audio`, mesure par analyseur non relié à la sortie).
