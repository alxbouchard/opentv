# Serveur de dev du client X TV (`apps/x-tv/server/`)

Python **stdlib** uniquement. Écoute **seulement en boucle locale** (IP littérale `127.0.0.1` ou `::1` ; `0.0.0.0`,
`::`, `localhost` ou une IP du réseau local sont refusés au démarrage). Sert le client `../web/` **sans le modifier**
et les deux routes que ce client appelle.

## Lancer le build hors compte (défaut, seul mode en ligne de commande)

```sh
python3 -I apps/x-tv/server/devserver.py            # http://127.0.0.1:8790/
python3 -I apps/x-tv/server/devserver.py --port 0   # port libre
```

- `http://127.0.0.1:8790/` : mode **compte** ; sans compte, `GET /api/x/feed` répond **401** `{"error":"no_account"}`
  et le client affiche son erreur d’authentification, **jamais un faux fil**.
- `http://127.0.0.1:8790/?mode=demo` : démo du client (publications fictives en mémoire, bandeau DÉMO).
- Aucune option de compte, de jeton ou de transport : le serveur n’instancie jamais `UrllibTransport`, ne lit ni
  variable d’environnement ni fichier de secrets, et n’envoie **aucune requête sortante** (donc aucune facturation
  X API). Brancher le vrai compte exigera un composant OAuth autorisé, hors de ce lot, et le consentement d’Alex.

Le journal (stderr) contient seulement `MÉTHODE route statut` pour les routes connues (`<autre>` sinon) : ni requête,
ni en-tête, ni corps, ni ID de publication, ni jeton.

## Routes

| Route | Réponse |
|---|---|
| `GET /api/x/feed` | `200 {"posts":[…], "capabilities":{"like":bool,"bookmark":bool}}` ; `401` sans compte / jeton absent ou révoqué ; `403` scope ; `429` garde de facturation (1 lecture / 5 s) ; `502/503` panne — jamais de `posts` hors `200` |
| `POST /api/x/action` | JSON `{"postId","kind","desired"}` → `200 {"status":"confirmed","value":bool}` ou `{"status":"accepted"|"denied"|"unknown"}` |

Chaîne : HTTP → gardes → `AccountGateway` (`../gateway.py`, inchangé) → `XOfficialProvider`
(`../provider/x_official`, inchangé) → transport injecté. `posts` est la sortie exacte de `provider.feed()` via
`gateway.feed()`. `capabilities[k]` = `provider.capabilities()[k + "_write"]["enabled"]` (sans réseau).

- **Capacité absente** (`false`) : `denied` sans appeler ni le gateway ni l’adaptateur (zéro mutation). Une action
  exige la capacité **annoncée au dernier fil servi ET encore présente**. Par défaut `ProviderConfig` désactive toute
  écriture (J’aime retiré du self-serve, Enregistrer non consenti).
- **Rejeu** : le gateway passe l’état à inconnu dès l’envoi ; une 2e requête identique (double OK, réponse perdue,
  renvoi) est `denied` jusqu’à **actualisation** du fil, qui relit l’état côté compte. HTTP/1.0 + `Connection: close`
  (pas de renvoi automatique sur socket réutilisé).
- `confirmed` n’est relayé que si l’adaptateur l’a obtenu par **lecture indépendante** ; ce n’est **pas** une preuve
  de persistance vue par un autre client X réel.

## Gardes HTTP

- Liste **positive** de 8 fichiers de `web/` (`index.html`, `main.mjs`, `app.mjs`, `model.mjs`, `nav.mjs`,
  `data.mjs`, `media.mjs`, `styles.css`), ouverts `O_NOFOLLOW`, fichiers réguliers ≤ 1 Mio.
  Tout le reste — `web/test/`, `provider/`, `media-tests/`, `audio/`, `.git`, sources Python — répond 404.
- `Host` exact (`127.0.0.1:PORT`, `localhost:PORT`) sur **toutes** les routes (anti-DNS-rebinding) → 421 sinon.
- API : requête sans chaîne `?` ; `Sec-Fetch-Site` absent ou `same-origin` ; `Sec-Fetch-Dest` absent ou `empty`.
- POST : `Origin` **obligatoire** et égal à `http://` + `Host` ; `Content-Type: application/json` (pas de type de
  formulaire « simple ») ; `Content-Length` unique ≤ 1024 o, pas de `Transfer-Encoding` ; JSON strict UTF-8 (clé
  dupliquée, `NaN`/`Infinity` → 400). Aucun en-tête CORS, `OPTIONS` → 405.
- Limites : ≤ 48 en-têtes, cible ≤ 2048 car., 8 requêtes simultanées (503 au-delà), délai socket 10 s,
  20 actions/min, 1 lecture du fil / 5 s. En-têtes `nosniff`, CSP (`frame-ancestors 'none'`), CORP/COOP
  `same-origin`, `no-store`.

## Tests

```sh
cd apps/x-tv/server && python3 -I -m unittest discover -s . -t .      # 41 tests hermétiques
python3 -I apps/x-tv/server/run_mutants.py                           # 27 mutants des gardes, tous tués
PLAYWRIGHT=/chemin/node_modules/playwright python3 -I apps/x-tv/server/browser_check.py   # vrai Chromium
```

Les tests traversent HTTP → gardes → `AccountGateway` → `XOfficialProvider` réel → `FakeX`
(`../provider/tests/fake_x.py`, faux serveur X en mémoire) avec un ID synthétique au format réel
(`1900000000000000001`). Toute connexion hors boucle locale fait échouer la suite. `browser_check.py` charge le
client assemblé dans Chromium, navigue par flèches, vérifie que J’aime fermé n’envoie rien et qu’OK maintenu sur
Signet envoie une seule mutation pour la bonne publication. La page est rouverte et relit l’état du serveur fictif.

**Limites** : faux serveur X uniquement — ni accès au compte réel, ni coût réel, ni nom de paramètre de champs
validé en production, ni persistance observée sur un autre client X, ni télécommande physique. Le client web
et le serveur exigent tous deux une capacité explicitement activée. La garde
Origin suppose un navigateur conforme (un processus local arbitraire peut forger ces en-têtes : la boucle locale
n’est pas une frontière contre un logiciel déjà présent sur la machine).
