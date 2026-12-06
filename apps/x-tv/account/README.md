# Compte X d’OpenTV — OAuth officiel délégué au téléphone (`apps/x-tv/account/`)

Python **stdlib** uniquement. Relie le client X TV à **un** compte X par le seul chemin supporté par X :
**OAuth 2.0 Authorization Code + PKCE (S256)**. La télé n’a pas besoin de clavier : elle affiche un QR, le téléphone
ouvre la page de consentement **officielle** de X et y répond. Les jetons restent côté serveur. La lecture du fil
« Abonnements » passe ensuite par le transport HTTPS officiel (`UrllibTransport`, `https://api.x.com` seulement).
**Aucune consommation de l’API** n’a lieu sans une autorisation écrite du propriétaire, avec un plafond quotidien.

Sources (docs.x.com, lues le 2026-12-03) : `fundamentals/authentication/oauth-2-0/authorization-code.md`,
`…/oauth-2-0/user-access-token.md`, `fundamentals/developer-apps.md` (Callback URLs), `x-api/getting-started/pricing.md`.

| Fait documenté par X | Conséquence ici |
|---|---|
| Grants : authorization code + PKCE, refresh token (+ échange OAuth 1.0a) ; **aucun device code** | QR → consentement sur le téléphone → redirection. Pas de code à saisir. |
| `redirect_uri` en **correspondance exacte** (barre oblique finale comprise), ≤ 10 par app | Une seule URL, comparée exactement par X **et** par le listener (Host et chemin exacts). |
| `https://` en production ; `http://127.0.0.1` seulement pour du dev local | Le `127.0.0.1` de la télé est injoignable depuis le téléphone, et le HTTP sur le LAN est exclu : **HTTPS obligatoire**, nom DNS obligatoire. IP privée ou nom `.local` non supposés acceptés : refusés. |
| Code d’autorisation valable **30 s** | Échange immédiat dans le callback, une seule tentative. |
| Jeton d’accès 2 h ; `offline.access` ⇒ refresh token | `offline.access` demandé par défaut (sinon un QR toutes les 2 h) ; désactivable. |
| Client confidentiel (Web App) : en-tête `Basic` ; client public (Native App) : `client_id` dans le corps | Les deux sont pris en charge ; secret lu dans un fichier 0600 hors dépôt. |
| Révocation `POST /2/oauth2/revoke` ; l’utilisateur peut aussi révoquer dans `x.com/settings/connected_apps` | « Déconnecter » supprime d’abord le fichier local, puis révoque ; la copie en mémoire n’est gardée que pour la révocation, puis abandonnée (ramasse-miettes, aucun effacement prouvé). |

## Parcours

1. La télé appelle `POST /api/x/account/connect`, affiche `authorizeUrl` en QR.
2. Le téléphone scanne le QR et ouvre `https://x.com/i/oauth2/authorize?…`. L’utilisateur se connecte sur **son téléphone**
   s’il le faut, puis accepte ou refuse les scopes affichés. Ces gestes se font sur la page officielle de X.
3. X redirige le téléphone vers `https://<nom>/<chemin>?state=…&code=…` (la `redirect_uri` exacte). Le listener HTTPS
   d’OpenTV (ouvert **seulement** pendant la demande) vérifie l’hôte, le chemin, la requête et `state`, échange le code
   avec le `code_verifier` (jamais sorti du serveur), enregistre les jetons, puis se referme.
4. La télé interroge `GET /api/x/account` jusqu’à `connected`, puis lit `GET /api/x/feed` **si** le propriétaire a autorisé
   la consommation de l’API.

```
télé (127.0.0.1) ─HTTP loopback─▶ host.py (gardes devserver) ─▶ AccountGateway ─▶ XOfficialProvider
                                                                 ─▶ BudgetedTransport ─▶ UrllibTransport ─HTTPS─▶ api.x.com
téléphone ─HTTPS─▶ x.com/i/oauth2/authorize ─302─▶ https://<nom>/<chemin> (CallbackListener, TLS, LAN)
                                                   ─▶ AccountManager ─▶ OAuthTransport ─HTTPS─▶ api.x.com/2/oauth2/token
```

## Contrat d’intégration (client web, même origine)

Toutes les routes passent par les gardes de `../server/devserver.py` (boucle locale seulement, `Host` exact,
`Origin` obligatoire et identique pour les POST, `Sec-Fetch-*`, pas de `?`). Corps des POST : exactement `{}` en
`application/json` (≤ 64 o).

