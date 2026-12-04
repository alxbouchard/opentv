# Vidéos de X sous la politique d’URL du kiosque — banc hors compte

Question : la tuile X en mode compte (`/x-account/`, servie par `http://127.0.0.1`) lit des vidéos
`https://video.twimg.com/…` (variants MP4 de l’API officielle). La politique gérée du kiosque
(`scripts/pi4/system/chromium-policy-opentv-kiosk.json`) contient `URLBlocklist: ["*", …]` et un `URLAllowlist`
**sans** `video.twimg.com`. Faut-il l’élargir ?

Réponse mesurée : **non**. La liste bloque les **navigations** (page, iframe) hors liste blanche, pas les
**sous-ressources média** d’une page autorisée. Aucun changement de politique n’est fait.

## Reproduire (aucun compte, aucun réseau)

```sh
cd apps/x-tv/media-tests/kiosk-policy
docker build -t opentv-kiosk-policy-bench .
ffmpeg -v error -f lavfi -i testsrc2=size=320x180:rate=25 -t 3 -c:v libvpx-vp9 /tmp/clip.webm
docker run --rm -v "$PWD:/bench:ro" -v "$PWD/../../../../scripts/pi4/system/chromium-policy-opentv-kiosk.json:/policy.json:ro" \
  -v /tmp/clip.webm:/clip.webm:ro opentv-kiosk-policy-bench bash /bench/run.sh
```

`video.twimg.com` est épinglé sur 127.0.0.1 (`--host-resolver-rules`) et servi par un faux serveur TLS du conteneur.
Le journal du serveur (« SERVI ») est l’oracle : une requête bloquée par la politique n’y arrive jamais.

## Résultat (2026-12-03, Chromium 156.0.8078.114 Debian trixie, `URLAllowlist` du kiosque à l’identique + `*`)

| Page chargée | Ressource | Résultat |
|---|---|---|
| `http://127.0.0.1:8001/same.html` | vidéo même origine | `LOADED readyState=4`, servie |
| `http://127.0.0.1:8001/twimg.html` | vidéo `https://video.twimg.com/clip.webm` | `LOADED readyState=4`, **servie** |
| `http://127.0.0.1:8001/other.html` | vidéo `http://localhost:8002/…` (hors liste) | `LOADED readyState=4`, servie |
| `http://127.0.0.1:8001/iframe.html` | iframe `http://localhost:8002/…` | **bloquée** (aucune requête reçue) |
| navigation `https://video.twimg.com/same.html` | — | **bloquée** (aucune page, aucune requête) |
| navigation `http://localhost:8002/same.html` | — | **bloquée** |

## Limites

- Les entrées `chrome://*`, `chrome-untrusted://*`, `devtools://*` et les autres règles du fichier (dont
  `DeveloperToolsAvailability: 2`) empêchent le mode headless de démarrer : elles sont retirées **dans ce banc
  seulement**. Elles ne portent pas sur les requêtes http(s).
- Chromium de Debian trixie, pas celui de Raspberry Pi OS : la version du salon n’est pas mesurée ici. À revérifier
  sur la Pi (lecture d’une vraie vidéo X) avant de déclarer la vidéo validée en salon.
- Décodage H.264 réel, débit et CDN de X non mesurés (banc hors compte, aucun accès à `video.twimg.com`).
- La CSP de `/x-account/` (`media-src 'self' https://video.twimg.com`) reste la seule ouverture côté page ; la
  navigation vers X reste impossible (politique inchangée + aucune navigation dans le client).
