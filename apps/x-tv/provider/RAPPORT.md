# Rapport — X API officielle pour le fil et J'aime / Enregistrer d'OpenTV

Date de vérification : **2026-12-02**. Sources : documentation publique officielle `docs.x.com` (pages `.md` et
`openapi.json`, version OpenAPI **2.175**) et annonce officielle du forum X Developers. Aucun appel à `api.x.com`,
aucune session X, aucun compte, aucun secret, aucun appareil : tout le comportement est validé sur un faux transport.

## 1. Verdict

| Besoin | Possible par l'API officielle ? | Dans l'adaptateur |
|---|---|---|
| Fil des comptes suivis | **Oui** — `GET /2/users/{id}/timelines/reverse_chronological`, contexte utilisateur, scopes `tweet.read users.read` | activé (si jeton) |
| Fil « Pour toi » | **Non** — aucun endpoint algorithmique ; la timeline maison « exclut le classement algorithmique » | désactivé |
| Vidéo d'un post | **Oui** — `expansions=attachments.media_keys`, `media.fields=variants` (`content_type`, `bit_rate`, `url`) | MP4 https `video.twimg.com` |
| Lire l'état J'aime | **Oui, indirectement** — liste `GET /2/users/{id}/liked_tweets` (pas de champ « aimé par moi » sur un post) | tri-état |
| Lire l'état Enregistrer | **Oui, indirectement** — liste `GET /2/users/{id}/bookmarks` | tri-état |
| Aimer / retirer J'aime | **Non en self-serve** depuis le **20 avril 2026** (Enterprise seulement) | **désactivé** |
| Enregistrer / retirer | **Oui** — `POST /2/users/{id}/bookmarks`, `DELETE /2/users/{id}/bookmarks/{tweet_id}`, scope `bookmark.write` | désactivé tant qu'Alex n'y consent pas |

Conséquence produit : avec l'accès self-serve, OpenTV peut **afficher** l'état J'aime mais **pas** le modifier par
l'API ; Enregistrer peut être lu et modifié. Le J'aime reste possible seulement par le vrai x.com dans Chromium
(geste natif d'Alex, extension actuelle inchangée).

## 2. Faits sourcés

### Endpoints, scopes OAuth 2.0 (PKCE, utilisateur) et limites

| Endpoint | Scopes (OpenAPI 2.175) | Limite par utilisateur (rate-limits) |
|---|---|---|
| `GET /2/users/me` | `tweet.read users.read` | 75/15 min |
| `GET /2/users/{id}/timelines/reverse_chronological` | `tweet.read users.read` | 180/15 min ; `max_results` 1..100 |
| `GET /2/users/{id}/liked_tweets` | `like.read tweet.read users.read` | 75/15 min ; `max_results` 5..100 |
| `GET /2/users/{id}/bookmarks` | `bookmark.read tweet.read users.read` | 180/15 min ; `max_results` 1..100 |
| `POST /2/users/{id}/likes` · `DELETE …/likes/{tweet_id}` | `like.write tweet.read users.read` | 50/15 min, 1 000/24 h — **retiré du self-serve** |
| `POST /2/users/{id}/bookmarks` · `DELETE …/bookmarks/{tweet_id}` | `bookmark.write tweet.read users.read` | 50/15 min |

- Réponses de mutation : `{"data":{"liked":bool}}` / `{"data":{"bookmarked":bool}}` (schémas
  `LikePostResponseData`, `CreateUsersBookmarkResponse`, `DeleteUsersBookmarkResponseData`).
- L'`{id}` des bookmarks est « l'ID numérique de l'utilisateur authentifié, pas `me` : l'`id` de `GET /2/users/me` ».
- OAuth 2.0 : jeton d'accès valable **2 heures** sans `offline.access` ; `offline.access` fournit un refresh token ;
  le code d'autorisation expire en **30 s**. Grants : authorization code + PKCE, refresh token (pas de device code).
- Timeline : « posts des comptes suivis », « exclut le classement algorithmique ». Profondeur : la page d'intro dit
  « 3 200 posts les plus récents (ou 7 jours) », le changelog dit « 7 derniers jours et les 800 plus récents » —
  divergence documentaire, sans effet sur le contrat.
- Erreurs : Problem JSON (`type` …/`client-forbidden`, `usage-capped`, `rate-limit-exceeded`,
  `resource-not-found`…) ; `429` avec `retry-after` (changelog du 1er déc. 2026). La doc recommande le *backoff* :
  l'adaptateur **ne rejoue pas** (exigence OpenTV), il expose `retryAfter`.

### Retrait des écritures J'aime (self-serve)

- Changelog, 16 avr. 2026 : « Following, Likes, and Quote-Posts via the API have been removed from all self-serve
  tiers. »
- Annonce officielle (devcommunity.x.com/t/…/263025), effective le **20 avril 2026** : « Following, Likes, and
  Quote-Posts via API Writes will be removed for all self-serve tiers. This affects … `POST /2/users/{id}/likes`
  (and DELETE for unlike) ».
- Les pages de référence et de limites listent encore ces endpoints : la doc de référence n'est donc **pas** une
  preuve d'accès ; l'annonce datée prime. Avant cela (2025), les J'aime avaient déjà été retirés du palier Free.

### Coûts (pay-per-usage, crédits prépayés ; « prix sujets à changement », taux réels dans la console)

| Ressource | Prix publié |
|---|---|
| Posts: Read | 0,005 $ par post renvoyé |
| User: Read | 0,010 $ par utilisateur renvoyé |
| Like: Read | 0,001 $ par ressource |
| **Owned Reads** (`liked_tweets`, `bookmarks`, … quand `{id}` = l'utilisateur authentifié **et** propriétaire de l'app) | 0,001 $ par ressource |
| Bookmark (écriture) | 0,005 $ par requête |
| Interaction: Delete | 0,010 $ par requête |

- Déduplication par ressource sur la journée UTC (« garantie souple »). Requêtes en échec non facturées. Plafond de
  3 M posts lus/mois. Plafond de dépense configurable dans la console ; solde ≤ 0 => requêtes bloquées.
- Crédits gratuits : 20 $ à l'enregistrement d'une première carte + achat, et jusqu'à 50 $ sur la première
  recharge auto ; expirent après 3 mois.

Estimation **non vérifiée** pour un `feed()` avec les défauts (20 posts, 1 page de 100 par état) : 20 × 0,005 = 0,10 $
de posts ; jusqu'à 2 × 100 × 0,001 = 0,20 $ d'état si les Owned Reads s'appliquent (sinon possiblement 0,005 $/post,
soit jusqu'à 1,00 $) ; facturation des auteurs étendus (`includes.users`) non documentée (jusqu'à 20 × 0,01 $) ;
`/users/me` 0,01 $. Répéter le même fil dans la journée UTC devrait être dédupliqué. **Ne pas présumer** : mesurer au
premier appel consenti avec un plafond de dépense.