| Route | Réponse |
|---|---|
| `GET /api/x/account` | `200 {"account": A, "feed": "following", "api": {"enabled", "reason", "limit", "used", "remaining"}}` |
| `POST /api/x/account/connect` | `200 {"state":"pending","authorizeUrl","expiresIn"}` · `409 {"error":"already_connected"\|"busy"}` · `503 {"error":"callback_unavailable"}` |
| `POST /api/x/account/cancel` | `200 {"account": A}` |
| `POST /api/x/account/disconnect` | `200 {"state":"disconnected","remoteRevoked": true\|false\|null}` |
| `GET /api/x/feed` | comme devserver, plus : `401 no_account` (pas de compte, refresh refusé) · `403 api_disabled` (aucune requête envoyée) · `429 api_budget_exhausted` |
| `POST /api/x/action` | comme devserver ; `{"status":"denied"}` **sans requête** si l’API n’est pas autorisée ou s’il reste moins de 2 requêtes au budget (mutation + relecture) |

`A` (jamais de jeton, de code ni de `code_verifier`) :

- `{"state":"disconnected","reason": null|"cancelled"|"expired"|"denied"|"failed"|"insufficient_scope"|"reconnect_required"|"disconnected"}`
- `{"state":"pending","authorizeUrl","expiresIn","scopes"}` : afficher `authorizeUrl` en QR **tel quel** (il contient
  `state` et le défi S256 ; aucun secret) et le compte à rebours. Interroger toutes les 2 s environ ; ce sondage referme
  aussi le listener à l’expiration.
- `{"state":"exchanging"}` · `{"state":"connected","scopes":[…],"offline": bool}`

À l’écran : indiquer « Scannez avec votre téléphone ». Ne jamais proposer de saisir un identifiant, un mot de passe ou
un code sur la télé. Après `connected`, `403 api_disabled` signifie : compte relié mais lecture non autorisée par le
propriétaire. L’interface ne doit pas afficher de faux fil dans ce cas.

### API Python

```python
from x_account import OAuthSettings, minimal_scopes
from x_account.callback import CallbackListener, server_tls_context
from host import compose, build_account_host
ctx = compose(settings, state_dir=…, api_transport=UrllibTransport(), oauth_transport=UrllibTransport(),
              listener=CallbackListener(bind_ip, port, lambda: server_tls_context(cert, key), settings))
srv = build_account_host(ctx, host="127.0.0.1", port=8790)
```

`compose`, `HostContext`, `provider_config_for` et `load_owner_config` vivent dans `x_account/assembly.py` (sans
serveur HTTP) ; `host.py` les réexporte.

**Service OpenTV Pi** (tuile X en mode compte) : `x_account/tv.py` (`TvAccount`) réunit cette composition et
`AccountGateway` derrière l'interface du service TV : `status`, `capabilities`, `feed` (`FeedRefused` : `no_account`,
`api_disabled`, `budget_exhausted`, `credits`, `rate_limited`, `forbidden`, `upstream`), `set_action`, `view`,
`connect`, `cancel`, `disconnect` et `close`. Le service l'instancie par `scripts/pi4/opentv_pi/xaccountlink.py` avec
les mêmes fichiers de propriétaire. Parcours télé, prérequis et banc : `scripts/pi4/X-ACCOUNT.md`.

- `AccountManager.token_source()` : mémoire seulement, **aucun réseau** (respecte `XOfficialProvider.capabilities()`).
- `AccountManager.ensure_fresh()` : seul point de refresh, une tentative au plus par 30 s ; `invalid_grant` ⇒ fichier
  effacé, `reconnect_required`.
- `provider_config_for(scopes)` : lectures d’état seulement si `like.read`/`bookmark.read` ont été demandés, écriture
  Enregistrer seulement avec `bookmark.write` ; J’aime en écriture jamais (retiré du self-serve, voir `../provider/RAPPORT.md`).

## Protections

- **PKCE** : `state` et `code_verifier` de 256 bits (`secrets`), défi `S256` uniquement, une demande à la fois (une
  nouvelle invalide l’ancienne). Délai de 600 s par défaut, réglable de 60 à 900 s.
- **Usage unique** : le premier callback avec le bon `state` consomme la demande quel qu’en soit le résultat ; quatre
  callbacks simultanés ⇒ un seul échange. Un `state` faux ne consomme rien (400). Comparaison en temps constant.
- **Callback** : TLS ≥ 1.2 obligatoire (aucune réponse HTTP en clair). Écoute sur une IP privée précise (jamais
  `0.0.0.0`/`::`/IP publique). Accepte seulement une source privée ou locale, `GET`, l’en-tête `Host` exact
  (port inclus s’il n’est pas 443) et le chemin exact sans normalisation. Les clés autorisées sont uniques et bornées :
  `state`, `code`, `error`, `error_description`, `error_uri`. Limites : 30 req/min, 5 s par socket. Réponses fixes
  sans écho, avec `no-store`, `no-referrer` et CSP `default-src 'none'`. Aucune journalisation de l’URL.
