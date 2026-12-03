# Adaptateur X API officielle — contrat intégrateur

Module Python stdlib `x_official/` : fil X d'un compte + état et actions **J'aime / Enregistrer**, uniquement par
l'**X API v2 officielle** (`https://api.x.com`). Aucun accès réseau par défaut, aucun secret lu par le module.
Sources, limites, coûts et points à valider : [`RAPPORT.md`](RAPPORT.md).

## État des capacités (docs publiques au 2026-12-02)

| Capacité | État par défaut | Pourquoi |
|---|---|---|
| Fil **Abonnements** (antichronologique) | activé si jeton | `GET /2/users/{id}/timelines/reverse_chronological` |
| Fil **Pour toi** | **désactivé** | aucun endpoint officiel « Pour toi » / algorithmique |
| `videoUrl` (MP4) | activé | `media.fields=variants`, MP4 https `video.twimg.com` au plus haut débit |
| Lecture état J'aime | activé si scope `like.read` | `GET /2/users/{id}/liked_tweets` |
| Lecture état Enregistrer | activé si scope `bookmark.read` | `GET /2/users/{id}/bookmarks` |
| **Écrire J'aime / retirer** | **désactivé** | retiré de toutes les offres self-serve le 20 avril 2026 (changelog + annonce X) ; réactivable seulement avec `like_write_entitled=True` (accès Enterprise déclaré) **et** `enable_like_write=True` |
| Écrire Enregistrer / retirer | **désactivé** tant que le propriétaire ne l'active pas | documenté et facturé (0,005 $/requête) ; jamais démontré sur le compte réel |

`provider.capabilities()` renvoie cet état (avec raison et scopes requis) **sans requête réseau**.

## API

```python
from x_official import XOfficialProvider, ProviderConfig, Credential

p = XOfficialProvider(transport, token_source, ProviderConfig(...))
```

- `transport(HttpRequest) -> HttpResponse` : injecté. `UrllibTransport()` (stdlib) existe mais n'est **jamais**
  instancié par le module ; il refuse tout sauf `https://api.x.com:443`, ne suit aucune redirection et ignore les
  proxys de l'environnement.
- `token_source() -> Credential(access_token, scopes)` : fourni **uniquement par le composant autorisé**
  [`../account/`](../account/README.md) (`AccountManager.token_source`, OAuth 2.0 PKCE S256, stockage et
  rafraîchissement hors de ce module ; transport réel enveloppé par `BudgetedTransport`). `scopes` = champ `scope` de la réponse du
  serveur de jetons ; `None` = non déclaré (l'API tranchera par 401/403). Le jeton n'apparaît dans aucun repr,
  exception ou résultat.
- Identité : **toujours** `GET /2/users/me`, mise en cache en mémoire par empreinte du jeton (jeton changé =>
  nouvelle lecture). Aucun ID de compte n'est accepté en paramètre.

### `feed(kind="following") -> list[dict]`

Chaque élément a exactement ces clés :

```json
{"id": "1900…", "author": {"id": "…", "username": "…", "name": "…"} | null,
 "text": "…" | null, "liked": true | false | null, "bookmarked": true | false | null,
 "videoUrl": "https://video.twimg.com/…mp4" | null}
```

- `liked` / `bookmarked` : `true` si le post figure dans la liste lue du compte ; `false` **seulement** si cette liste
  a été lue **en entier** (aucun `next_token`) ; sinon `null` (inconnu : fenêtre partielle, scope absent, lecture en
  erreur, `state_max_pages=0`). Jamais de `false` deviné.
- `author: null` si l'API n'a pas fourni l'auteur ; `text: null` si absent. `videoUrl: null` = aucune vidéo MP4 sûre
  identifiée (pas une preuve d'absence : reposts et posts longs ne sont pas enrichis).
- `feed("for_you")` lève `CapabilityDisabled` sans requête. Toute panne lève `ProviderError(code, http_status)` :
  **jamais** de liste vide inventée ; `[]` seulement si l'API répond `result_count: 0`.

### `set_action(post_id, kind, desired) -> dict`

`kind ∈ {"like","bookmark"}`, `desired` booléen strict, `post_id` d'un post **renvoyé par un `feed()` de cette
instance** (sinon `denied/post_not_from_feed`).

Résultat : `{"status", "reason", "mutationSent", "value"?, "retryAfter"?}`

| `status` | Signification | `value` |
|---|---|---|
| `confirmed` | une **lecture indépendante** (liste `liked_tweets`/`bookmarks` du compte) montre l'état voulu ; `false` exige la liste complète | l'état lu |
| `accepted` | la mutation a répondu 200 avec l'état voulu, mais la lecture n'a pas pu le prouver (`not_in_read_window`, `not_independently_verified`) | l'état **déclaré** par la mutation (non prouvé) |
| `denied` | rien n'a été appliqué : capacité désactivée, scope absent, entrée invalide, `busy`, identité indisponible (`mutationSent:false`), ou refus 4xx de X (`mutationSent:true`) | absent |
| `unknown` | impossible de savoir : transport coupé après envoi, 5xx, 3xx, réponse illisible ou contradictoire, lecture contredisant la mutation | absent |

Règles : **au plus une** requête de mutation par appel, **aucune** nouvelle tentative (même sur 429/5xx :
`retryAfter` est seulement exposé), aucun appel concurrent (`denied/busy`). Après `unknown`, la vérité vient d'un
`feed()` ultérieur, pas d'un rejeu. Seule une lecture côté compte vaut `confirmed` ; la preuve **inter-clients**
(téléphone, réouverture) reste l'observation d'Alex sur un autre client.

### `ProviderConfig`

| Champ | Défaut | Rôle |
|---|---|---|
| `feed_page_size` | 20 | `max_results` du fil (1..100) — coût par post lu |
| `state_page_size` / `state_max_pages` | 100 / 1 | fenêtre de lecture d'état (5..100 / 0..5) ; 0 page = pas de lecture |
| `enable_bookmark_write` | False | consentement explicite d'Alex (action + dépense) |
| `enable_like_write`, `like_write_entitled` | False, False | J'aime : les deux requis (accès hors self-serve) |
| `fields_param` | `tweet.fields` | `post.fields` selon l'OpenAPI 2.175 ; à trancher au premier appel réel consenti (un rejet donne `ProviderError(feed_http_error, 400)`, jamais un fil faux) |
| `timeout_s` | 10 | délai par requête |

## Tests

```sh
cd apps/x-tv/provider
python3 -I -m unittest discover -s tests -t .      # 43 tests hermétiques, faux serveur X en mémoire
python3 -I tools/run_mutants.py "$PWD"             # 17 mutants des gardes, tous doivent être tués
```