### Conditions (Developer Guidelines)

- J'aime : doit être **directement initié** par l'utilisateur (le bouton d'Alex est conforme ; auto-like interdit).
  Enregistrer : autorisé, y compris automatisé.
- Affichage : attribution, contenu non altéré, pas d'iframe ; supprimer le contenu X sous 24 h sur demande ou s'il
  est supprimé sur X. L'adaptateur ne stocke rien (identité et IDs vus : mémoire seulement).
- Automatisation hors API (scraping, automation de navigateur) : suspension permanente.

## 3. Points non démontrés (exigent consentement et/ou dépense)

1. **Accès** : compte développeur X d'Alex, app dans console.x.com, acceptation du Developer Agreement, achat de
   crédits ou carte enregistrée, plafond de dépense. Rien n'est supposé ici.
2. **Autorisation OAuth 2.0 PKCE** d'Alex sur l'écran de consentement X : scopes `tweet.read users.read like.read
   bookmark.read` (+ `bookmark.write` si Enregistrer est voulu, `offline.access` pour éviter une reconnexion toutes
   les 2 h). Stockage et rafraîchissement du jeton : futur composant autorisé, hors de ce module.
3. **Nom du paramètre de champs** : guides et changelog utilisent `tweet.fields` ; l'OpenAPI 2.175 et le SDK XDK
   utilisent `post.fields`. Défaut `tweet.fields`, bascule `fields_param="post.fields"`. Un rejet donne une erreur
   bruyante, jamais un fil faux.
4. **Coût réel** d'un `feed()` (Owned Reads applicables ? `includes.users` facturés ?) : lire la console après un
   premier appel.
5. **Ordre** des listes `liked_tweets` / `bookmarks` (plus récent d'abord ?) : non documenté. Si le post n'est pas
   dans la fenêtre lue, le résultat reste `accepted`/`null`, jamais un faux `confirmed`/`false`.
6. **Persistance inter-clients** : `confirmed` = l'API relit l'état sur le compte. La preuve « même compte, autre
   client » reste qu'Alex voie l'état sur son téléphone **sans toucher le bouton**.
7. **J'aime en écriture** : exigerait un accès Enterprise (prix non publié, contact commercial) — hors self-serve.
8. Lecture de la vidéo `video.twimg.com` sur le Pi (réseau, politique Chromium/lecteur) : hors de ce module.

## 4. Validation locale (faux transport)

- `python3 -I -m unittest discover -s tests -t .` : **43 tests OK** (Python 3.13.12, macOS) — identité par
  `/users/me` et changement de jeton, forme du fil, tri-état exact/inconnu, vidéo (MP4 https `video.twimg.com`,
  m3u8/http/hôte étranger rejetés), « Pour toi » désactivé sans requête, erreurs du fil sans liste vide inventée,
  J'aime désactivé sans requête, Enregistrer : une mutation + lecture indépendante, réouverture et « autre client »
  sur le même état serveur, cohérence à terme (`accepted`/`unknown`), coupure après application (`unknown`, aucune
  nouvelle tentative), 5xx/3xx/réponse illisible ou contradictoire (`unknown`), 4xx (`denied`, `retryAfter`),
  scopes manquants, entrées invalides et post étranger au fil, réentrance et threads (`busy`, une seule mutation),
  jeton absent des repr/erreurs, aucun accès environnement/fichier/cookie/endpoint privé dans le paquet, transport
  urllib (hôte, port, schéma, redirection, proxy d'environnement).
- `python3 -I tools/run_mutants.py "$PWD"` : **17/17 mutants tués** (garde post-du-fil, confirmation sans lecture,
  rejeu après coupure, garde J'aime, `false` sur fenêtre partielle, cache d'identité inter-jetons, vidéo http,
  liste vide sur erreur, réponse contradictoire, 5xx traité comme refus, verrou bloquant, fenêtre réputée complète,
  proxy d'environnement, contrôle d'hôte, redirection suivie, masquage du jeton).

## 5. Empreintes SHA-256 des sources lues le 2026-12-02

| Source (https://docs.x.com/…) | SHA-256 |
|---|---|
| `openapi.json` (2.175) | `03a0254bff44db789412d12e951db28bdde8c220c2145c3e1a66996136cd9468` |
| `x-api/getting-started/pricing.md` | `448f8dd45736efa5f0f5dca4af2da9bfaaa94adb2a53001989590cdf010e7d29` |
| `changelog.md` | `0aed26879b550fbc559509571d0e95a7797825fb34e63a52738be86e73334659` |
| `x-api/fundamentals/rate-limits.md` | `bfd566806724cc1c5d199128534d81b035786b25a864086958cd5d637f610e71` |
| `x-api/posts/timelines/introduction.md` | `1e8096d7fff3d52f85b2c7a24a5c7b92cf9f176718cb39c783df1a0fc0836403` |
| `x-api/users/get-timeline.md` | `55d063568ee6dde29ba7db3f4c92a0db6d22c68ff73ca1a27014473926dd1005` |
| `x-api/users/like-post.md` | `1109335d3bafd966b719b8b667665763b7f3297c02d28564ad994361ecb4ea0b` |
| `x-api/users/create-bookmark.md` | `bf3e842d02eb49bbd7018e3def5ae2c30858e76951a33d9e0f2699fc485abac6` |
| `x-api/users/delete-bookmark.md` | `ef58e0e1be238aeec1c7e60bd263d984c4c56d6b5d4bfa10f9a2076fac42e81d` |
| `x-api/users/get-bookmarks.md` | `d0aa07ab44465bb384b3400b52ca30163bcce0da8eada2e5c3c1c5969b75b46f` |
| `x-api/users/get-liked-posts.md` | `9280fc29cfb026fa7f45e93216c85efa4a3ea992c4fc53569dd7f7f3701da9d9` |
| `x-api/users/get-my-user.md` | `120b7e8488d536e74383ba68c498a3d9d6b6cd4dcbe1afb556763a34d902b762` |
| `fundamentals/authentication/oauth-2-0/authorization-code.md` | `b8c090e58e074e070830081acc2a3e152a777ac43196f2287c74c7c4e933152a` |
| `developer-guidelines.md` | `2f8782aa5cc162ac3b18cfea09db6ea77f840bfac466c04bc9bbf2893dec72a6` |
| `x-api/fundamentals/post-cap.md` | `545a2537cb092290585a38609270878aac6090e8c0a45fbcc33eb9d67148325a` |
| `x-api/fundamentals/consistency.md` | `f83d0d5ba3d577fb983712a44d5e0b869ea6e03017c912b1a3862386eaa56179` |
| `x-api/fundamentals/response-codes-and-errors.md` | `0f08ee436a2de84a975a12500ab367f51e1496eb1213d3891762754fe4b5b67e` |

Annonce du 20 avril 2026 lue dans un navigateur sans session :
`https://devcommunity.x.com/t/x-api-pricing-update-owned-reads-now-0-001-other-changes-effective-april-20-2026/263025`.