- **Jetons** : `x-oauth-tokens.json` 0600 dans `state_dir` 0700 appartenant au processus, **hors de tout dépôt Git**
  (refus au démarrage), écriture atomique `O_EXCL|O_NOFOLLOW` + fsync, lecture `O_NOFOLLOW` avec contrôle du
  propriétaire et du mode. Jamais renvoyés à la télé, jamais dans un `repr`, un journal ou une exception. Pas de
  chiffrement « maison » : la stdlib n’a pas d’AES et une clé sur le même disque ne protège pas du même utilisateur.
  La doc X recommande de chiffrer en base ; ici l’isolement par compte système dédié est la mesure retenue (voir
  prérequis 6).
- **Egress borné** : `OAuthTransport` = `POST /2/oauth2/token|revoke` seulement, jamais de `Bearer`. `BudgetedTransport`
  utilise une liste positive des 8 endpoints de l’adaptateur. Les deux reposent sur `UrllibTransport`
  (`https://api.x.com:443`, sans proxy d’environnement, sans redirection, corps ≤ 4 Mio). Par demande : 1 échange au plus
  (+ 2 révocations si les scopes sont insuffisants). Refresh : au plus 1 tentative par 30 s. Déconnexion : 2 révocations.
- **Budget API** : `x-api-budget.json` (0600, écrit par le propriétaire) relu **à chaque requête** ; absent, invalide,
  non privé ou `api_enabled` ≠ `true` ⇒ zéro requête. Le compteur `x-api-usage.json` est incrémenté et persisté
  **avant** l’envoi ; un compteur illisible entraîne un refus. Le plafond est un nombre de requêtes par jour UTC, pas
  un montant en dollars. Le plafond de dépense réel se règle dans la console X.

## Tests (réellement exercés sur la boucle locale)

```sh
cd apps/x-tv/account && python3 -I -m unittest discover -s tests -t .    # 37 tests, ~5 s
python3 -I apps/x-tv/account/tools/run_mutants.py                       # témoin + 31 mutants des gardes
```

Le banc (`tests/loopback.py`) génère une AC de test avec `openssl`, puis lance un **faux X en TLS** sur
`127.0.0.1` : `x.com/i/oauth2/authorize` avec un consentement **fixture**, `api.x.com/2/oauth2/token|revoke`, et les
routes v2 servies par le `FakeX` de l’adaptateur. Il lance aussi le vrai `CallbackListener` en TLS. Les noms
`api.x.com`, `x.com` et `tv.opentv.test` sont épinglés sur 127.0.0.1, sans DNS réel. Les certificats sont vérifiés
par nom et SNI. Le transport API/OAuth utilisé est le **vrai** `UrllibTransport` ; seule la résolution change. Toute
connexion hors boucle locale fait échouer la suite.

Cas exercés : URL d’autorisation exacte (S256, redirect exacte, scopes minimaux, nouvel état à chaque demande) ;
vecteur RFC 7636 ; parcours complet téléphone → callback → jetons 0600 → fil HTTPS ; client confidentiel (`Basic`) ;
4 callbacks simultanés ⇒ 1 échange. Refus : `state` faux non consommant ; rejeu ; chemin, casse, `/./`, `%2F` ;
`Host` sans port ou étranger ; clés dupliquées ou inconnues ; POST ; HTTP en clair ; certificat d’un autre nom ;
consentement refusé ; scopes accordés insuffisants (rien gardé, révocation) ; annulation. Expiration : TTL de la
demande (au callback et au sondage) ; code de plus de 30 s refusé par X ; refresh avec rotation ; `invalid_grant`
⇒ reconnexion ; refresh borné après panne 503 ; jeton sans `offline.access` expiré. Autres cas : déconnexion
(effacement puis révocation, X joignable ou non) ; redémarrage ; budget (absent, non privé, `false`, épuisé, persisté,
remise à zéro UTC, retrait immédiat) ; listes positives d’egress ; action Enregistrer confirmée par la chaîne HTTPS et
refusée sans requête faute de budget ; J’aime refusé ; gardes des routes télé ; port de callback occupé ; stockage
(dépôt, 0755, 0644, lien symbolique) ; chargeur de configuration ; prédicats réseau.
`tests/test_callback_tailscale.py` (mode `tailscale_ipv4`, IPv4 fictives) : couple exact et refus partiels/hybrides,
filtre de source avant la poignée TLS sur un vrai serveur en boucle locale, et chaîne complète QR → faux X → callback
depuis la seule source admise → échange PKCE → fermeture, exécutée seulement si 100.64.0.10/.20/.30 sont locales
(conteneur Linux `--network none`, adresses ajoutées à `lo`), sautée sinon avant toute connexion.

