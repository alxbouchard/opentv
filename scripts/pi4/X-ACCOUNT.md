# Tuile « X · Compte » (`OPENTV_X_ACCOUNT`) — l'application X d'OpenTV reliée au compte X officiel

État : **raccordé et exercé au banc, désactivé par défaut, non installé, non validé en salon.** Quand
`OPENTV_X_ACCOUNT=1`, une tuile séparée **« X · Compte »**, juste à côté de « X », ouvre l'application X d'OpenTV
(`/x-account/`). Depuis 0.7.37, la tuile **« X »** ouvre toujours `https://x.com/home` (session x.com et extension
inchangées) : l'application ne la remplace plus. Elle se connecte au compte d'Alex par
l'autorisation **officielle** de X approuvée sur le téléphone (OAuth 2.0 PKCE), sans clavier ni mot de passe sur la
télé, puis lit le fil « Abonnements » par l'API officielle. La lecture ne démarre qu'avec un budget privé
explicitement autorisé par Alex (un nombre de requêtes par jour UTC, pas un montant d'argent). Rien n'a été fait avec
un vrai compte X, une vraie app X ou de l'argent réel.

## Parcours à la télécommande (flèches + OK seulement)

1. **Tuile « X · Compte »** (à droite de « X ») → OK. Sans configuration du propriétaire : « compte non configuré », rien d'autre (aucune démo).
2. **Connecter** (au focus) → OK. La télé affiche un **QR dessiné localement** (`qrcode.js` déjà livré, aucun service
   externe) de l'URL officielle `https://x.com/i/oauth2/authorize?…` générée par le service (S256, `state` unique,
   `redirect_uri` exacte, scopes minimaux `tweet.read users.read offline.access`), un compte à rebours et
   **Annuler** au focus. Le service ouvre **seulement à ce moment** le retour HTTPS sur le LAN.
3. Le téléphone scanne le QR, ouvre x.com, Alex se connecte si besoin puis **accepte chez X**. X renvoie le téléphone
   vers `https://<nom>:8443/x/oauth/callback`. Le service vérifie l'hôte, le chemin, la requête et le `state`, puis
   échange le code (avec le verifier, qui ne quitte jamais le service). Il range les jetons (opentv 0600) et referme le
   port. La télé, qui interroge toutes les 2 s, passe d'elle-même à l'écran suivant.
4. **Compte relié, budget à zéro** (défaut) : « Lecture du fil désactivée : aucun budget d'API… aucune requête… aucun
   coût ». Boutons : Réessayer · **Revenir à OpenTV** (focus) · Déconnecter le compte X. Le fil n'est pas demandé.
5. **Budget autorisé** : le fil réel s'affiche (même client que « X · Essai » : ↑↓ sélection avec son, → contrôles,
   OK détail). J'aime/Signet restent **barrés** (aucune écriture consentie par défaut).
6. **Compte X** : ↑ jusqu'à « ⟳ Actualiser le fil », → **Compte X**, OK : Revenir au fil · Déconnecter le compte X ·
   Quitter X. **Déconnecter** demande une confirmation (**Annuler** au focus), puis supprime d'abord le fichier de
   jetons de la boîte et demande ensuite la révocation à X. Le service garde sa copie en mémoire seulement le temps
   de cette révocation, puis l'abandonne : le ramasse-miettes de Python la libère, aucun effacement de la mémoire ni
   du disque n'est prouvé (suppression du fichier, pas réécriture). Si X ne confirme pas, l'écran dit de retirer
   OpenTV dans x.com › Paramètres › Applications connectées.

États lisibles, aucune facturation par OpenTV et aucun nouvel essai automatique :

| Situation | Ce qu'affiche la télé | Requêtes API |
|---|---|---|
| QR annulé / expiré / refusé sur le téléphone / échec | raison + **Connecter** | 0 |
| retour HTTPS impossible (IP changée, port pris) | « n'a pas pu s'ouvrir… rien n'a été envoyé » | 0 |
| relié, pas de `x-api-budget.json` | budget à zéro (étape 4) | 0 |
| plafond quotidien de requêtes OpenTV atteint | « Rien n'est envoyé à X avant minuit UTC » | 0 |
| X : 402 / `usage-capped` (crédits, plafond de dépense) | « crédits d'API épuisés ou plafond de dépense… » | 1 refusée |
| X : 429 | « X limite temporairement les lectures » | 1 refusée |
| X : 403 / 401 | droits insuffisants / « déconnecte puis reconnecte » | 1 refusée |

