# Nouveau client X — son : média du post sélectionné et restitution HDMI vers « Regarder »

Branche `new-x/media-v1`. Périmètre : `apps/x-tv/web/media.mjs`, `apps/x-tv/media-tests/`, `apps/x-tv/audio/`.
Rien d'installé, rien poussé ; ni le lanceur du kiosque, ni l'extension, ni `playerd` ne sont modifiés.

## 1. Contrôleur média (`web/media.mjs`)

Interface documentée en tête du module. Liaison UI :

```js
import { createMediaController } from "./media.mjs";
const media = createMediaController({ onChange: (s) => ui.soundIcon(s), log: (e) => journal(e) });
const off = media.register(post.id, videoEl, "own");      // vidéo du post ; "quoted" pour une vidéo citée
media.select(post.id);                                     // à chaque déplacement réel (↑ ↓, retour sur un post)
media.toggleSound();                                       // bouton son de l'UI -> { postId, muted } | null
media.setBlocked(true|false);                              // modale / détail qui doit couper le fil
media.exit({ handoff: true });                             // sortie vers Regarder (false : simple sortie)
media.state();  // { selected, target, why, audible, override, exited }
```

Règles : seule la vidéo PROPRE, unique, déjà EN LECTURE et au moins à moitié affichable du post sélectionné devient
audible, après un geste réel du document ; la précédente est coupée d'abord (même tâche) ; jamais de vidéo citée ou
voisine ; toute coupure manuelle (UI, contrôle natif, écriture extérieure, même juste avant un déplacement) garde ce
post muet ; jamais `play()` (mode par défaut ; voir `playOnSelect` ci-dessous), `volume`, autoplay, permission ni réglage global ; Chromium qui met en pause au démutage ⇒
son re-coupé, aucun nouvel essai avant le prochain geste réel. `exit()` coupe, retire les écouteurs et lâche les
références ; `exit({handoff:true})` arrête et décharge aussi chaque vidéo déclarée (`removeAttribute("src")` +
`load()` ; une vidéo à enfants `<source>` est comptée `partial`, à éviter dans l'UI).

Le client X autonome (`web/app.mjs`, donc aussi « X · Essai ») crée le contrôleur avec `playOnSelect: true` : chaque
changement de sélection (↑ ↓) coupe puis met en pause toute autre vidéo, puis démarre par un unique `play()` la
vidéo propre du post choisi, son actif (sourdine volontaire respectée). Si Chromium refuse ce `play()` (chargement
sans activation), rien n'est simulé : vidéo en pause et muette, refus affiché, un seul nouvel essai au premier geste
réel. Le banc ci-dessous et `media-tests/fixture` restent en mode par défaut (aucun `play()`).

## 2. Restitution HDMI (`audio/hdmi_handoff.py`)

Constat (Pi, rapport `opentv-evidence/audio-route-0729`) : vc4hdmi est exclusive ; un Chromium qui a joué du son la
garde ~5 s après navigation et ~14,5 s après pause/sourdine sur place ; un lecteur qui l'ouvre dans cette fenêtre
reçoit EBUSY et joue en silence en affichant « lecture ».

Stratégie, sans aiguillage ALSA dans le kiosque :
1. page : `media.exit({handoff:true})` dès la sortie vers Regarder ;
2. lecteur : avant d'ouvrir HDMI, `hdmi_handoff.py wait --card vc4hdmi0 --connector HDMI-A-1 --deadline 8`
   (ou `acquire(open_fn, …)` en Python) lit seulement `/proc/asound/<carte>/pcm*p/sub*/status` et
   `/sys/class/drm/card*-<connecteur>/{status,enabled}` :
   - `free` (code 0) → ouvrir la sortie ;
   - `busy` (75) → toujours tenue à l'échéance, propriétaire nommé (pid + `comm`) → afficher « son indisponible »,
     jamais « lecture » silencieuse ;
   - `unavailable` (69) → carte absente / nom incohérent / pas de sortie / connecteur absent, ambigu, débranché ou
     désactivé : immédiat, sans attente.
   Échéance monotone, défaut 8 s, plafond 15 s ; sondage 20 ms–1 s ; sous-voie illisible = occupée (échec fermé) ;
   EBUSY à l'ouverture (course) réessayé dans la même échéance. Le module ne tue, n'ouvre, n'écrit rien.

Intégration OpenTV Pi (`scripts/pi4`) : le module est livré en copie EXACTE `opentv_pi/hdmi_handoff.py` (identité
vérifiée par `tests/test_player_audio_handoff.py`). Seulement avec `OPENTV_KIOSK_HDMI_AUDIO=1` (opt-in : le kiosque
sort alors sur HDMI), `playerd.Session` appelle `wait_free` (8 s, annulable par Retour, sans verrou) AVANT de lancer
le navigateur du lecteur : `free` ⇒ lancement ; `busy` ⇒ aucun lancement, « Lecture indisponible » (raison
`audio_busy`) ; `unavailable` ⇒ lancement comme avant. Sans l'opt-in : aucune sonde, comportement d'avant.

## 3. Preuves

| Niveau | Quoi | Résultat |
|---|---|---|
| Logiciel | `node --test media-tests/media.test.mjs` (faux DOM) | 19/19 |
| Logiciel | `node media-tests/run-mutants.mjs` | 23/23 mutants tués |
| Navigateur réel (Mac) | `node --test media-tests/browser.test.mjs` : Chrome for Testing 1248, profil neuf, hors ligne, politique de lecture par défaut, vraies touches, niveau RMS mesuré par élément | lecture, bascule, cité muet en lecture, pause jamais lancée, retour, coupure manuelle UI et extérieure, sortie : OK ; 0 `play()`, 0 écriture `volume` |
| Navigateur réel | `run-mutants.mjs --browser` | 8 mutants rejoués dans Chromium, tous tués (le 9e, « pas de pause », est équivalent en navigateur : `load()` met en pause ; tué en Node seulement) |
| Logiciel | `python3 -I audio/test_hdmi_handoff.py` (procfs/sysfs simulés, horloge simulée, CLI) | 19/19 ; `audio/run_mutants.py` 13/13 tués |
| Banc ALSA isolé | `audio/bench/run.sh` : VM colima **dédiée**, carte `snd-dummy` à UNE sous-voie (exclusive), Chromium Debian 156.0.8078.114 (ALSA direct), vrai `media.mjs`, tonalité synthétique, conteneur sans réseau ; brut : `bench/results/2026-12-02-snd-dummy.json`, vérifié par `bench/check_results.py` | voir ci-dessous |

Banc (3 répétitions) — PCM ouverte < 0,1 s après le geste réel, tenue par le service audio de Chromium :

| Après | Libération de la PCM |
|---|---|
| sourdine sur place | 15,0–15,1 s |
| pause sur place | 15,0–15,1 s |
| navigation | 5,0–5,1 s |
| `media.exit({handoff:true})` (page conservée) | 5,0 s |

- Témoin : lecteur (`aplay -N`) lancé aussitôt après la sortie ⇒ `Device or resource busy`.
- `hdmi_handoff wait --deadline 8` ⇒ `free` après 4,97–5,01 s, puis le lecteur ouvre la carte et joue (code 0).
- Échéance 1 s après une sourdine sur place ⇒ `busy` en 1,0 s, propriétaire `chromium`, lecteur jamais lancé.
- Carte absente ⇒ `unavailable` immédiat.

Lecture : `exit({handoff})` ramène la rétention de ~15 s à ~5 s quand le client reste dans la page ; il ne fait PAS
mieux qu'une navigation (≈5 s, délai de fermeture interne du service audio de Chromium, hors de portée d'une page).
Le gain réel vient de l'attente bornée côté lecteur.

## 4. Non prouvé (matériel)

- Aucune mesure sur la Pi ni sur vc4hdmi : le banc utilise `snd-dummy` (même règle d'exclusivité d'une sous-voie, pas
  le même pilote ; pas de conversion IEC958). Les formats procfs/sysfs des tests sont ceux relevés sur la Pi par le
  rapport 0729 ; le chemin connecteur (`--connector`) n'est testé que sur sysfs simulé.
- Aucun son entendu sur la TV (banc : tonalité vers une carte factice ; navigateur Mac : `--mute-audio`, mesure WebAudio
  interne sans sortie).
- Le kiosque actuel sort sur le jack (rapport 0729) : sans routage HDMI du kiosque, il n'y a pas de conflit avec
  « Regarder » et ce module répond `free` ; il devient utile dès que le kiosque sort sur HDMI.
- Flux réels de X (MSE/HLS, AAC) non testés : fixtures WAV locales synthétiques seulement.
- `--no-sandbox` sur le seul Chromium du banc conteneurisé (page locale synthétique, réseau coupé).