**Non prouvé ici** : comportement du vrai serveur X, du vrai consentement et du vrai compte ; coût réel ; acceptation
par X de la `redirect_uri` choisie ; résolution LAN du nom sur le téléphone (voir prérequis 3). Ce banc ne valide
pas non plus le refus d’une source publique réelle, car la boucle locale ne permet pas d’en simuler une : seul le
prédicat est testé.

## Prérequis propriétaire (indispensables, non simulables)

1. **Compte développeur X** d’Alex, une app dans `console.x.com`, Developer Agreement accepté, OAuth 2.0 activé ;
   type **Web App** (client confidentiel, recommandé) ou **Native App** (public). Récupérer le Client ID (+ secret).
2. **Callback URL** enregistrée dans l’app, **exactement** égale à `redirect_uri` (ex.
   `https://xtv.<domaine-d-alex>/x/oauth/callback`, ou avec `:8443` si le listener n’écoute pas sur 443).
3. **Nom DNS** sous un domaine d’Alex qui résout, **sur le Wi-Fi de la maison**, vers l’IP LAN de la machine hôte, plus
   un **certificat TLS publiquement reconnu** pour ce nom (ex. Let’s Encrypt par défi DNS-01 : aucun port ouvert sur
   Internet). À vérifier : le routeur ou le DNS ne doit pas bloquer une réponse publique pointant vers une IP privée
   (protection anti-rebinding). Sinon, il faut une surcharge DNS locale.
4. **Fichiers hors dépôt** : configuration `x-account.json` (0600), secret client (0600), clé TLS (0600), `state_dir`
   (0700), tous sous le compte système qui exécute `host.py`.
5. **Autorisation de consommation** : crédits ou carte dans la console X, **plafond de dépense** réglé dans la console,
   puis `state_dir/x-api-budget.json` (0600) `{"version":1,"api_enabled":true,"max_requests_per_utc_day":N}`.
   Sans ce fichier, aucune requête API ne part.
6. **Consentement** d’Alex sur son téléphone : scopes `tweet.read users.read offline.access`, avec `like.read`,
   `bookmark.read` et `bookmark.write` seulement s’il les active dans `features`. Pour l’hôte sur Pi, utiliser un
   compte système dédié sans shell : c’est la protection des jetons au repos.

Exemple de `x-account.json` (hors dépôt, 0600) :

```json
{"version": 1, "client_id": "…", "client_secret_file": "/etc/opentv/x/client-secret",
 "redirect_uri": "https://xtv.example.net:8443/x/oauth/callback",
 "callback_bind": "192.168.2.50", "callback_port": 8443,
 "tls_cert_file": "/etc/opentv/x/tls/fullchain.pem", "tls_key_file": "/etc/opentv/x/tls/privkey.pem",
 "state_dir": "/var/lib/opentv-x", "features": {"offline_access": true}}
```

Mode explicite optionnel `tailscale_ipv4` (téléphone sur le tailnet) : ajouter `"callback_mode": "tailscale_ipv4"`
et `"callback_peer_ipv4": "<IPv4 Tailscale du téléphone>"`, avec `"callback_bind": "<IPv4 Tailscale de l’hôte>"`.
Deux IPv4 littérales canoniques, distinctes, dans 100.64.0.0/10 (hors adresses de service de Tailscale) ; jamais un
nom, un CIDR, une liste ni une IPv6. Le listener écoute sur cette seule adresse et ferme, avant la poignée de main TLS,
toute connexion dont la source n’est pas exactement le téléphone (ni boucle locale, ni LAN). Clé seule, autre valeur
ou mélange (écoute LAN/boucle locale/IPv6) : refus de démarrer. Sans ces clés, le mode historique est inchangé ; son
filtre `source_allowed` refuse toujours 100.64.0.0/10. Même `redirect_uri`, `Host`, chemin, TLS et OAuth PKCE.

Lancer : `python3 -I apps/x-tv/account/host.py --config /etc/opentv/x/x-account.json`. Le serveur refuse de démarrer
si un fichier est mal protégé, dans un dépôt, ou si la configuration n’est pas exacte. Le CLI historique
`server/devserver.py` reste sans compte.