La correspondance 402/`usage-capped` → « crédits » est une **hypothèse** (la doc X dit seulement « solde ≤ 0 ⇒
requêtes bloquées ») : à confirmer au premier refus réel.

## Sécurité, uid, LAN

- Page ↔ service : mêmes portes que `/tv` (boucle locale, `Host`, **UID du kiosque**, clé TV), `Origin` exacte et
  `Sec-Fetch-Site` same-origin pour les POST, corps exactement `{}`, une opération de compte à la fois.
- La page ne reçoit **jamais** de jeton, de code, de verifier ni de secret client. `GET /api/x/account` renvoie une
  liste fermée de clés. L'URL d'autorisation n'est rendue que si elle commence par l'URL officielle de X. Le journal
  du service ne contient que des opérations (`connect`/`cancel`/`disconnect`, issue), jamais d'URL.
- Exposition LAN : **un seul** port, HTTPS (TLS ≥ 1.2, certificat du nom), lié à l'IP LAN précise configurée et ouvert
  seulement entre « Connecter » et la fin de la demande : consommée, annulée (bouton **Annuler** ou Retour court
  accusé, voir plus bas), expirée (10 min) ou **abandonnée** (la page n'a plus interrogé le service depuis 15 s :
  page figée, ou kiosque relancé par le filet du Retour faute d'accusé). Il n'accepte que le
  chemin exact, le `Host` exact et une source privée. Aucun autre service n'est exposé. Le compte n'est jamais lisible
  depuis le LAN. En mode explicite `tailscale_ipv4` (voir « Variante Tailscale IPv4 »), ce même port écoute sur
  **une** IPv4 Tailscale exacte de la Pi et n'accepte qu'**une** IPv4 source exacte (le téléphone) : ni boucle
  locale, ni LAN, ni autre appareil du tailnet, refus à l'acceptation avant la poignée de main TLS.
- Fichiers : configuration et secrets dans `/etc/opentv/x-account/` (dossier root:opentv 0750, fichiers opentv 0600).
  L'état privé (jetons, budget, compteur) est dans `/var/lib/opentv/x-account/` (opentv 0700). Ces deux dossiers sont
  créés par `tmpfiles`. Le service refuse tout fichier mal protégé, d'un autre propriétaire, lié symboliquement ou
  dans un dépôt Git (`config_refused`, aucun port). Le kiosque (`opentv-kiosk`) ne peut lire aucun de ces fichiers.
  Parmi les unités qui tournent sous l'UID `opentv`, seul `opentv.service` atteint **ces deux dossiers** :
  `opentv-catalogue-refresh`, `opentv-catalogue-ratings`, `opentv-catalogue-ratings-retry`, `opentv-cec`,
  `opentv-cec-announce`, `opentv-cec-follower` et `opentv-cec-return` (sept unités sœurs non root) masquent
  **seulement** les deux arbres `/etc/opentv/x-account` et `/var/lib/opentv/x-account` (`InaccessiblePaths=-…`,
  optionnels). L'exclusivité ne vaut donc que pour ce qui est rangé dedans : JSON, secret client, certificat et clé
  TLS (`client_secret_file`, `tls_cert_file`, `tls_key_file`) dans `/etc/opentv/x-account/`, `state_dir` (jetons,
  budget, compteur) égal à `/var/lib/opentv/x-account` ou en dessous. Un fichier placé ailleurs, même en chemin absolu,
  propriétaire `opentv` et mode 0600 (contrôles que le service fait bien), reste lisible par ces sept unités du même
  UID : le mode ne sépare pas deux processus `opentv`. Les unités root ne les masquent pas (root les lit de toute
  façon). Le profil Chromium du kiosque n'est **ni lu ni modifié** : aucun cookie, aucun stockage, aucune navigation
  vers x.com.
- Pas de second compte : « Connecter » n'existe que déconnecté, et le service refuse une 2e demande (409).

## Médias X

Les vidéos du fil sont les variants MP4 `https://video.twimg.com/…` de l'API. Le banc hors compte
`apps/x-tv/media-tests/kiosk-policy/` montre que la politique du kiosque (`URLBlocklist: *`) bloque les
**navigations** vers ce domaine, mais pas les **vidéos** d'une page `http://127.0.0.1`. **Aucun élargissement de
politique** n'est fait. Mesure sur Chromium 156 Debian, pas sur le Chromium de la Pi : à confirmer au salon.

## Prérequis pour Alex (rien de cela n'est simulable)

1. **App X** dans `console.x.com` (compte développeur, Developer Agreement) : OAuth 2.0 activé, type **Web App**
   (client confidentiel). Callback URL **exactement** `https://xtv.<ton-domaine>:8443/x/oauth/callback`. Noter le
   Client ID et le Client Secret.
2. **Nom + certificat** : `xtv.<ton-domaine>` doit résoudre **sur le Wi-Fi de la maison** vers l'IP LAN de la Pi
   (IP réservée dans le routeur). Il faut aussi un certificat **publiquement reconnu** pour ce nom, par exemple
   Let's Encrypt par défi DNS-01 : aucun port ouvert sur Internet. Vérifier que le routeur n'écarte pas une réponse
   DNS vers une IP privée. Le port **8443** est imposé : le service n'a pas le droit d'écouter sur 443.
3. **Fichiers sur la Pi** (dossiers créés par l'installation) :

   ```sh
   sudo install -o opentv -g opentv -m 0600 client-secret   /etc/opentv/x-account/client-secret
   sudo install -o opentv -g opentv -m 0600 fullchain.pem   /etc/opentv/x-account/tls.pem
   sudo install -o opentv -g opentv -m 0600 privkey.pem     /etc/opentv/x-account/tls.key
   sudo install -o opentv -g opentv -m 0600 x-account.json  /etc/opentv/x-account/x-account.json
   ```

   avec `x-account.json` :

   ```json
   {"version": 1, "client_id": "<Client ID>", "client_secret_file": "/etc/opentv/x-account/client-secret",
    "redirect_uri": "https://xtv.<ton-domaine>:8443/x/oauth/callback",
    "callback_bind": "<IP LAN de la Pi>", "callback_port": 8443,
    "tls_cert_file": "/etc/opentv/x-account/tls.pem", "tls_key_file": "/etc/opentv/x-account/tls.key",
    "state_dir": "/var/lib/opentv/x-account", "features": {"offline_access": true}}
   ```

   Vérifier sans réseau : `sudo -u opentv /opt/opentv/bin/opentv-pi x-account status` → `"configured": true`.
   La commande, lancée en `opentv`, ne peut pas lire `/etc/opentv/opentv.env` (root 0640). Elle prend donc le chemin par
   défaut ci-dessus. Si `OPENTV_X_ACCOUNT_CONFIG` y désigne un autre fichier, ajouter
   `--config <même chemin absolu>` à **chaque** commande `x-account` (`status`, `budget`). Seul le chemin est
   affiché, jamais le contenu ni un secret. Pour l'installation standard, un chemin personnalisé reste **dans**
   `/etc/opentv/x-account/` (JSON, secret, certificat, clé) et `state_dir` dans `/var/lib/opentv/x-account` : ce sont
   les seuls arbres masqués aux sept unités sœurs (voir « Fichiers » plus haut). Un chemin absolu en 0600 ailleurs est
   accepté par le service et la commande mais ne suffit pas à l'isoler.
   **Variante Tailscale IPv4 (optionnelle, mode explicite).** Si le téléphone joint la Pi par son tailnet plutôt que
   par le Wi-Fi, `x-account.json` porte **en plus** les deux clés suivantes, et `callback_bind` devient l'IPv4
   Tailscale de la Pi (valeurs privées, uniquement dans ce fichier sur la Pi, jamais dans le dépôt) :

   ```json
   {"callback_mode": "tailscale_ipv4",
    "callback_bind": "<IPv4 Tailscale de la Pi>",
    "callback_peer_ipv4": "<IPv4 Tailscale du téléphone>"}
   ```

   - `callback_mode` vaut exactement `"tailscale_ipv4"` ; absent = mode historique inchangé (IP LAN, sources
     privées). `callback_mode` sans `callback_peer_ipv4` (ou l'inverse), une autre valeur, ou un mélange (écoute
     LAN, boucle locale ou IPv6 avec ce mode) ⇒ `config_refused`, journalisé par type d'erreur seulement.
   - Les deux valeurs sont des IPv4 **littérales**, écrites canoniquement, **distinctes**, dans 100.64.0.0/10
     (hors 100.64.0.0, 100.127.255.255, 100.100.100.100 et 100.115.92.0/23, adresses de service de Tailscale).
     Jamais un nom, un CIDR, une liste ni une IPv6. Une seule source : un autre appareil du même tailnet, la Pi
     elle-même, la boucle locale et le LAN sont refusés **avant** la poignée de main TLS (aucun octet TLS émis).
   - Le reste ne change pas : même `redirect_uri` (nom DNS + port 8443 + `/x/oauth/callback`), même `Host` exact,
     même certificat publiquement reconnu pour ce nom, même OAuth PKCE S256, `state` unique, fermeture du port dès
     la demande consommée/annulée/expirée/abandonnée. Le nom de la `redirect_uri` doit résoudre, **sur le
     téléphone**, vers l'IPv4 Tailscale de la Pi.
   - L'IPv4 Tailscale de la Pi doit être attribuée quand on appuie sur **Connecter** (`tailscaled` actif) ; sinon
     l'écran dit « n'a pas pu s'ouvrir… rien n'a été envoyé » (`callback_unavailable`). Si l'une des deux adresses
     change dans la console Tailscale, corriger le fichier puis redémarrer `opentv.service`.
   - OpenTV ne configure pas Tailscale : avec `--shields-up`, le nœud refuse toute connexion entrante du tailnet. Une
     ouverture limitée à ce port et à ce téléphone (règles d'accès du tailnet) reste à faire et à vérifier par le
     propriétaire ; ce filtre applicatif ne la remplace pas.

4. **Activer la tuile** : `OPENTV_X_ACCOUNT=1` (avec `OPENTV_X_TV=1`) dans `/etc/opentv/opentv.env`, puis
   `sudo systemctl restart opentv.service`. Ensuite, sur la télé : tuile « X · Compte » → Connecter → scanner → accepter.
5. **Budget (seulement si Alex accepte la dépense)** : crédits et **plafond de dépense** dans la console X, puis
   `sudo -u opentv /opt/opentv/bin/opentv-pi x-account budget 50` (requêtes par jour UTC, 1 à 1000).
   `… x-account budget off` coupe aussitôt toute lecture. Un fil sans écriture coûte au moins 2 requêtes
   (`users/me` + fil). Ce budget OpenTV compte des **requêtes**, jamais des dollars : OpenTV ne connaît ni le prix
   d'une requête ni le solde de crédits. Seul le plafond de dépense de la console X borne l'argent. Le coût réel se
   lit dans la console après le premier appel (voir `apps/x-tv/provider/RAPPORT.md`).
6. Optionnel : `"like_read": true, "bookmark_read": true` (état J'aime/Signet, lectures en plus) et
   `"bookmark_write": true` (Signet en écriture, consentement + dépense). J'aime en écriture : jamais (retiré du
   self-serve par X).

Retrait : `OPENTV_X_ACCOUNT=0` puis redémarrer `opentv.service`. La tuile « X · Compte » disparaît ; la tuile X
ouvre x.com comme avant, session intacte (elle ne dépend pas de ce drapeau). Le service ne charge alors plus le compte, mais les fichiers restent et OpenTV reste autorisé chez X.
Pour oublier le compte : « Déconnecter le compte X » sur la télé (fichier supprimé, puis révocation demandée à X).
Sans la télé : arrêter d'abord `opentv.service`. Sinon il garde en mémoire les jetons déjà chargés, peut encore les
utiliser et réécrire le fichier lors d'un rafraîchissement. Supprimer ensuite
`/var/lib/opentv/x-account/x-oauth-tokens.json`, relancer le service, puis révoquer OpenTV dans x.com › Paramètres ›
Applications connectées.

Désinstallation : `uninstall.sh` ne contacte jamais X et ne révoque rien. Sans `--purge`, `/etc/opentv/x-account/`
(configuration, secret client, certificat) et `/var/lib/opentv/x-account/` (jetons OAuth, budget, compteur) sont
**conservés**, inactifs. Avec `--purge`, ils sont supprimés avec `/etc/opentv` et `/var/lib/opentv`. L'autorisation
reste pourtant valide chez X tant qu'elle n'est pas révoquée. Pour la retirer : « Déconnecter le compte X » **avant**
de désinstaller, ou x.com › Paramètres › Applications connectées.

## Contrats

**Page ↔ service** (`opentv_pi/xaccount.py`) :

- `GET /api/x/account` → `{ok, mode:"compte", configured, reason?, account?:{state, reason?, authorizeUrl?,
  expiresIn?, scopes?, offline?}, api?:{enabled, reason, limit, used, remaining}, feed?:"following"}`
- `POST /api/x/account/connect|cancel|disconnect` (corps `{}`) → vue ci-dessus (+ `remoteRevoked` à la
  déconnexion) · `409 already_connected|busy` · `503 callback_unavailable|not_configured`
- `GET /api/x/feed` → `{posts, capabilities}` · `401 auth` · `403 api_disabled|forbidden` · `429 budget_exhausted` ·
  `402 credits` · `503 rate_limited|not_configured` · `502 upstream`
- `GET /api/x/status`, `POST /api/x/action` : inchangés (portes d'action du service avant tout appel).

**Service ↔ compte** : `xaccountlink.build(cfg, log)` (appelé par `App`) compose, sans les modifier,
`x_account.assembly.compose` (AccountManager + ApiBudget + XOfficialProvider sur BudgetedTransport →
UrllibTransport) et `AccountGateway`, derrière `x_account.tv.TvAccount`. L'installation livre
`/opt/opentv/lib/x_account/`, `/opt/opentv/lib/x_official/` et `/opt/opentv/lib/xtv_gateway.py` (octets identiques
aux sources). Seule couture de test : le transport (le vrai `UrllibTransport`, résolution épinglée sur la boucle
locale). Aucune variable d'environnement ne permet d'en injecter un.

**Client web** : `createApp({…, menu})` accepte un menu d'hôte facultatif (en-tête « Compte X », aussi à côté de
« Réessayer »), flèches + OK. Sans `menu`, rien ne change (« X · Essai »).

## Vérifié au banc

`tests/test_x_account_link.py::TestXAccountLinkBrowser` : `install.sh --root`. Service lancé **depuis
l'arborescence installée**, avec vérification que tous les modules en viennent. Fabrique de production, vrai Chromium
1920×1080 depuis la tuile. Faux X TLS **strictement en boucle locale** (consentement fixture), téléphone simulé par
le vrai client TLS épinglé.

- QR décodé depuis la **capture plein écran** (OpenCV, sans recadrage) : URL officielle exacte, version 14,
  7 px/module, port ouvert pendant le QR seulement ; la télé n'a rien envoyé à X.
- Annuler → port fermé ; l'ancien QR mène à une connexion refusée, aucun échange de jeton.
- Nouveau QR (état différent) → téléphone → « OpenTV est relié » → la télé passe seule à « compte relié ». Zéro
  requête API (seul l'échange OAuth), jetons 0600, 2e connexion refusée (409). La commande installée
  `x-account status` voit le compte sans réseau.
- Budget écrit → ← OK Réessayer → fil réel (2 requêtes : `users/me` + fil). Les vidéos `video.twimg.com` sont servies
  par un clip local intercepté. J'aime/Signet barrés, aucune mutation.
- ↑ → OK → → OK → (confirmation, Annuler au focus) → OK : une seule déconnexion, jetons effacés, 2 révocations,
  → OK → `/tv`.
- Aucun jeton, code, verifier ni secret client dans les requêtes, les réponses `/api/x/*` et les textes du
  navigateur, ni dans le journal ou le stderr du service. Aucune connexion hors boucle locale (service et navigateur).

`tests/test_x_account_link.py` (sans navigateur) couvre aussi le refus de configuration (journalisé par type
seulement), le consentement refusé, les refus de X (402, `usage-capped`, 429, 403, 500 ; une seule requête,
aucune reprise), la liste fermée de la vue, les portes POST et la commande `x-account`.

Mode `tailscale_ipv4` (`tests/test_x_account_link.py::TestTailscaleFactory`, et `TestTailscaleFactoryNetwork` dans
un conteneur Linux `--network none` qui attribue des IPv4 **fictives** 100.64.0.10/.20/.30 à `lo` ; ailleurs cette
classe est sautée avant toute connexion) : la vraie fabrique lie le listener au couple exact ; configuration
partielle, inconnue ou hybride ⇒ `config_refused` (type seulement, aucune adresse journalisée) ; adresse non
attribuée ⇒ `callback_unavailable`, rien envoyé ; sur le tailnet fictif, seule la source exacte obtient le
ServerHello et relie le compte (autre appareil, la Pi, boucle locale : connexion fermée sans octet, aucun échange de
jeton), Host et chemin exacts, port refermé après usage. Banc du compte : `apps/x-tv/account/tests/test_callback_tailscale.py`.

Non vérifié : vrai serveur et vrai consentement X, acceptation de la `redirect_uri` par X, résolution DNS LAN et
certificat sur le téléphone d'Alex, vrai tailnet (adresses réelles, règles d'accès, `--shields-up`, résolution du nom
vers l'IPv4 Tailscale sur l'iPhone), coût réel, télécommande Samsung physique, Chromium de la Pi, sortie HDMI.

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
| menu « Compte X » | refermé, aucun choix | OpenTV |
| QR en cours | **Annuler** : demande invalidée, retour HTTPS refermé, écran « Connecter » | OpenTV (QR annulé d'abord) |
| « Déconnecter le compte X ? » | **Annuler** : rien validé, retour au fil (relu) | OpenTV |
| échange OAuth en cours, opération de compte en vol | accusé `busy`, rien fait | OpenTV |
| « Connecter », relié sans budget, non configuré, erreur, démarrage | OpenTV (jamais « Connecter ») | OpenTV |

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

Témoin négatif : `ui/x-account/remote.mjs` retiré de l'installation, le client marche encore et un **KEY_EXIT 174**
depuis le détail n'est accusé par aucune page → filet après `ACK_S` (mesuré ≈ 3,1–3,3 s) → `/tv`
(`TestXAccountTileBrowser`). Sans accusé, un QR en cours est annulé par le service 15 s après la dernière
interrogation de la page (port refermé).

Intégration (`tests/test_x_account_combined.py::TestXAccountCombinedBrowser`, fichiers installés, fabrique de
production, faux X TLS loopback, vraie aide, octets 174) : Connecter → QR → 174 = Annuler (port refermé, ancien QR
mort, même document) → 174 sur « Connecter » = OpenTV sans aucune demande → tuile → QR décodé de la capture →
consentement simulé chez le faux X → relié, budget à zéro (0 requête API) → budget → fil → détail → 174 = même post,
même `<video>` revenu dans sa carte, même document, fil **non** redemandé → menu Compte X → 174 = refermé → Déconnecter
→ confirmation → 174 = Annuler (jetons intacts, aucune révocation) → fil → appui tenu = OpenTV. Bilan : un seul échange
de code, aucune écriture vers X, aucune relance du kiosque, un seul jeton Retour par document (pas de 2e démarrage au
remontage du fil). Témoins négatifs (copie jetable, témoin non muté qui passe) : 4 mutants navigateur font échouer ce banc — Retour
sur le QR sans effet, Retour sur la confirmation qui valide, type d'écran de compte non transmis (QR -> sortie),
Retour du détail qui redemande le fil ; 6 mutants du module en plus au harnais Node (QR/confirmation -> sortie,
tout écran de compte -> pas, `busy` ignoré ou exécuté, menu traité comme le fil).

Limites : visibilité masquée **simulée** dans la page (Chromium headless garde tout onglet « visible ») ; attentes
abandonnées d'un document fermé occupent le service jusqu'à 8 s (au-delà de 2 : `429`, la page réessaie après 1 s ;
un appui dans cet intervalle passe par le filet) ; clé TV tournée (service relancé) : plus d'attente, filet seul.

Non vérifié : télécommande Samsung physique (Retour court compris : banc seulement), son audible sur la TV et sortie HDMI, passage à « Regarder » après ce
client sur la Pi, vrai compte, persistance côté X, médias `video.twimg.com` réels.

## Tests

```sh
cd scripts/pi4
python3 -m unittest -v tests.test_x_account tests.test_x_account_link tests.test_x_account_remote   # sans navigateur
PATH=~/.hermes/node/bin:$PATH OPENTV_TEST_PLAYWRIGHT=…/playwright-core OPENTV_TEST_CHROME_FULL=…/chrome \
  python3 -m unittest -v tests.test_x_account.TestXAccountTileBrowser tests.test_x_account_link.TestXAccountLinkBrowser \
  tests.test_x_account_remote.TestXAccountRemoteBrowser tests.test_x_account_combined   # sous le verrou Chromium partagé
```

Le banc navigateur exige `node`, `ffmpeg`, `openssl`, `cv2` (décodage du QR) et un Chromium complet. Les captures
vont dans `OPENTV_TEST_SHOT_DIR` (refusé dans le dépôt).
