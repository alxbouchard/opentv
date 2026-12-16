# OpenTV Raspberry Pi 4 — prototype (« Pi neuve → HDMI → QR → config → OpenTV → agent »)

**0.10.1 — Mes tâches, directement depuis Muse.** La TV et la veille partagent la même liste. Avec
le pont déjà appairé et autorisé, demander à Muse de publier la liste entière sur **OpenTV** à chaque changement
et avant expiration. Pas de lecture du NanoPi ni de reprise automatique de ses routines ou conversations.

- `opentv.dashboard_update` (`muse-device` uniquement) : `action=replace`, `task1` à `task5` sans trou
  (1–80 caractères), `when1` à `when5` facultatifs (1–56), `ttl_hours` 1–168 (168 par défaut).
  Seulement des tâches autorisées pour cet écran partagé, sans lien ni secret. `action=clear` seul efface la
  liste ; `initialize` ne peut faire le premier import qu’en l’absence du fichier. Écriture atomique 0600 de
  `dashboard.tasks.v1.json`, relecture et accusé sans contenu, aucune commande de lecture. Expiration ou
  pont en pause : liste masquée ; réémission de l’identité : republier. La projection manuelle reste distincte.
- `dashboard_state` (pont Muse : `opentv.dashboard_state`, ou Hermit local avec droit d’affichage) : `state`
  parmi `idle`, `working`, `making`, `milestone`, `seconds` 5–900 (60 par défaut). Son propre avatar seulement,
  sans réveil, état volatil. Messages temporaires via `display_message`. Aucun nouveau droit de pilotage.

**0.10.0 — Tableau de bord et écran de veille.** Sur l’accueil configuré, la tuile **Tableau de bord**
ouvre l’heure, la date, la semaine, Muse et Hermit sur le fond OpenTV. Un message destiné à la TV via
`display_message` se lit en grand avec OK. Retour ferme la lecture du message puis le tableau de bord.
Après trois minutes d’inactivité sur l’accueil visible et au premier plan, la même vue devient l’écran de
veille. La première touche reçue (y compris du téléphone) réveille l’accueil sans valider la carte sélectionnée.
Pas de veille dans X, pendant un film ou son chargement, sur une fiche, en configuration ou en confirmation.
L’interface décale le contenu chaque minute et le tamise après cinq minutes. Elle garde l’ambiance Canvas ;
animations coupées avec le mode fixe ou la préférence système de mouvement réduit. Aucun changement d’entrée HDMI.

- L’affichage fonctionne sans le NanoPi. Les portraits privés ne sont pas livrés dans Git. Hors ligne, avec
  Pillow, `python3 tools/pack_dashboard.py DOSSIER_IMAGES NOUVEAU_DOSSIER` convertit les séquences du propriétaire
  (96 JPEG de 400 × 400 par pose, `anim_*_s400` et `hermit_*_s400`) en WebP. Installer séparément les dix fichiers
  dans `/etc/opentv/dashboard` (dossier root:opentv 0750, fichiers root:opentv 0640). Seul le kiosque authentifié
  peut les demander. Sans pack : initiales, sans animation. Aucun compte, port ou accès réseau supplémentaire.
- Données facultatives : `sudo -u opentv /opt/opentv/bin/opentv-pi dashboard-publish < projection.json`.
  Fournir uniquement une projection explicitement destinée à l’écran du salon (UTF-8, 8 Kio maximum) :
  `v` = 1, `audience` = `tv`, `at` = heure Unix source en secondes, `now` = texte de 0 à 70 caractères,
  `upcoming` = 0 à 2 objets `when` (1–40) et `text` (1–80), `agents` = objet vide ou entrées `muse` et/ou
  `hermit` avec `state` (`idle`, `working`, `making` ou `milestone`) et `until` (seconde Unix, au plus 15 min
  après `at`). Les champs supplémentaires, liens et données futures ou périmées sont refusés. Le fichier local
  `dashboard.v1.json` (0600) est remplacé atomiquement. Au bout de 30 min, retour à la semaine locale. Pas de
  reprise automatique d’agenda personnel, de conversations ou de messages archivés. Ne pas importer de JSON brut
  du NanoPi. L’envoi de messages TV reste soumis aux autorisations et à la durée du service existant.
- Les nouveaux fichiers chargés par l’accueil sont vérifiés par le manifeste. Un nouvel accord propriétaire
  est nécessaire pour conserver « Regarder » sans validation terrain après cette mise à jour.

**0.9.3 — Cinéma : retrouver l’adresse du film.** À l’ouverture, si la dernière validation est périmée,
OpenTV limite à 4 s la tentative sur le domaine déjà migré afin de garder du temps pour la racine de confiance
(15 s maximum par requête par défaut, 26 s pour la résolution côté lecteur). Une migration exige une annonce
HTTPS unique et une nouvelle liste validée. Le film est retrouvé par son identifiant stable, y compris sur les
cartes avec bouton voisin. Un échec ne vaut pas validation pour les cinq minutes suivantes : un nouvel OK
relance la vérification, jamais le clic précédent. Retour annule l’ouverture, même si le réseau ne répond pas.
Le catalogue accepté et ses notes restent disponibles. Une modification du lecteur exige un nouvel accord
propriétaire pour « Regarder » ; les tests simulés ne valent pas validation HDMI.

**0.9.2 — activation native des boutons de X.** Quand le vrai bouton J’aime ou Enregistrer a le focus, le `keydown` Entrée validé s’arrête au bouton au lieu d’armer en parallèle un gestionnaire délégué sur un ancêtre. Chromium garde l’activation par défaut et le clic remonte normalement. Ce cas de double bascule (bouton remplacé, relâchement sur `body`) est reproductible en laboratoire ; il ne constitue pas une observation du code du site. Pas de remappage CEC supplémentaire, de clic simulé ni de changement pour les boutons ARIA, le son, les formulaires ou Retour.

**0.9.1 — un appui OK, une seule cible.** Dans le fil de la tuile X, si le site remplace le cœur ou le signet pendant un appui, OpenTV attend le relâchement avant de remettre le focus sur la même action du même post. Sans relâchement pendant cinq secondes, la sélection est abandonnée. Aucune action de remplacement. Le délai de vérification de l’icône commence au relâchement. Un avis « non confirmé » disparaît si l’icône change tardivement. Aucun message de la télé ne prouve la sauvegarde sur le compte ; vérifie sur le même compte avant toute nouvelle action.

**0.9.0 — client X de salon.** `X` garde le site officiel et son profil. `X · Compte` et `X · Essai` partagent désormais une interface 1080p, une publication par écran. Sur le fil, ↑ ↓ change de publication et lance sa vidéo avec le son, ← cible le cœur sans agir, → donne accès aux commandes, OK ouvre le détail, ↑ ↓ y fait défiler le texte. L’essai reste fictif, sans requête X. Le bouton Son respecte la sourdine volontaire du post. Un refus d’autoplay à froid est indiqué et nécessite un geste réel. Aucune modification des réglages audio ni du navigateur.

Le fil autonome est celui des **Abonnements** par ordre antéchronologique, pas « Pour toi ». La connexion seule ne donne ni budget de lecture ni droit d’écriture. Lecture payante désactivée par défaut. Sur l’offre libre-service, pas de J’aime par API ([changement du 20 avril 2026](https://docs.x.com/changelog)). Quand le fil autorisé fournit une cible vérifiée, ← puis OK sur « Aimer sur iPhone » affiche un QR local vers [l’intention de X](https://docs.x.com/x-for-websites/web-intents/overview). Seul le propriétaire décide sur son téléphone. La TV ne navigue pas sur X, ne marque pas le post comme aimé et ne déduit aucun succès du scan. Retour ferme le QR. Ce chemin nécessite un post réel déjà chargé : avec le budget fermé, utiliser la tuile X actuelle.

**X TV 0.7.24 — télécommande Samsung.** Depuis un post, **Retour** revient dans X. Sur le fil chargé, appuie deux fois sur Retour en moins de trois secondes pour quitter vers OpenTV. Si une fenêtre propose **Fermer**, Retour y place le focus et **OK** la ferme.
**→** sélectionne J’aime ou Enregistrer sur le post choisi ; seul **OK** active le bouton. Si X retire la sélection, choisis de nouveau avec une flèche. L’état affiché dans X ne confirme pas la sauvegarde sur le compte.
**Son des vidéos X (candidat, non installé)** : le son s’active **tout seul** sur la vidéo du post courant quand tu passes d’un post à l’autre avec ↑ ↓ ; la vidéo précédente redevient muette. Une seule vidéo a le son à la fois. **→** jusqu’au **vrai bouton son** du lecteur X, puis **OK**, coupe le son de ce post ; il reste coupé jusqu’à ce que tu le remettes. Rien n’est lancé ni mis en pause, le volume n’est pas modifié (§6 sexies-g).

**X TV 0.7.22 — fil vide et publications recyclées** : [récupération à la télécommande, vérification du post avant OK et partage, tests et gate terrain](../../docs/opentv-x-empty-feed.md).
Corrige le mode D-pad avant le premier article ; ne prétend pas résoudre la cause distante du spinner.

Statut : **MVP vérifié hors matériel seulement** (tests unitaires/intégration, rootfs temporaire, Chromium headless
sur macOS). Aucune Raspberry Pi n'a encore exécuté ce code : **rien n'est déclaré plug-and-play** tant que la
checklist terrain ci-dessous n'est pas entièrement cochée sur une vraie Pi 4.

La Pi est une **source HDMI** qui affiche le tableau de bord OpenTV (« Pour toi », état, messages d'agents). Elle ne
remplace pas les applis Samsung (YouTube, Netflix…) qui restent lancées par OpenTV Tizen sur la TV, et elle ne
touche ni à `native/` (Tizen v23) ni au NanoPi (`scripts/nanopi/`). Aucun flux média n'est extrait, relayé ou
reconstruit : l'accueil n'affiche que des métadonnées du catalogue accepté (`/var/lib/opentv/catalogue.json`, copié
une première fois depuis la chaîne acceptée puis, avec une source approuvée, rafraîchi chaque jour sur la Pi, §6 ter). « Regarder » (§6 bis) réutilise le lecteur du site autorisé, sans jamais lire, extraire ni
relayer l'adresse du média ; il est **livré désactivé** et n'apparaît qu'après approbation de la source ET promotion
terrain explicite (porte de production, §6 bis).

## 1. Matériel et câbles

- Raspberry Pi 4 Model B (2 Go minimum, 4 Go conseillé). Pi 5 : prévu plus tard, **refusé** par le préflight.
- Alimentation officielle USB-C 5,1 V 3 A (une alimentation faible provoque des écrans noirs et du Wi-Fi instable).
- Carte microSD 16 Go+ (A1/A2) ou SSD USB 3.
- Câble **micro-HDMI → HDMI** branché sur le port **HDMI0** (le plus proche de l'USB-C) → entrée HDMI de la TV.
  Ce port porte aussi la CEC (`/dev/cec0`).
- Câble **Ethernet** vers la box/le routeur pour le premier démarrage (recommandé, voir §3).
- Boîtier ventilé ou dissipateur (Chromium à 1080p chauffe le SoC).
- Télécommande : celle de la TV par HDMI-CEC (priorité 1, **à valider sur le terrain**) ; repli : un téléphone sur le
  **même Wi-Fi** que la TV (QR affiché sur la TV) ; accessoire : télécommande USB 2,4 GHz ou clavier USB, sans pilote
  ni configuration (leur touche Power n'éteint pas la boîte).

## 2. Raspberry Pi Imager (préalable, sur le Mac)

1. Raspberry Pi Imager → *Raspberry Pi 4* → *Raspberry Pi OS (other)* → **Raspberry Pi OS (Legacy, 64-bit) Lite**
   (= Bookworm). Depuis la sortie de Trixie, l'entrée « Raspberry Pi OS Lite (64-bit) » par défaut n'est **plus**
   Bookworm : le préflight la refuse. Choisir explicitement **« Legacy »**.
2. Réglages (roue dentée) : nom d'hôte (ex. `opentv-salon`), utilisateur + mot de passe à toi, **SSH activé**
   (clé publique de préférence), **pays Wi-Fi = CA** (indispensable : sans pays le Wi-Fi et le hotspot restent bloqués),
   fuseau `America/Toronto`. Le Wi-Fi peut rester vide : OpenTV le configure par QR.
3. Écrire la carte, l'insérer dans la Pi. Rien d'autre n'est téléchargé ni flashé par les scripts OpenTV.

## 3. Premier démarrage : Ethernet recommandé

Brancher HDMI0 + Ethernet, puis l'alimentation. Avec Ethernet, la TV montre directement le QR de configuration.
Sans Ethernet ni Wi-Fi, après `OPENTV_HOTSPOT_GRACE_S` (60 s), OpenTV demande à NetworkManager un **Wi-Fi temporaire**
`OpenTV-XXXX` (WPA2, mot de passe aléatoire affiché uniquement sur la TV en QR « rejoindre le Wi-Fi »), puis le QR de
configuration `http://10.42.0.1:8081/setup?t=…`. Ce chemin hotspot est **implémenté mais non vérifié sur Pi**
(désactivable : `OPENTV_HOTSPOT_ENABLED=0`).

Le hotspot est **borné et fail-closed** :
- durée maximale `OPENTV_HOTSPOT_MAX_S` (défaut 1200 s = 20 min, 120–3600) comptée depuis son premier démarrage,
  conservée à travers les redémarrages du service (`/var/lib/opentv/hotspot.json`, lié au `boot_id`). À l'échéance :
  `ap-stop` (profil arrêté **et supprimé**), plus aucune rediffusion automatique ; la TV demande honnêtement de
  brancher Ethernet ou de redémarrer la boîte. Réarmement : redémarrage de la boîte, `sudo /opt/opentv/bin/opentv-pi
  setup reset`, ou « Réglages → Reconfigurer » à l'écran ;
- l'AP OpenTV est détecté même quand Ethernet/Wi-Fi est prioritaire (`nmcli … CONNECTION=opentv-setup-ap`) : toute
  configuration réussie l'arrête et le supprime, y compris « garder la connexion actuelle » avec Ethernet branché ; un AP
  orphelin (identifiants inconnus après redémarrage du service) est arrêté ;
- **garde root indépendante** `opentv-ap-guard.timer` (toutes les 30 s, `opentv-pi ap-guard`, oneshot sans shell) :
  même si `opentv.service` est arrêté, en échec, en boucle de redémarrage (configuration invalide) ou figé, l'AP est
  arrêté et son profil supprimé dès que le service n'est pas exactement `active`, que la configuration est invalide,
  que le `boot_id` est inconnu, ou que le budget (`hotspot.json`) est absent, d'un autre démarrage, expiré, à durée
  négative ou dépassé de plus de 30 s. Pire cas après la mort du service : ≈ 30 s + 5 s de précision + exécution ;
- `boot_id` illisible ou malformé ⇒ **aucun hotspot automatique** (budget non bornable de façon fiable), ni réarmement ;
  la TV l'explique (« démarrage de la boîte non identifiable… branche un câble Ethernet ») ;
- Wi-Fi choisi au QR : la TV n'attend jamais indéfiniment. Échéance persistée (`wifi-apply.json`, même `boot_id`) de
  210 s ; au-delà, échec honnête (« n'a pas répondu à temps »), job encore en file retiré, **nouveau QR**, résultat
  tardif de l'ancien job ignoré ; le hotspot ne repart que si son budget n'est pas épuisé (jamais réarmé par
  l'échéance). La configuration reste ouverte (même après un redémarrage du service) tant que le Wi-Fi n'est pas
  confirmé.

## 4. Installation (Pi déjà flashée, via SSH)

```sh
# depuis le Mac : copier le dépôt (aucun secret dedans)
rsync -a --exclude .git ./ <user>@opentv-salon.local:opentv-src/
ssh <user>@opentv-salon.local
cd ~/opentv-src/scripts/pi4
./prepare-pi.sh                       # plan seul : modèle, OS, paquets (cage, chromium, wlr-randr, v4l-utils…)
sudo ./prepare-pi.sh --yes            # préflight matériel strict, PUIS apt install, puis install.sh
# ou, si les paquets sont déjà là :
sudo ./install.sh --dry-run           # plan complet + préflight
sudo ./install.sh                     # préflight strict, sauvegardes, manifeste, services
sudo /opt/opentv/bin/opentv-pi health # manifeste + unités + HTTP loopback + réseau
```

`prepare-pi.sh` ne lance **jamais** apt avant un préflight matériel strict (`opentv-pi preflight --stage hardware` :
marqueur `/proc/device-tree/model` Pi 4 Model B, `/etc/rpi-issue`, Bookworm, arm64, KMS `vc4-kms-v3d`, DRM HDMI + vc4,
`cmdline.txt`). Les dépendances absentes (cage, chromium, network-manager…) y sont listées à part (« dépendances absentes
(installées par prepare) ») : ce ne sont pas des échecs à ce stade ; `install.sh` les exige ensuite.

Ce que fait `install.sh` : préflight strict (Pi 4 Model B, Raspberry Pi OS Bookworm **arm64**, `dtoverlay=vc4-kms-v3d`,
DRM HDMI, pilote vc4, NetworkManager actif, `nmcli`, `cage`, `chromium`), copie sous `/opt/opentv` (dont le moteur
« Pour toi » `scripts/nanopi/opentv_foryou.py` + `opentv_bridge.py` **inchangés** et `native/app/qrcode.js`), unités
systemd, comptes système (`opentv`, `opentv-kiosk`, `opentv-keys`, groupe `opentv-agent` ; l'ancienne appartenance
`opentv-kiosk` ∈ `input` est retirée, Cage reçoit `input` par son unité seulement), PAM du kiosque, `/etc/opentv/opentv.env`
(sans secret, conservé s'il existe), sauvegarde de tout fichier remplacé, manifeste `/opt/opentv/MANIFEST.sha256`,
**1080p garanti** : `video=HDMI-A-1:1920x1080@60` ajouté à `/boot/firmware/cmdline.txt` (sauvegardé, retiré exactement
par `uninstall.sh` ; un `video=HDMI-A-1:` déjà présent est respecté ; effectif au prochain redémarrage de la boîte).
**Démarrage produit silencieux** : OpenTV ajoute seulement les options d'affichage sûres absentes (`quiet`,
`loglevel=3`, `logo.nologo`, `vt.global_cursor_default=0`, `systemd.show_status=false`) par écriture atomique et
synchronisée de `cmdline.txt`; une valeur locale `debug`/`loglevel=` est respectée. Un splash tty1 affiche
« OpenTV / Démarrage... » avant Cage, sans supprimer les journaux ni SSH. `opentv-boot-check` vérifie l'état après
redémarrage.
**Image OpenTV de bout en bout (Plymouth)** : l'arc-en-ciel du firmware est retiré par **un seul ajout en fin de
`/boot/firmware/config.txt`** (`disable_splash=1`, précédé de `[all]` si la dernière section est conditionnelle ;
octets exacts notés dans `/var/lib/opentv-install/config-splash.added` avant une écriture atomique synchronisée ; fin
de ligne CRLF/absente et lignes existantes conservées ; une valeur locale `disable_splash=0` est respectée et signalée
par `opentv-boot-check`). `prepare-pi.sh` installe le paquet `plymouth` (jamais `install.sh`). Si Plymouth est
utilisable (plymouthd, module `script`, crochet initramfs, `update-initramfs`, `lsinitramfs`, `auto_initramfs=1`,
`/boot/firmware/initramfs8`, un noyau v8 complet — `/boot/initrd.img-<version>-v8` et ses modules —, ni `nosplash`
ni `plymouth.enable=0|false|no|off` / `rd.plymouth=…`), `install.sh` livre le thème
`/usr/share/plymouth/themes/opentv` (image fixe 1920×1080 : fond sombre OpenTV v23, marque « OpenTV » centrée, petit
« Démarrage… » ; bande sans libellé à l'arrêt ; aucun message système, aucune animation, aucun réseau), sélectionne
`Theme=opentv` dans `/etc/plymouth/plymouthd.conf` (thème et contenu précédents notés durablement :
`plymouth-theme.added`, `plymouthd.conf.orig`), ajoute `splash plymouth.ignore-serial-consoles` aux jetons notés de
`cmdline.txt` (`console=serial0` et `console=tty1` conservés), puis — seulement après toutes ces vérifications et une
fois le thème complet en place — régénère l'initramfs en **transaction** (`opentv-initramfs.sh`, partagé avec
`uninstall.sh`). Sur Raspberry Pi OS, `update-initramfs` remplace `/boot/initrd.img-<v>` par renommage, mais le crochet
`z50-raspi-firmware` **copie en place** vers `/boot/firmware/initramfs8` (troncature puis écriture : une coupure ou un
arrêt pendant la copie le laisse tronqué). Donc : (1) noyau **exact** — le noyau v8 dont `initrd.img-<v>` est
identique octet pour octet à `initramfs8`, sinon le v8 le plus récent — et `update-initramfs -u -k <v>`, jamais
`-k all` ; (2) **avant** : copie durable (temp → fsync → renommage → fsync du dossier, relue) de `initramfs8`,
`/boot/initrd.img-<v>` et `/var/lib/initramfs-tools/<v>` dans `backup-…/initramfs` avec SHA-256, taille et mode
(`meta`), puis journal `/var/lib/opentv-install/initramfs.txn` ; (3) régénération bornée par **SIGTERM** (900 s,
jamais SIGKILL), puis attente bornée de la fin de tout le groupe de processus (la copie du crochet) — un écrivain qui
survit n'est jamais concurrencé : journal conservé ; (4) vérification : `lsinitramfs` borné (300 s) avec les entrées
exactes du thème, `plymouthd`, module `script` et rendu DRM, **et** `initramfs8` identique à `initrd.img-<v>` ;
(5) tout échec ⇒ thème, `plymouthd.conf`, `config.txt`, `cmdline.txt` et marqueurs restaurés, et les **octets
d'origine** des trois fichiers restaurés (temp du même dossier → fsync → renommage → fsync du dossier) puis relus
(SHA-256) **avant** tout changement de marqueur. Le journal n'est effacé qu'après le manifeste. Un journal resté
(coupure, arrêt brutal) est **rejoué en premier** par le prochain `install.sh` ou `uninstall.sh` (octets d'avant
restaurés et vérifiés ; une sauvegarde altérée ou un journal hors de `/var/lib/opentv-install` est refusé, rien
d'autre n'est modifié), **puis seulement** le noyau exact est choisi sur l'`initramfs8` rétabli (un `initramfs8`
tronqué ne correspond à aucun noyau ; le noyau noté au journal n'est retenu que s'il est validé et identique) et
l'image OpenTV est régénérée pour ce même noyau. Si `opentv-boot-check` signale le thème absent de l'initramfs :
relancer `sudo ./install.sh` (ou `sudo update-initramfs -u -k "$(uname -r)"`, jamais `-k all`). Toute régénération due à OpenTV (thème livré,
`Theme=opentv`, jetons `splash`), **même si `Theme=opentv` était déjà choisi avant l'installation**, est notée
durablement **avant** de lancer `update-initramfs` (`/var/lib/opentv-install/initramfs-plymouth.rebuilt`, fichier
régulier validé ; un lien ou un non-fichier fait refuser installation et désinstallation avant toute modification).
Après un échec, ce marqueur n'est rendu à son état précédent que si la restauration à l'octet a réussi ; sinon il reste
(fail-closed). `uninstall.sh` régénère (même transaction) dès que ce marqueur existe, **après** avoir rétabli le thème
tel qu'avant l'installation (fichiers OpenTV retirés, fichiers d'origine du dossier `opentv` restaurés, dossier créé
par OpenTV retiré), vérifie qu'aucune entrée `plymouth/themes/opentv/*` sans fichier sur le disque ne subsiste et que
`initramfs8` est identique à `initrd.img-<v>`, et n'efface le marqueur qu'ensuite. En cas d'échec, les octets d'avant
la désinstallation (image OpenTV amorçable) sont restaurés et relus, puis la désinstallation **s'arrête** (code 1)
avant l'arrêt des services et tout retrait de fichier : `/opt/opentv/uninstall.sh`, sa bibliothèque et le marqueur
restent pour relancer (même avec `--purge`). Une réinstallation identique ne régénère rien. Sans Plymouth
utilisable, rien de tout cela n'est activé : l'écran texte `opentv-splash` reste le repli (et `splash` n'est pas
ajouté). Avec Plymouth actif, `opentv-splash` n'écrit **rien** sur tty1 (le texte réapparaîtrait au passage) et le
note au journal. Passage au kiosque : `opentv-kiosk.service` remplace `plymouth-quit.service` (`Conflicts=`, comme un
gestionnaire de session graphique ; n'attend jamais `plymouth-quit-wait.service`) et ne porte **aucune** commande
annexe : `TTYReset=no`, `TTYVHangup=no`, `TTYVTDisallocate=no`, ni `ExecStartPre` ni `ExecStartPost` (systemd 252
applique les réglages TTY d'un service à **chaque** commande : un `ExecStartPost` pouvait raccrocher tty1 et tuer Cage
par SIGHUP, en boucle). Le passage vit dans des unités root dédiées, oneshot bornées, **sans aucune option TTY**,
tirées par le kiosque (`Wants=`) : `opentv-plymouth-deactivate.service` (avant Cage, ≤ 12 s : `plymouth deactivate`,
l'image reste affichée, le maître DRM est rendu) et `opentv-plymouth-quit.service` (après le démarrage, ≤ 45 s : lit
`systemctl show --property=MainPID --value opentv-kiosk.service`, attend que ce PID tienne le nœud DRM **d'affichage
vc4** — `/dev/dri/cardN` dont le pilote est `vc4-drm`, jamais un `card*` quelconque comme v3d — puis `plymouth quit
--retain-splash` ; kiosque inactif/en échec ou 25 s dépassées : `plymouth quit` ordinaire, console rendue). Filet :
`opentv-plymouth-failsafe.service`, déclenché par `OnFailure=` (kiosque et unités de passage — jamais
`OnFailure=plymouth-quit.service`, en conflit avec le kiosque) et par `opentv-plymouth-failsafe.timer` 120 s après le
noyau : Plymouth encore actif ⇒ `retain-splash` si le kiosque tient vc4, sinon quit ordinaire. Plymouth ne reste donc
jamais indéfiniment (kiosque masqué, condition non remplie, échec), et `plymouth-quit-wait.service` se termine
toujours. Kiosque désactivé : `plymouth-quit.service` s'exécute normalement et la console revient. Le mode de secours
(`console=tty1`) quitte Plymouth lui-même et reste visible. Ces scripts root utilisent des chemins fixes (variables
`OPENTV_*` de test ignorées en root). L'installation et la désinstallation conservent des marqueurs durables et
refusent de continuer si la partition de démarrage ou `cmdline.txt` ne peut pas être restauré exactement.
**Mise à jour** : les fichiers de l'ancien manifeste absents du nouveau sont retirés (sauvegardés ; jamais hors du
périmètre OpenTV), puis `systemctl daemon-reload`, `enable` et **`restart`** des unités OpenTV (dont
`opentv-ap-guard.timer` et `opentv-splash.service`) (un `enable --now` ne
relancerait pas un service déjà actif). Tout échec **avant l'écriture du manifeste** (copie, retrait, cmdline, env,
manifeste) ⇒ retour automatique à l'état précédent (fichiers remplacés, retirés et `cmdline.txt` restaurés ; nouveaux
fichiers effacés). **Après ce point de non-retour** (`systemd-sysusers`, `systemd-tmpfiles`, `chown`, `systemctl`),
aucun retour automatique fiable n'est possible : l'installation s'arrête avec la commande en échec, l'emplacement des
sauvegardes et la commande de retour arrière (`sudo /opt/opentv/uninstall.sh`) — elle ne prétend jamais avoir annulé.

Services :

| Unité | Rôle |
|---|---|
| `opentv.service` | service Python stdlib (utilisateur `opentv`, `Type=notify`, watchdog 30 s — tick borné : `nmcli` 3 s + `ip` 2 s, groupe de processus tué à l'échéance, découverte CEC en thread —, durci) : page TV loopback `127.0.0.1:8080` (réservée au compte `opentv-kiosk` par l'UID du pair TCP, `/proc/net/tcp`), formulaire LAN `:8081` **seulement pendant la configuration**, Agent Port `/run/opentv/agent.sock` ; **télécommande téléphone** `<adresse LAN actuelle>:8082/r` (jamais `0.0.0.0`) seulement configuré et en ligne, écoute relancée si l'adresse change |
| `opentv-kiosk.service` | Cage (Wayland) sur tty1 **sans `-s`** (aucun changement de console Ctrl+Alt+Fn : un clavier branché n'atteint aucune invite de connexion ; maintenance par SSH) + Chromium Raspberry Pi OS en kiosque, sous la politique gérée dédiée `opentv-kiosk.json` (DevTools, impression, téléchargements, boîtes de fichiers, `chrome://extensions`, navigation privée et toute navigation hors de `http://127.0.0.1`/page de secours/`https://x.com` bloqués ; extensions verrouillées par le lanceur, pas par la politique : seule l'extension locale X TV Mode, aucune avec `OPENTV_X_TV=0`), `Restart=always`, `RestartSec=5`, `StartLimitIntervalSec=0` (jamais bloqué en « failed » après une série de plantages). Profil Chromium **persistant** dédié (`/var/lib/opentv-kiosk/chromium`, verrous `Singleton*` effacés au lancement ; aucun secret durable : la clé de page change à chaque démarrage du service). Le lanceur teste seulement que le **port TCP** 127.0.0.1:8080 accepte une connexion (20 s), sinon il ouvre la page de secours locale `file://…/fallback.html`, qui interroge `/healthz` et revient au tableau de bord |
| `opentv-display-mode.service` | mode HDMI exact du kiosque (0.7.5) après chaque extinction/rallumage de la TV : moniteur long du compte `opentv-kiosk` (sans capacité, sans groupe ajouté, familles `AF_UNIX AF_NETLINK`, `IPAddressDeny=any`, `PrivateDevices`), tiré par `opentv-kiosk.service` (`Wants=`) et `PartOf=` lui ; attend les uevents DRM du noyau sans scrutation et ne réécrit que `OPENTV_HDMI_MODE` (défaut `1920x1080@60`) quand Cage a repris le mode préféré de la TV. Détails : §« Résolution ». |
| `opentv-splash.service` | oneshot tty1 borné à 5 s, sans réseau et durci : fond sombre « OpenTV / Démarrage... » avant le kiosque — **repli** seulement : ordonné après `plymouth-start.service`, il n'écrit rien quand Plymouth affiche l'image OpenTV (`splash` + `plymouthd` vivant). Le drop-in `getty@tty1` retire l'invite de connexion seulement tant que le kiosque est activé; rien n'est masqué et SSH reste le chemin de récupération. |
| `opentv-net-helper.path` / `.service` | helper root déclenché par un job : écrit le profil NetworkManager (keyfile 0600) et lance `nmcli` en argv fixe, sans shell. Dossier des jobs ouvert une fois sans suivre de lien (`O_DIRECTORY|O_NOFOLLOW`), lectures/suppressions relatives à ce descripteur ; résultats écrits par descripteur (`fchown`/`fchmod`, jamais de `chown`/`chmod` par chemin). **Wi-Fi transactionnel** : profil candidat `opentv-wifi-candidate` (UUID neuf, `autoconnect=false`) activé d'abord ; l'ancien `opentv-wifi` n'est remplacé (rename atomique du keyfile, UUID du candidat) qu'après succès ; échec ou délai ⇒ candidat supprimé, ancien profil remonté (ou hotspot en configuration hors ligne), dans une réserve de budget de 51 s gardée avant l'essai. Tout résidu du dossier des jobs (fichier/dossier caché, nom invalide, lien, fifo) est supprimé sans action (sans suivre de lien) : `DirectoryNotEmpty=` ne peut pas boucler. **Budget réel** d'une activation : 120 s pour tous les jobs (`TimeoutStartSec=180`) ; `nmcli --wait` courts (AP down 10 s, Wi-Fi up 35 s, AP up 20 s) + délai d'exécution = attente + 5 s tronqué au budget restant, groupe de processus tué à l'échéance ; un job qui ne tient plus attend l'activation suivante ; un `wifi-apply` pris plus de 60 s après son dépôt est refusé (`expired`) |
| `opentv-ap-guard.timer` / `.service` | garde root du Wi-Fi temporaire (voir §3), indépendante du service Python ; oneshot, budget 40 s (`TimeoutStartSec=60`), seules commandes : `systemctl is-active opentv.service`, `nmcli`/`ip` en lecture, `nmcli connection down/delete id opentv-setup-ap` |
| `opentv-player.service` | contrôleur du lecteur « Regarder » (`playerd`, compte `opentv-kiosk`, groupes effectifs `opentv-kiosk video render` — **jamais `input`**) ; Chromium séparé, CDP par tube seulement ; activé par l'installation mais **sans capacité de lecture** tant que la source n'est pas approuvée et la lecture promue sur le terrain (§6 bis) |
| `opentv-player-keys.service` | aide des touches de fermeture (compte `opentv-keys`, seul détenteur de `input` côté lecture, `DeviceAllow=char-input r`, sans réseau `PrivateNetwork=yes`, sans capacité, `ProtectSystem=strict`) : lit evdev seulement pendant une séance abonnée, n'envoie que `back/exit/home/devtools` au contrôleur par `/run/opentv-player-keys/keys.sock` (SO_PEERCRED vérifié dans les deux sens) |
| `opentv-cec.timer` / `.service` | amorçage HDMI-CEC (20 s après le démarrage puis toutes les 30 s) : oneshot `opentv` (groupes `video`, `input`), sans capacité ni réseau, `DeviceAllow` CEC + entrée seulement, budget 40 s (`TimeoutStartSec=60`). Déclare Playback « OpenTV », remappe la touche OK, laisse une nouvelle adresse logique se stabiliser jusqu’au passage suivant, puis fait **une seule annonce `<Active Source>` par démarrage** de la boîte (fenêtre de 240 s après le boot, TV allumée seulement) : jamais de réveil de la TV, jamais de réannonce. Détails : §« Télécommandes » et `CEC_COMPATIBILITY.md`. |
| `opentv-cec-return.service` | reprise de la télécommande après le retour de la TV depuis une application native (0.7.3) : service `opentv` long (groupe `video` seulement, jamais `input`), `CAP_NET_ADMIN` seule pour le mode moniteur CEC passif, réseau privé, `DeviceAllow` CEC seulement, mémoire/tâches bornées, relances bornées ; échec véridique = sortie 78 non relancée (`failed`, health `cec_return_failed`). Rejoue l’annonce sûre une fois seulement sur la séquence exacte de la TV ; jamais périodique ni de réveil. 0.7.4 : après une reprise `announced` seulement, maintien neutre `POLL` vers la TV toutes les 15 s (`cec_return_keepalive`, opt-out `OPENTV_CEC_RETURN_KEEPALIVE=0`), arrêté dès que la TV ou une autre source reprend la main. Détails : §« Télécommandes » et `CEC_COMPATIBILITY.md`. |
| `opentv-cec-follower.service` | suiveur HDMI-CEC exclusif minimal (0.7.6, module `cecfollower`, `opentv-pi cec-follower`) : service `opentv` long (groupe `video` seulement), **aucune capacité** (`INITIATOR|EXCL_FOLLOWER` et l'émission n'en exigent pas), `PrivateNetwork`, `IPAddressDeny=any`, `AF_UNIX`, `DeviceAllow` CEC seulement, mémoire/tâches bornées ; échec véridique = sortie 78 (`failed`, health `cec_follower_failed`) ; accès refusé (course udev/`DeviceAllow` au démarrage) ou erreur interne = sortie 1 transitoire, relancée toutes les 10 s sans limite de démarrages (ordonné après `opentv-kiosk.service`). Répond seulement aux demandes de la TV : `REPORT_POWER_STATUS` « on » à `GIVE_DEVICE_POWER_STATUS`, une `ACTIVE_SOURCE` à un `SET_STREAM_PATH` exact vers l'adresse de la boîte, `FEATURE_ABORT` aux autres messages dirigés ; aucun POLL, jamais de réveil ni d'émission périodique. Repli/rollback : `OPENTV_CEC_FOLLOWER=0`. Détails : §« Télécommandes » et `CEC_COMPATIBILITY.md`. |

Fichiers système dédiés (manifeste, sauvegarde d'un éventuel fichier existant, retirés/restaurés par `uninstall.sh`) :
`/etc/systemd/logind.conf.d/opentv-kiosk.conf` (touches Power, Reboot, Suspend, Hibernate **ignorées** par logind :
la touche Power d'une télécommande USB ou de la TV par CEC — `KEY_POWER` — éteindrait sinon la boîte ; effectif au
prochain redémarrage) et la politique Chromium `opentv-kiosk.json` installée dans `/etc/chromium/policies/managed/` et
`/etc/chromium-browser/policies/managed/` (le chemin lu par le Chromium de Raspberry Pi OS est à confirmer sur la Pi).
Les dossiers créés pour eux sont notés (`/var/lib/opentv-install/created-dirs.list`) et retirés s'ils sont vides ; un
dossier livré par la distribution n'est jamais supprimé. Aucune de ces règles ne touche aux 7 touches de navigation.

Télécommande — trois niveaux, dans cet ordre de priorité :

1. **Télécommande de la TV par HDMI-CEC (priorité 1, validée sur la Samsung terrain)** — `opentv-cec.timer` → `opentv-pi
   cec-bootstrap` (oneshot `opentv`, sans capacité ni réseau, budget 40 s). Énumère `/dev/cecN`, ne retient que le
   pilote `vc4` et le premier adaptateur dont l'adresse physique est valide (HDMI branché ; jamais d'adresse en dur).
   Déclare Playback « OpenTV » seulement si l'adaptateur est vierge (configuration étrangère jamais remplacée, la nôtre
   jamais réécrite). **Une seule activation par démarrage de la boîte** (`OPENTV_CEC_BOOT_ANNOUNCE=1`, défaut) : sans
   `<Active Source>`, la Samsung terrain ne transmet plus les touches au Pi après un redémarrage. Dans les 240 s qui
   suivent le boot (`/proc/uptime`), HDMI branché et adresse logique obtenue, la minuterie demande l'état
   d'alimentation ; TV déjà allumée ⇒ `<Active Source>` puis `<Menu Status>`, une fois, quelle que soit la source
   active annoncée par la TV — **jamais `<Image View On>` ni aucune commande de réveil/alimentation** (refusées par le
   code avant tout lancement de `cec-ctl`). TV en veille/inconnue ⇒ rien d'autre (jamais de réveil), nouvel essai au passage
   suivant tant que la fenêtre est ouverte. Le témoin `/run/opentv-cec/announced.json` (lié au `boot_id`, tmpfs) n'est
   écrit qu'après succès ; ensuite aucun passage de minuterie ni redémarrage de service n'émet plus rien, donc Samsung
   Home et les applications natives ne sont jamais interrompus. Hors fenêtre, `boot_id`/uptime illisible ou dossier
   d'état non inscriptible ⇒ aucune annonce automatique. La touche CEC Select arrive en `KEY_OK`, qui n'a ni symbole XKB ni code Chromium
   (perdue dans le kiosque) : si la table du noyau contient encore cette valeur par défaut, elle devient `KEY_ENTER`
   (volatile, réappliquée à chaque passage ; une valeur personnalisée n'est jamais touchée). Exit (souvent « Retour »)
   arrive en `XF86Close` → `Close`, géré par la page. Aucun démon ne lit ni n'injecte de touches. La touche Power de la
   TV (`KEY_POWER` côté boîte) est ignorée par logind (drop-in ci-dessus).
   - Vérifier : `sudo /opt/opentv/bin/opentv-pi cec` (lecture seule) → `configuration: "ours"`,
     `logical_address_claimed: true`, `select_key: "enter"`, `announced_this_boot: true` ; `journalctl -b -u
     opentv-cec` → un passage `"announce":{"result":"boot_done",…}`, puis `"already_this_boot"` /
     `"boot_window_passed"` sans aucune émission.
   - **Réactivation explicite — récupération administrateur/terrain** (après un débranchement HDMI, une TV allumée
     après la fenêtre, ou un essai terrain ; la TV, déjà allumée, passe sur l'entrée OpenTV ; même séquence que
     l'annonce de démarrage : `<Active Source>` + `<Menu Status>`, jamais `<Image View On>`) :
     `sudo /opt/opentv/bin/opentv-pi cec --activate` (démarre
     `opentv-cec-announce.service` sous le compte `opentv`, puis relit l'état ; `activation.ok: true` seulement si le
     témoin de ce démarrage (même `boot_id`) a été réécrit par une annonce transmise, sinon `ok: false` et
     `"result":"no_announcement"` — unité sautée sans `/dev/cec*`, amorçage désactivé, HDMI débranché… ; équivalent :
     `sudo systemctl start opentv-cec-announce.service`), journal : `journalctl -u opentv-cec-announce.service -n 20
     --no-pager`. Si un passage de la minuterie tient le verrou plus de 15 s, la réactivation échoue avec
     `"result":"busy"` et la note « réessayer dans une minute » (aucune émission, aucune sortie système). Ignore le témoin de démarrage, refusée sans autre émission si la TV ne répond pas « allumée »
     (`tv_not_on`) : jamais de réveil, même forcé. `OPENTV_CEC_WAKE_TV` n'existe plus (ignorée si présente). Aucune
     annonce automatique : `OPENTV_CEC_BOOT_ANNOUNCE=0`. Désactiver la déclaration : `OPENTV_CEC_BOOTSTRAP=0`. Retour arrière (fait par `uninstall.sh`) : `sudo /opt/opentv/bin/opentv-pi
     cec-bootstrap --release` (efface seulement « OpenTV », rétablit `KEY_OK`).
   - Les six gestes Samsung et l'aller-retour Home Samsung → OpenTV sont prouvés. Le protocole multimarque, les codes
     observés et les gates de reboot/alimentation sont dans [CEC_COMPATIBILITY.md](CEC_COMPATIBILITY.md).
   - **Retour depuis une application native Samsung (YouTube…) — reprise automatique (0.7.3,
     `opentv-cec-return.service`)**. Capture réelle : en ouvrant YouTube, la TV diffuse `ACTIVE_SOURCE` 0.0.0.0 ; en
     le quittant, elle diffuse `ROUTING_CHANGE` 0.0.0.0 → adresse de la boîte puis `SET_STREAM_PATH` vers cette
     adresse ; OpenTV redevient visible mais **plus aucune touche** n'arrive. `sudo opentv-pi cec --activate` (sans
     libération ni nouvelle réclamation de l'adresse logique) a rétabli la télécommande, confirmé par Alex. Depuis
     0.7.3, un moniteur CEC **passif** (`cec-ctl -d <adaptateur> -s -r -m`, mode moniteur du noyau : capacité
     `CAP_NET_ADMIN` seule, réseau privé, groupe `video` seulement, aucune touche lue, consommée ni produite) rejoue
     cette même annonce **une fois** quand la TV émet elle-même, dans l'ordre : `ACTIVE_SOURCE` 0.0.0.0 (application
     native, ≤ 12 h avant), `ROUTING_CHANGE` 0.0.0.0 → l'adresse physique lue de l'adaptateur, puis `SET_STREAM_PATH`
     vers cette adresse (≤ 5 s après). Après 1,5 s de calme : verrou `/run/opentv-cec/lock` (attente ≤ 10 s, sinon
     `busy`), relecture de l'adaptateur (configuration OpenTV, même adresse), question d'alimentation, puis
     `<Active Source>` + `<Menu Status>` seulement si la TV répond « allumée » — jamais `<Image View On>`,
     `<Text View On>` ni réveil. Adaptateur et adresse découverts dynamiquement (aucune constante `1.0.0.0`/`cec0`).
     Relecture finale de la reprise (0.7.4) : après le verrou et la question d'alimentation (TV vue allumée), juste
     avant l'`ACTIVE_SOURCE` de la reprise, toutes les lignes déjà reçues par le moniteur sont relues sans attendre (mêmes
     règles d'arrêt que le maintien ci-dessous) : une `ACTIVE_SOURCE` (application native rouverte, autre source), un
     `STANDBY`, un routage ailleurs, une perte, une trame invalide ou un événement d'état arrivés pendant ces attentes
     annulent la reprise (`"result":"cancelled"` + `reason`) — rien d'autre n'est émis, le maintien n'est pas armé, ni le
     délai anti-doublon ni le quota ne sont consommés (un vrai retour ultérieur est repris normalement) ; trame encore
     incomplète (`frame_pending`), fin du moniteur (`monitor_end`, fin rendue aussitôt) ou plus de 4096 lignes
     (`drain_overflow`) ⇒ annulée aussi. Sans relecture installée par le moniteur (appel hors du service), reprise et
     `POLL` refusent (`drain_unavailable`). `cec --activate` et l'annonce de démarrage, sans moniteur, sont inchangés.
     Limite honnête, fenêtre résiduelle : une trame émise par la TV pendant le lancement même du cec-ctl de l'annonce
     (quelques dizaines de ms), ou pas encore écrite par le moniteur, peut encore la précéder ; aucune lecture CEC ne la
     ferme (gate terrain : YouTube rouvert aussitôt après un retour, sans vol de source).
     **Rien n'est émis** pour : une autre source (autre `ACTIVE_SOURCE`, routage vers une autre adresse),
     Samsung Home seul (aucun message CEC), un ordre ou un délai différent, une séquence incomplète, une sortie `cec-ctl`
     incohérente/coupée/trop longue, une perte de messages annoncée par le noyau, un redémarrage du moniteur ou du
     service (état vide : une séquence à moitié vue ne déclenche rien), des touches déjà reçues ou une autre annonce
     pendant le délai de calme. Allers-retours rapides (YouTube ↔ OpenTV) : seule une annonce **transmise** consomme
     le délai anti-doublon de 5 s et le quota de 30 par heure ; un retour exact pendant ces 5 s est **reporté** à leur
     fin (touches ou autre annonce entre-temps ⇒ annulé), jamais perdu ; `busy`, refus ou échec ne bloquent pas le
     retour suivant ; toutes tentatives confondues, au plus 60 par heure (borne du bus) : `cancelled`, `busy`, refus et
     échecs comptent dans le plafond de 60 tentatives/h, mais ni dans le délai anti-doublon de 5 s ni dans le
     quota de 30 annonces/h. Le témoin de l'annonce de démarrage n'est ni lu ni écrit (`cec --activate` et l'annonce
     unique de démarrage sont inchangés). Journal :
     `journalctl -u opentv-cec-return` → `"event":"cec_return_ready"` (une fois par moniteur, seulement après
     l'événement initial du noyau avec l'adresse physique et le masque attendus ; rien n'est armé avant), puis
     `"event":"cec_return_recovery","result":"announced"` (ou `refused_tv_not_on`, `busy`, `failed`, `adapter_changed`,
     `cooldown_deferred`, `rate_limited`, `cancelled`, `drain_unavailable`), jamais la sortie brute du bus ni de cec-ctl. **`announced` prouve la
     transmission acquittée de `<Active Source>`, pas la reprise des touches** : celle-ci reste un gate terrain.
     cec-ctl 1.22.1 sortant avec 0 même quand le message n'est pas transmis, `announced` (comme `boot_done` et
     `cec --activate`) exige la sortie exacte fusionnée stdout+stderr d'un `ACTIVE_SOURCE` transmis depuis notre adresse
     logique (en-tête, message, ligne `Sequence`, rien d'autre) ; un statut `Tx, Error`/`Not Acknowledged` ou un texte
     parasite donne `"result":"failed"` avec un code stable `tx` (`tx_error`, `nack`, `unverified`…), sans `MENU_STATUS`
     ni témoin ni maintien.
     **Échec véridique** : la sortie d'erreur de cec-ctl est lue (bornée, jamais journalisée) et classée
     (`monitor_refused`, `open_failed`, `device_disconnected`, `stderr_unclassified`) ; refus du mode moniteur
     (cec-ctl l'écrit puis sort avec 0), cec-ctl absent, adaptateur illisible ou 3 échecs consécutifs avant
     `cec_return_ready` ⇒ `"event":"cec_return_failed"`, sortie 78 (`RestartPreventExitStatus=78`) : l'unité passe
     `failed` (jamais `active` sans surveiller) et `opentv-pi health` avertit `cec_return_failed`. Changement d'état
     attendu de l'adaptateur (TV éteinte/rallumée, HDMI, réclamation en cours — y compris un événement initial
     discordant avant « prêt ») : jamais compté vers la sortie 78 ; découverte relue toutes les 2 s pendant 60 s puis
     toutes les 5 s jusqu'au prochain `cec_return_ready` (jamais d'attente aveugle de 30 s) ; adaptateur absent ⇒
     service actif en attente explicite (`cec_return_waiting`, `"rediscover":true`), jamais « prêt ». La même
     discordance 10 fois de suite sur le même adaptateur lu ⇒ `adapter_state_inconsistent`, sortie 78. Seul un arrêt
     inattendu après « prêt » suit le palier 5 s → 300 s (`StartLimitBurst=5`/10 min pour un plantage). `install.sh` fait `systemctl reset-failed`
     avant de la redémarrer. Désactiver : `OPENTV_CEC_RETURN_RECOVERY=0`.
   - **Maintien neutre après la reprise (0.7.4)** — terrain Samsung du 2026-10-31 : la séquence exacte est bien
     détectée et `"result":"announced"` rend les touches, mais la TV cesse de les transmettre après quelques secondes
     à minutes (même après `cec --activate`). Un répondeur `<Report Power Status>` et une libération/réclamation +
     annonce n'y changeaient rien ; un `cec-follower` complet gardait la télécommande vivante, et la capture a isolé son
     seul apport utile : un `<Poll>` neutre vers la TV toutes les ~15 s (canari `cec-ctl -d /dev/cec0 -s -t 0 -P` seul,
     six touches > 5 min, confirmé par Alex). Distinction : **`announced` rétablit, le POLL neutre maintient**. Après
     — et seulement après — une reprise `announced` de ce moniteur (prêt conforme + séquence exacte), le service arme
     en mémoire un `POLL` (un octet, aucun opcode : ni annonce, ni réveil, ni alimentation, ni prise de source) vers
     l'adresse logique 0 : premier envoi au moins 15 s après la fin de l'annonce, puis au moins 15 s après la fin de
     chaque `POLL` réellement émis — **jamais deux POLL à moins de 15 s sur le bus**, même quand l'attente du verrou
     `/run/opentv-cec/lock` (≤ 3 s, sinon arrêt) retarde une sonde ; avant chaque `POLL` dû, toute ligne déjà reçue du
     moniteur est lue sans attendre (une `ACTIVE_SOURCE` déjà arrivée désarme avant toute émission) ; relecture de
     l'adaptateur surveillé (le nôtre : vc4, Playback « OpenTV », même adresse physique, même masque logique) ; puis,
     juste avant l'émission — après l'attente du verrou et la relecture de l'adaptateur, verrou tenu —, nouvelle
     lecture non bloquante des lignes déjà reçues (mêmes règles d'arrêt) : une `ACTIVE_SOURCE`, un `STANDBY`, un
     routage ailleurs, une perte ou un événement d'état arrivés pendant ces attentes annulent ce `POLL` et arrêtent le
     maintien ; trame encore incomplète ⇒ `frame_pending`, plus de 4096 lignes ⇒ `drain_overflow` (annulé, arrêté) ;
     seule une trame écrite pendant le lancement même de cec-ctl peut encore le précéder ; argv figé
     `cec-ctl -d <adaptateur> -s -t 0 -P`. Un redémarrage du service ou du
     moniteur ne l'arme jamais. Arrêt immédiat : toute `ACTIVE_SOURCE` reçue (TV/application native 0.0.0.0, autre
     source), routage ou `SET_STREAM_PATH` vers une autre adresse, `STANDBY`, `INACTIVE_SOURCE`, perte de messages,
     trame incohérente ou ligne inconnue, événement d'état de l'adaptateur, fin du moniteur, POLL non acquitté ou en
     échec, verrou occupé, adaptateur/adresse logique changés, reprise suivante non annoncée. Samsung Home (aucune
     trame), les touches et le trafic ordinaire ne l'arrêtent pas et ne déclenchent jamais d'annonce (pendant Home, le
     `POLL` neutre continue : c'est la seule émission, jamais d'annonce ni de reprise de la source) ; jamais
     d'`ACTIVE_SOURCE`, de `MENU_STATUS` ni de question d'alimentation périodiques ; une autre entrée HDMI n'est jamais
     reprise ; une TV éteinte n'est jamais réveillée. Journal `"event":"cec_return_keepalive"` : `armed`, `active`
     (première sonde puis une ligne par heure au plus), `disarmed` + raison stable — jamais une ligne par POLL ni de
     donnée brute. Un POLL acquitté est une preuve de **transport** seulement : les six touches visibles restent la
     seule preuve. Désactiver le maintien seul : `OPENTV_CEC_RETURN_KEEPALIVE=0` dans `/etc/opentv/opentv.env`, lu au
     démarrage du service seulement : l'appliquer par `sudo systemctl restart opentv-cec-return.service` (un maintien
     déjà armé s'arrête avec le moniteur ; aucun POLL ensuite).
     Preuve terrain (2026-10-31 ~16:08, production 0.7.3 + canari POLL manuel) : POLL acquittés toutes les 15 s
     (séquences 711–718), adaptateur sain (le nôtre, PA 1.0.0.0, masque 0x10), mais la télécommande ne pilotait
     plus OpenTV et aucun retour exact n'était survenu depuis 14:37:48 ; `sudo /opt/opentv/bin/opentv-pi cec
     --activate` (annonce sûre) a rétabli immédiatement. Un POLL acquitté maintient un renvoi des touches
     existant mais ne restaure pas un renvoi déjà perdu : des POLL vus sur le bus avant une reprise `announced`
     n'arment jamais le maintien et ne valent jamais reprise ; la seule restauration automatique reste l'annonce
     unique déclenchée par la séquence exacte de la TV (sinon `cec --activate`), jamais d'annonce périodique.
   - **Suiveur CEC exclusif minimal (0.7.6, `opentv-cec-follower.service`)**. Terrain : la Samsung cesse parfois
     d'émettre les touches après 30 s à 5 min alors que les POLL sont acquittés et les services sains ; sans suiveur,
     le noyau répond `FEATURE_ABORT` à `GIVE_DEVICE_POWER_STATUS` (0x8f) ; après une extinction/rallumage rien ne
     rétablit l'entrée avant `cec --activate` ; un `cec-follower -m -s` complet maintenait les touches. Le service
     dédié (le moniteur textuel `opentv-cec-return` reste inchangé) ouvre l'adaptateur vc4 découvert dont la
     configuration est la nôtre (Playback « OpenTV ») en `INITIATOR|EXCL_FOLLOWER` (0x21, relu ; jamais passthrough),
     par ioctl directs, sans `CAP_NET_ADMIN` ni aucune capacité, sans jamais réclamer d'adresse ni toucher
     `ALLOW_RC_PASSTHRU` (le noyau continue de produire les touches). Adresse physique, adresses logiques et masque
     sont relus à chaque événement et juste avant chaque émission. Réponses, seulement à une demande reçue :
     `GIVE_DEVICE_POWER_STATUS` dirigé vers notre adresse logique ⇒ exactement `REPORT_POWER_STATUS` « on » en < 1 s
     (plus aucun `FEATURE_ABORT` automatique du noyau) ; `SET_STREAM_PATH` diffusé par la TV vers **notre** adresse
     physique, longueur exacte ⇒ exactement une `ACTIVE_SOURCE` (aucun `MENU_STATUS`) — autre adresse, trame
     malformée, autre émetteur ou adaptateur qui bouge ⇒ rien ; autre message dirigé ⇒ `FEATURE_ABORT`
     « unrecognized » (comme le noyau seul), jamais pour `FEATURE_ABORT`, les touches (UCP/UCR) ni les messages de
     diffusion ; aucune réponse aux autres diffusions ; un opcode que le noyau traite lui-même (9f ff 46 8c a5 83)
     reçu quand même ⇒ échec fermé (78). Jamais `IMAGE_VIEW_ON`, `TEXT_VIEW_ON`, `STANDBY`, question
     d'alimentation, POLL, annonce périodique ni réclamation : liste blanche des trois trames vérifiée juste avant
     chaque émission. TV éteinte/rallumée : même descripteur, relecture immédiate à chaque événement d'état (aucune
     scrutation), « prêt » (`cec_follower_ready`) dès la réclamation du noyau pour ne pas manquer la demande de
     retour ; **aucune annonce sur simple HPD** : si la TV ne demande rien, OpenTV reste passif (récupération
     manuelle inchangée : téléphone, `cec --activate`). Configuration devenue étrangère ⇒ mode rendu (le noyau
     reprend ses abandons automatiques) et redécouverte ; adaptateur retiré ⇒ réouverture après 0,2 s puis 1/2/5 s.
     Bornes : un seul propriétaire `EXCL_FOLLOWER` (jamais volé : `exclusive_follower_busy`, 78 si persistant ; un
     `cec-follower` de diagnostic ne peut pas tourner en même temps), verrou partagé `/run/opentv-cec/lock` exigé
     pour `ACTIVE_SOURCE` et `FEATURE_ABORT` (attente ≤ 0,4 s, sinon `lock_busy`, rien émis) — jamais attendu pour
     `REPORT_POWER_STATUS`, qui répond donc même pendant que `opentv-cec.service` tient le verrou (adresse relue et
     liste blanche quand même) ; accès refusé à l'ouverture (EACCES/EPERM) ⇒ sortie 1 relancée, jamais 78 ;
     résultats d'émission attendus ≤ 64, perdus comptés (`tx_result_lost`) ; demande de plus de 0,8 s ignorée, ≤ 10 émissions/s et 120/min, `ACTIVE_SOURCE`
     espacées d'au moins 2 s et ≤ 30/h, jamais de réémission après un NACK. Avec le suiveur actif, **aucun POLL** :
     le maintien 0.7.4 (`OPENTV_CEC_RETURN_KEEPALIVE`) est ignoré ; la reprise sur séquence exacte reste en repli
     (notre `ACTIVE_SOURCE` déjà émise l'annule, une seule annonce). Annonce unique de démarrage et `cec --activate`
     inchangés. Journal sobre : `cec_follower_start`/`held`/`ready`/`waiting`/`released`, chaque `SET_STREAM_PATH`
     servi ou refusé (`cec_follower_reply`, `cec_follower_reply_ack` avec `e2e_ms`), statistiques horaires si elles
     changent ; jamais d'octets bruts. Gate terrain : `OPENTV_CEC_FOLLOWER=canary` (même comportement, une ligne
     `cec_follower_rx`/`cec_follower_tx` par demande, y compris chaque demande non servie avec sa raison —
     `action: skip`, `reason` `rx_not_ready`/`stale`/`rate_limited`/`duplicate_request`/`lock_busy`/`adapter_churn`/
     `tx_*` —, ≤ 600/h, rien de périodique ; relevé `cec_follower_stats` final à chaque arrêt, SIGTERM compris). Repli/rollback :
     `OPENTV_CEC_FOLLOWER=0` dans `/etc/opentv/opentv.env` puis
     `sudo systemctl restart opentv-cec-follower.service opentv-cec-return.service` (comportement 0.7.5, maintien POLL
     de nouveau possible) ; retour à une version sans ce module : le suiveur s'arrête seul au réveil suivant, avant
     de traiter quoi que ce soit (`cec_follower_uninstalled`, rien émis), mode rendu.
   - **Récupération si la télécommande de la TV est inerte** (TV allumée après la fenêtre de démarrage, HDMI
     rebranché, retour depuis une autre source…) : beaucoup de TV, dont la Samsung terrain, n'envoient les touches
     qu'à la **source active** déclarée par OpenTV. **Choisir l'entrée HDMI OpenTV ne suffit donc pas forcément** :
     hors du retour d'application native ci-dessus, OpenTV ne répond pas encore aux demandes de la TV. Dans l'ordre :
     1. **utilisateur** : la télécommande téléphone appairée (QR de la colonne de droite) pilote OpenTV sans CEC ;
     2. **administrateur / terrain** : `sudo /opt/opentv/bin/opentv-pi cec --activate` (TV déjà allumée).
   - **Lacunes connues (évolutions futures, non implémentées)** : (a) aucune action utilisateur « Afficher OpenTV »
     (téléphone appairé, future télécommande USB) ne déclenche encore cette réactivation bornée sans terminal ;
     (b) OpenTV ne répond pas à `<Request Active Source>`, ni à un `<Set Stream Path>` isolé (sans la séquence exacte
     de retour d'application native décrite ci-dessus). Tant que les six touches ne sont pas prouvées sur la TV, le
     téléphone reste le repli.
2. **Téléphone (repli immédiat)** — sans terminal, sans adresse, jeton ni code à copier. À la fin de la configuration
   (Ethernet/Wi-Fi gardé), la page « C'est prêt » du téléphone propose « Utiliser ce téléphone comme télécommande » (un
   toucher, puis « Oui ») ; après un nouveau Wi-Fi choisi depuis le Wi-Fi temporaire « OpenTV-… », la page explique
   que le téléphone doit revenir sur le Wi-Fi habituel (le même que la TV) puis scanner le QR de la TV. L'accueil de
   la TV réserve **une colonne à droite** au QR « Télécommande » (jamais par-dessus les cartes, prouvé à 1920×1080 en
   Chromium réel) ; il reste affiché même après un appairage (« Ajouter un téléphone » : un téléphone perdu se
   remplace sans aucune touche), avec « Même Wi-Fi que la TV ». Aucune adresse n'est affichée en texte sur la TV.
   - **Appairage : QR seulement.** Secret aléatoire de 256 bits en mémoire (jamais écrit, jamais journalisé), qui
     tourne toutes les 5 min et aussitôt après chaque appairage réussi. Ouvrir le lien (GET) n'appaire jamais et ne
     compte aucun essai ; seul le bouton « Oui, utiliser ce téléphone » (POST) appaire. Aucun code court : rien à
     deviner. Erreurs limitées à 5 par IP / 10 min (bruit seulement).
   - **Adresse :** le serveur écoute sur l'adresse LAN actuelle (jamais `0.0.0.0`) et est relancé si elle change. Le QR
     vise `http://<nom d'hôte>.local:8082/r?p=…` quand ce nom se résout par mDNS (avahi/nss-mdns) **exactement** vers
     cette adresse (vérifié en tâche de fond toutes les 60 s ; conflit de nom ⇒ non) : le cookie du téléphone survit
     alors à un changement d'adresse DHCP. Sinon (avahi absent, conflit, `OPENTV_REMOTE_MDNS=0`) : repli sur l'adresse
     LAN liée, seulement dans le QR. `Host` accepté : cette adresse ou ce nom exact, avec le port ; loopback, adresse
     publique, autre IP privée, autre nom ⇒ 421. Pairs : IPv4 privées hors boucle locale.
   - **Session :** jeton 256 bits en cookie `HttpOnly` `SameSite=Lax`, **stable** jusqu'à 30 jours d'inactivité ou la
     révocation (aucune rotation : ni réponse perdue ni refus CSRF ne déconnectent le téléphone). Seule son empreinte
     SHA-256 est stockée (`/var/lib/opentv/remote.json`, 0600, écrit hors des verrous) ; 4 téléphones au plus (le moins
     récemment utilisé est oublié). L'inactivité n'est jugée qu'entre deux heures **synchronisées** (NTP, témoin
     `/run/systemd/timesync/synchronized`) : heure reculée ou pas encore synchronisée au démarrage ⇒ aucun téléphone
     n'est jamais oublié.
   - **Requêtes :** pages en `Referrer-Policy: same-origin` (en-tête et `<meta>`), pour que les vrais navigateurs
     envoient l'`Origin` des formulaires ; `Origin` doit valoir exactement `http://<Host>` ; `Origin: null` est
     **toujours** refusé (403) ; sans `Origin`, `Sec-Fetch-Site`/`Referer` doivent être cohérents ; jeton CSRF par
     téléphone. Pavé : Haut, Bas, Gauche, Droite, OK, Retour, Accueil — rien d'autre (ni volume ni marche/arrêt, ni
     URL, ni texte, ni shell). Fonctionne **sans JavaScript** (vrais formulaires POST, prouvé en Chromium réel JS
     désactivé : confirmation, touches, oubli) ; `remote.js` évite seulement le rechargement. Zoom laissé libre. Astuce
     « ajouter à l'écran d'accueil » sur le pavé. 10 touches/s par téléphone, 20/s par IP, 4 connexions simultanées par
     IP ; file vers la TV de 16 touches périmées après 3 s (jamais rejouées), lue par une longue requête loopback
     bornée (8 s, 2 attentes) ; la clé TV et l'API kiosque ne sont jamais exposées au téléphone.
   - Révoquer : TV → Réglages → « Oublier les téléphones », ou « Oublier ce téléphone » sur le pavé. Désactiver :
     `OPENTV_REMOTE_ENABLED=0`.
   **HTTP en clair sur le LAN : prototype.** Aucun certificat propre à l'appareil n'existe ; ne rien présenter comme
   HTTPS. Le cookie n'est donc pas `Secure` ; l'ajout d'un domaine/certificat par appareil n'exigera que l'origine
   publique et le drapeau `Secure` (l'API, le CSRF et le contrôle d'origine restent identiques).
3. **Télécommande USB 2,4 GHz / clavier (dernier recours, accessoire)** — aucune configuration. `ui/keys.js`
   normalise flèches (`ArrowUp`/`Up`…), OK (`Enter`, Entrée du pavé, `Select`, `Accept`), Retour (`Escape`,
   `Backspace`, `BrowserBack`, `GoBack`, `Close`, `Exit`), Accueil (`BrowserHome`, `Home`, `GoHome` : retour au début),
   avec repli sur les anciens `keyCode`. Touches média : aucune action OpenTV aujourd'hui (pas de lecteur), non
   captées. Les touches de navigation du navigateur et le bouton « précédent » d'une souris-télécommande ne quittent
   jamais `/tv` (ni la page de secours).

Dans tous les cas, l'écran QR de configuration reste piloté par le téléphone de configuration : aucune touche n'y agit.

Récupération : redémarrage du service ⇒ téléphones conservés (empreintes sur disque), page TV resynchronisée sans
rejouer d'anciennes touches ; redémarrage de la boîte ⇒ déclaration Playback et table `KEY_ENTER` réappliquées, une
seule annonce de source active si la TV est allumée (aucun réveil), téléphones conservés même si l'heure recule avant NTP ; nouvelle adresse DHCP ⇒ écoute relancée,
téléphone appairé par le nom `.local` conservé ; « Reconfigurer » ⇒ télécommande téléphone fermée jusqu'à la fin de la configuration ; `remote.json`
illisible ⇒ aucun téléphone autorisé (rescanner le QR) ; `uninstall.sh` sans `--purge` conserve les téléphones
appairés pour une réinstallation, `--purge` les efface.

Résolution : paramètre noyau `video=HDMI-A-1:1920x1080@60` (installé par `install.sh`, console et Plymouth) + mode
**exact** imposé dans Cage, au démarrage **et après chaque extinction/rallumage de la TV** (0.7.5).
Terrain Samsung du 2026-11-01 : après une nuit TV éteinte, l'accueil n'occupait plus que le quart supérieur gauche.
`/proc/cmdline` et `fb0` étaient toujours en 1920x1080, mais dans Cage `wlr-randr` montrait `HDMI-A-1` en
`3840x2160@30` (préféré, courant, échelle 1) alors que la surface Chromium restait en 1920x1080 : au rallumage, le
connecteur repasse « branché », wlroots recrée la sortie et Cage l'active au mode **préféré** de l'EDID. L'ancien
`wlr-randr --mode 1920x1080` lancé une seule fois par l'ouvreur ne couvrait pas ce rebranchement et était ambigu (le
premier 1920x1080 annoncé était 23,976 Hz). `wlr-randr --output HDMI-A-1 --mode 1920x1080@60Hz` rétablissait
aussitôt le plein écran. Correctif durable :
- `OPENTV_HDMI_MODE` (défaut `1920x1080@60`) est une cible **exacte** : largeur, hauteur, fréquence (±25 mHz, donc
  59,94 Hz ≠ 60 Hz) ; sans fréquence = 60 Hz exactement ; invalide = défaut (journal `display_mode_config_*`).
  `OPENTV_HDMI_OUTPUT` : `HDMI-A-1`/`HDMI-A-2`.
- L'ouvreur du kiosque (`opentv-kiosk-browser`, dans Cage, avant Chromium) appelle `opentv-display-mode apply` :
  quelques essais bornés (≤ 15 s, jamais bloquant), puis Chromium démarre dans le bon mode.
- `opentv-display-mode.service` (compte `opentv-kiosk`, seul propriétaire du socket Wayland de Cage) écoute les
  **uevents** DRM du noyau (socket netlink, groupe noyau, messages du seul noyau ; `select` **sans délai** tant que rien
  n'est prévu : aucune minuterie, aucune scrutation). Chaque `HOTPLUG=1` arme une rafale bornée de lectures
  `wlr-randr` (1 s, puis +1, +2, +4, +8, +8 s… pendant 30 s) qui laisse wlroots recréer la sortie ; au démarrage du
  service, même rafale sur 60 s (attente bornée du socket Wayland). Décision à chaque lecture : sortie absente (TV
  éteinte/débranchée), désactivée ou Wayland absent ⇒ rien ; mode courant = cible ⇒ rien (lecture seule) ; cible non
  annoncée par la TV ⇒ rien (`display_mode_unavailable`, jamais de mode fabriqué) ; sinon `wlr-randr --output
  HDMI-A-1 --mode 1920x1080@60.000Hz` (fréquence exacte annoncée) puis relecture : `display_mode_applied` (ou
  `display_mode_apply_failed` / `display_mode_apply_unverified`). Au plus 3 écritures **par branchement** (chaque
  uevent rouvre ce budget : 4 recréations de la sortie ou plus dans une même rafale sont toutes corrigées) et 6 par
  10 min, toutes rafales confondues (`display_mode_suppressed` au-delà). Si ce plafond de 10 min a retenu une
  correction et que la rafale finit hors cible, **une seule** vérification différée est programmée à l'instant où la
  fenêtre se libère (`display_mode_deferred`, aucune lecture d'ici là ; un nouveau branchement l'annule et ouvre une
  rafale ordinaire) : toute rafale finie se termine en `1920x1080@60`, sans jamais dépasser 6 écritures par 10 min.
  Jamais de duel : un compositeur qui refuse l'écriture épuise les 3 essais du branchement, puis plus rien jusqu'au
  branchement suivant. Journal JSON d'une ligne par changement d'état, au plus 30 lignes par 10 min
  (`display_mode_log_muted`). Le kiosque n'est pas redémarré, `opentv.service` non plus.
- Unité : tirée par `opentv-kiosk.service` (`Wants=`), ordonnée après lui, `PartOf=` (arrêtée/redémarrée avec lui),
  sans `[Install]`, `StartLimitIntervalSec=0` : chaque redémarrage du kiosque la redémarre aussi, une limite de
  démarrages la laisserait « start-limit-hit » après une série de plantages du kiosque (`RestartSec=10` et
  `RestartPreventExitStatus=78` gardés ; `install.sh` efface un ancien échec par `reset-failed`). Le kiosque garde `TTYReset=no TTYVHangup=no TTYVTDisallocate=no` et **aucun** `ExecStartPre` /
  `ExecStartPost` ; aucune dépendance à Plymouth (passage Plymouth → Cage inchangé). Bac à sable : `NoNewPrivileges`,
  `CapabilityBoundingSet=` vide, `ProtectSystem=strict`, `ProtectHome=read-only` (jamais `yes`, qui masquerait
  `/run/user` et donc le socket Wayland de Cage), `PrivateDevices`, `DevicePolicy=closed`,
  `RestrictAddressFamilies=AF_UNIX AF_NETLINK`, `IPAddressDeny=any`, `SystemCallFilter=@system-service`, mémoire et
  tâches bornées. Pas de `PrivateNetwork=` : les uevents du noyau n'atteignent pas un espace réseau privé. Netlink
  refusé ⇒ sortie 78, unité `failed` non relancée (l'ouvreur continue de corriger chaque démarrage de Cage).
- Santé : `opentv-pi health` liste `opentv-display-mode.service` ; kiosque actif sans ce moniteur ⇒ avertissement
  `display_mode_inactive` (sans renverser `ok`). `opentv-boot-check` exige le moniteur actif et lit le mode courant
  **en direct** dans Cage (`runuser -u opentv-kiosk … opentv-display-mode status`, lecture seule) : cible effective
  ⇒ OK, autre mode ⇒ ÉCHEC, TV éteinte ⇒ info. La cible y est lue dans `/etc/opentv/opentv.env` comme le fait
  systemd (guillemets `"…"`/`'…'` retirés) et la session de root (`XDG_RUNTIME_DIR=/run/user/0`, `WAYLAND_DISPLAY`)
  n'est jamais transmise. Diagnostic manuel, avec la même cible que l'unité (`OPENTV_HDMI_MODE` lu par systemd ;
  `sudo -u` le perdrait et vérifierait le défaut) :
  `sudo systemd-run --quiet --wait --pipe -p User=opentv-kiosk -p EnvironmentFile=-/etc/opentv/opentv.env /opt/opentv/bin/opentv-display-mode status`
  et `journalctl -u opentv-display-mode`.
- Retour à une version ≤ 0.7.4 par une réinstallation plus ancienne : l'ancien `install.sh` retire les fichiers de
  0.7.5 mais ne connaît pas ce moniteur. Filet : au premier réveil suivant (uevent ou vérification prévue), le
  moniteur constate que son module ou son lanceur a disparu et s'arrête proprement (`display_mode_uninstalled`, code 0,
  jamais relancé) sans plus rien écrire ; au repos il ne fait rien d'ici là. Arrêt immédiat, conseillé avant le
  retour : `sudo systemctl stop opentv-display-mode.service` (sans effet sur le kiosque). `uninstall.sh` de 0.7.5
  l'arrête et le désactive avec les autres unités.

Le produit reste volontairement en **1080p60** : la TV fait la mise à l'échelle. Le Pi 4 peut sortir un écran 4K60 sur
HDMI0 avec `hdmi_enable_4kp60=1`, mais au prix d'une fréquence GPU, d'une consommation et d'une température plus
élevées. Ce réglage n'améliore pas le décodeur de Chromium.

Vidéo validée pendant 30 min sur le Pi réel avec Chromium Raspberry Pi OS 155 lancé par `/usr/bin/chromium` (le
lanceur fournit `--use-angle=gles`) : une mire locale H.264 High@L4.2, 1920×1080, 60 i/s et 8 Mbit/s a gardé
`/dev/video10` ouvert pendant les 30 sondes, maintenu l'horloge H.264 entre 499 987 808 et 500 000 992 Hz et perdu au
plus 0,372 % des images (rapport final : 299 sur 113 504), avec `hvs_underrun=0`, température maximale 41,3 °C et
`get_throttled=0x0`. C'est donc un décodage V4L2 matériel réellement exercé, pas une inférence. Limite produit : H.264
matériel jusqu'à 1080p ; le bloc HEVC 4K60 du BCM2711 n'est pas exposé au Chromium non-ChromeOS, et VP9/AV1 restent
logiciels. Ne pas ajouter de drapeaux VA-API/V4L2 historiques, `--no-sandbox`, `--disable-gpu-sandbox` ou
`--disable-gpu`. Sources : [BCM2711](https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/computers/processors/bcm2711.adoc),
[configuration vidéo](https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/computers/configuration/audio-display.adoc),
[intégration Chromium RPi](https://github.com/RPi-Distro/chromium/issues/63).

Reprise de l'écran : la clé de la page TV change à chaque démarrage du service. Après un redémarrage, l'API répond
`403 {"error":"tv_key"}` ; la page sonde `/tv` puis se recharge (attente 2 s, 4 s, 8 s), au plus **3 fois par
10 min** (journal en `sessionStorage`), puis affiche « Redémarre la boîte OpenTV si cela dure ». Si la sonde échoue
(service pas encore prêt), l'attente double à chaque échec jusqu'à 60 s (≤ 6 sondes la première minute, prouvé en
Chromium headless). Tout autre refus
(compte non autorisé, service arrêté) n'entraîne aucun rechargement : « Reconnexion… ». L'écran rappelle discrètement
que les applis Samsung (YouTube, Netflix…) restent sur la TV.

Navigation de l'accueil (retour terrain) : ↑ remonte d'une rangée en gardant la colonne mémorisée de cette rangée, ↓
descend ; seul ↑ depuis la **première** rangée mène aux Réglages ; dans une fiche ouverte, ↑ et ↓ sont consommés sans
effet (jamais de saut vers Réglages depuis un film ; Retour ferme la fiche sur la même carte) ; Retour remonte aussi
d'une rangée. L'en-tête affiche « Connectés : … » = identités réellement installées (jamais une simple autorisation). OK sur une carte ouvre sa fiche (J'aime, Pas pour moi, Déjà vu, À voir plus tard, Pas ce soir). « Regarder » n'y
figure (en premier) que si la lecture est réellement possible : source approuvée, lecture promue sur le terrain,
contrôleur et aide des touches joignables (§6 bis) ; sinon aucun bouton factice n'est affiché.

## 5. QR de configuration

1. La TV affiche « Bienvenue ! Configurons ta TV » et un QR (valable 10 min, **une seule fois**, 5 essais de
   **soumission** ; ouvrir/rafraîchir le formulaire (GET), même avec un mauvais code, n'use aucun essai).
2. Le téléphone ouvre un **assistant en 3 étapes** (rendu par le serveur, utilisable sans JavaScript ; `setup.js`
   de même origine ajoute seulement « Afficher » le mot de passe et l'anti double envoi) :
   1. « Quel est ton Wi-Fi ? » : grandes cartes des réseaux proches (`nmcli -t -f SSID,SIGNAL,SECURITY device wifi
      list --rescan no`, argv fixe sans shell, seulement avec un jeton valide ; WPA personnel uniquement, SSID
      validés, doublons fusionnés, 8 au plus, cache 20 s, au plus une exécution par 5 s, une à la fois), « Mon Wi-Fi
      n'est pas dans la liste » (nom + réseau masqué) ou « Garder le câble / le Wi-Fi actuel » ;
   2. mot de passe (un seul champ) + « Connecter la TV ». Case facultative, **décochée** : « Laisser Muse apprendre
      de mes goûts » (= avis). « Plus d'options » : nom de la TV (« Salon »), Hermit et Hermes (**aucun accès** par
      défaut ; voir seulement / voir + avis / tout). Une reconfiguration reprend la politique enregistrée ;
   3. « C'est prêt » / « Regarde la TV ».
   Les étapes 1→2 sont des GET (jeton jamais consommé, au plus 4 champs, jamais de mot de passe) ; seul le POST
   final porte `name/net/ssid/psk/hidden/agent_*`. Après une erreur, l'étape fautive est réaffichée sans le mot de
   passe.
3. Le mot de passe Wi-Fi part dans un job 0600 consommé une fois par le helper root, puis seulement dans le profil
   NetworkManager candidat (`opentv-wifi-candidate.nmconnection`, root 0600, `autoconnect=false`), promu en
   `opentv-wifi.nmconnection` seulement après connexion réussie. Jamais en argv, en journal, sur la TV, ni dans un
   résultat. Refusé ou délai dépassé ⇒ candidat supprimé, **ancien `opentv-wifi` intact et remonté** (ou hotspot
   rétabli en configuration hors ligne), nouveau QR.
   **Limite** : le formulaire est servi en **HTTP non chiffré** sur le réseau local (pas de certificat possible pour
   une adresse locale sans avertissement). Par Ethernet, le mot de passe Wi-Fi saisi traverse le LAN en clair : ne
   configurer que depuis un réseau local de confiance (ou le Wi-Fi temporaire OpenTV, WPA2 à clé aléatoire affichée
   sur la TV). Un jeton faux ne consomme aucun essai (seul le bon jeton avec un formulaire invalide compte) ; les
   jetons faux sont limités à 30/min par adresse IP (429).
4. Ensuite le port 8081 se ferme et la TV affiche « Pour toi ». Reconfigurer : tuile « Réglages → Reconfigurer » à
   l'écran, ou `sudo /opt/opentv/bin/opentv-pi setup reset`.

### 5 bis. Réglages → « Gérer les assistants » (sans refaire la configuration)

Action dédiée, distincte de « Reconfigurer » : **ni Wi-Fi, ni nom, ni hotspot, ni job réseau, ni étape de première
mise en route**. La ligne affiche deux nombres distincts : « Autorisés : N · Connectés : M ».

1. TV : Réglages → « Gérer les assistants » → « Droits des assistants » (l'autre ligne, « Muse », ouvre la connexion
   guidée du §5 ter) → confirmation (« Non » au focus par défaut ; Retour = un niveau) → « Oui, afficher le QR ». La feuille Réglages montre un QR dédié (la colonne « Télécommande » est masquée : un seul
   QR à l'écran) ; OK sur « Annuler », Retour ou Accueil annulent sans rien changer.
2. Téléphone (même Wi-Fi), 3 étapes courtes rendues par le serveur, **sans aucun script** :
   1. « Assistants de la TV » : pour Muse, Hermit et Hermes, deux lignes séparées — **Autorisé** (plafond choisi) et
      **Connecté** (identité réellement installée sur la boîte par l'administrateur, avec « actif il y a … » seulement
      après un vrai appel authentifié à l'Agent Port depuis ce démarrage) ; un choix par assistant, pré-rempli. Un
      assistant installé avec **plus** de droits que son autorisation (émis avec `--force`) est signalé et son choix
      par défaut est « Ne rien changer pour lui » : il n'est jamais réduit ni révoqué sans un choix explicite ;
   2. « Confirmer » : avant → après, avec la conséquence réelle (« Pas installé sur la boîte : cette autorisation ne
      le connecte pas », « Il perd tout de suite les droits retirés », « Il sera déconnecté ») ; « Oui, enregistrer »
      est le seul POST qui écrit ; « Terminer sans rien changer » si rien ne change ;
   3. « C'est enregistré » (chaque assistant marqué « Modifié » ou « Inchangé », état réel relu) ; la TV revient au
      début de l'accueil et affiche « C'est enregistré ! Assistants autorisés : N · connectés : M ». Les pages
      finales (enregistré, annulé, erreurs) portent leurs styles **en ligne** : l'écoute se ferme juste après la
      réponse, avant que le navigateur ne puisse demander `/static/setup.css`. Ces styles sont un sous-ensemble mot
      pour mot de `setup.css` (test), autorisés par leur seule empreinte `'sha256-…'` dans la CSP (aucun
      `'unsafe-inline'`, aucun script, aucune écoute prolongée).
3. Sécurité : écoute ouverte **seulement** pendant ce mode, configuré et en ligne, sur l'adresse LAN actuelle (jamais
   `0.0.0.0`), même port que la configuration mais serveur distinct qui ne sert que `/assistants` et
   `/static/setup.css` (aucun `/setup`, aucun balayage Wi-Fi) ; pairs IPv4 privés, Host = adresse liée ; jeton QR
   distinct du jeton Wi-Fi, usage unique, 10 min, 5 essais de soumission (un GET n'en use aucun ; jeton faux limité à
   30/min par adresse) ; POST : Origin exacte (`null` refusé), jeton CSRF lié au QR (HMAC d'une clé par démarrage),
   `Referrer-Policy: same-origin`, CSP sans script. Rejeu, QR expiré, perte du réseau ou « Reconfigurer » ferment le
   mode ; la TV annonce « expiré » ou « annulé : rien n'a changé ».
4. Effet : **seules les lignes réellement modifiées** sont écrites (même règle pour la page et pour le serveur :
   niveau différent, ou identité installée au-delà du niveau choisi explicitement). La confirmation envoie « keep »
   pour toute ligne « Inchangé » et une empreinte de l'état affiché ; si l'état a changé entre-temps (ex.
   `agent issue` par l'administrateur), l'envoi est refusé (409, rien d'écrit, aucun essai usé) et l'état réel est
   réaffiché. L'écriture reste atomique et complète : agent modifié ⇒ nouveau plafond **et**, dans la même écriture,
   son identité réduite (scopes retirés tout de suite ; « Aucun accès » ⇒ révoquée) ; agent connu non modifié ⇒ sa
   lecture validée actuelle (absente/invalide ⇒ `[]`, déjà affichée « Aucun accès ») et son identité **jamais
   touchée** ; entrées étrangères conservées. Aucun choix modifiant ⇒ aucune écriture (« Rien n'a changé »).
   **Aucun jeton ni fichier client n'est jamais émis** : autoriser un assistant absent ne l'installe pas
   (l'administrateur garde `agent issue`, §6) ; une élévation ne change pas les droits d'une identité existante avant
   sa réémission. Registre illisible ou écriture impossible ⇒ « Rien n'a changé », fichier intact, nouvel essai
   possible. L'Agent Port reste un socket Unix local : ce mode ne l'ouvre ni ne l'expose.
   **QR indisponible** : si l'écoute `/assistants` ne peut pas s'ouvrir (port pris, adresse perdue), le service ferme
   aussitôt le mode (résultat `unavailable`) ; côté TV, une feuille sans adresse de QR affiche « QR indisponible,
   réessaie. » à la place du QR après 2,5 s, puis se ferme et annule le mode à 8 s (« Rien n'a changé »). Une seule
   tentative : aucune relance automatique, l'utilisateur rouvre depuis Réglages.
   **Fichier client après révocation** : le jeton est invalidé immédiatement (son hash quitte le registre), mais le
   fichier `/etc/opentv/agents/agent-<id>-<uid>.json` (root, §6) reste sur la boîte avec un **jeton mort**. Le service
   web tourne sans privilège et n'obtient aucun droit sur ce dossier root ; aucune suppression n'est faite depuis ce
   parcours (et `agent revoke` ne la fait pas non plus aujourd'hui). Nettoyage par l'administrateur :
   `sudo rm /etc/opentv/agents/agent-<id>-<uid>.json`.

### 5 ter. Connecter Muse depuis la TV (sans terminal)

Parcours propriétaire, sans Mac ni SSH. Choisir Muse **n'accorde rien** : seul « Autoriser et connecter » le fait.

1. TV : Réglages → « Gérer les assistants » → **Muse** (« Connecter » ; « Connectée · Déconnecter » une fois prête ;
   « En pause » / « Pas connectée · Reconnecter ou déconnecter » quand la boîte possède Muse sans pont prêt).
   Feuille de consentement : ce que Muse pourra faire (te proposer des films à l'écran ; apprendre tes goûts et gérer
   tes listes ; naviguer dans OpenTV ; lancer ou fermer un film quand tu le lui demandes), « Pas maintenant » **au
   focus par défaut**, « Autoriser et connecter » est le seul envoi de `{"consent": true}` (exact ; tout autre corps ⇒
   409, rien créé).
2. La TV affiche un QR (séance courte, à usage unique) et trois lignes simples ; jamais d'adresse, de commande, de
   jeton ni de terme technique. OK/Retour = Annuler. Le QR vise **uniquement** `http://<nom>.local:<port>/muse…`
   (ce que l'aperçu de l'appareil photo de l'iPhone affiche) : même vérification que la télécommande téléphone, le nom
   doit se résoudre exactement vers l'adresse LAN liée. **Jamais** de repli sur l'adresse IP : nom absent, en conflit
   (avahi « -2 »), ambigu, non vérifié en 10 s ou `OPENTV_REMOTE_MDNS=0` ⇒ aucun QR, séance fermée et « La TV n'est
   pas joignable par son nom sur ton Wi-Fi : rien n'a changé… » ; les pages `/muse` refusent un `Host` à IP (421).
3. Téléphone (même Wi-Fi), 3 étapes, une action principale chacune :
   1. « Ton jeton Muse » : un compte Muse a **un seul jeton actif, valable pour plusieurs appareils (jusqu'à 50)** —
      action principale « **Utiliser mon jeton existant** » ; « Ne révoque pas ce jeton : tes autres gadgets Muse
      seraient déconnectés » ; si la page Muse n'en montre que le début masqué, il ne peut pas être recopié de là
      (le reprendre où il a été gardé ; sinon demander de l'aide plutôt que de le changer). Lien secondaire vers la
      page officielle `https://gadgets.muse.ai/settings/sdk-tokens` (« Pas encore de jeton ? »). Le compte et la
      connexion restent chez Muse ; OpenTV n'affiche jamais le jeton.
   2. « Colle ton jeton » : champ masqué sans `name`, visible seulement si `muse.js` a passé son auto-test ;
      « Envoyer à OpenTV ». Un début masqué collé (•, *, …) est expliqué, jamais envoyé.
   3. « Termine dans l'app Muse » : Muse → Réglages → Appareils → Mode développeur → + → OpenTV, et l'avancement réel.
4. TV et téléphone suivent : Préparation → En attente de Muse → Connexion → « Muse est connectée ! ». L'appariement
   reste une action humaine dans l'app Muse ; la fenêtre Bluetooth (10 min) est ouverte automatiquement par la boîte.
5. Annuler (TV ou téléphone) : avant prise en charge, le job (et donc le jeton) est retiré ; pendant l'appariement, le
   helper ferme la fenêtre qu'il a ouverte, révoque l'identité tout juste émise et rend l'autorisation précédente —
   **jamais** une Muse déjà connectée. Seule l'issue du helper dit « Annulé : rien n'a changé » : sans issue après
   2 min (pont en cours d'arrêt/démarrage), la TV dit « **Annulation demandée** » (feuille refermable), continue de
   suivre et annonce l'issue réelle (« Muse est connectée ! » si l'appariement a fini avant l'annulation) ; sans issue
   à l'échéance globale : « Annulation demandée, mais la boîte n'a pas encore confirmé l'issue… », puis une issue
   tardive est encore annoncée. « Déconnecter Muse » : proposé dès que la boîte **possède** Muse (appariement, jeton
   local ou identité `muse-device` émise par `muse pair` ; état public `museresults/box.json` publié par le helper
   root, sans secret, relu en ouvrant Muse dans « Gérer les assistants »), que le pont soit prêt, en pause ou en échec ;
   **jamais** pour une identité `muse-device` étrangère (refus aussi côté helper) ni tant que la propriété n'est pas
   établie. Confirmation (« Non » au focus), puis `muse unpair --forget-token` + `muse revoke-control`. Local
   seulement : la copie du jeton sur la boîte est effacée, mais le jeton n'est **jamais** révoqué chez Muse (tes
   autres gadgets restent connectés).
6. Reconnexion (« Reconnecter », ou un nouvel essai) : le jeton local existant n'est **jamais** remplacé. Le helper
   compare d'abord le jeton reçu au jeton local, en temps constant, **avant** toute autorisation, tout arrêt du pont ou
   toute écriture : identique ⇒ réutilisé tel quel (pont sain laissé en marche) ; différent ⇒ « Ce jeton n'est pas
   celui déjà enregistré sur cette boîte : rien n'a changé… » (jeton, identité, politique et pont intacts). Un échec
   de démarrage du pont laisse jeton (octets, mode, propriétaire), identité et appariement intacts ; sans jeton
   local, celui reçu est retiré si l'appariement n'aboutit pas. Aucun jeton ni empreinte de jeton n'est renvoyé ni
   journalisé.

Sécurité :
- **Transport** : la page du téléphone est en HTTP sur le LAN (aucun certificat possible pour une adresse locale ;
  `crypto.subtle` y est absent). Le jeton n'y circule donc **jamais en clair** : chaque séance crée une clé RSA-2048
  (mémoire du service seulement, effacée à la remise ou à la fin) ; `ui/muse.js` (ES5, SHA-256 et RSA-OAEP-SHA-256
  en JavaScript, aléa `crypto.getRandomValues`, auto-test au chargement) chiffre `{v, s, f, t}` — `s` identifiant de
  séance, `f` secret de 128 bits porté **uniquement** par le fragment `#` du QR (jamais envoyé au serveur en clair,
  ni dans une URL de requête, ni dans le Referer), `t` le jeton. Sans JavaScript, sans `BigInt`, sans aléa sûr, sans
  fragment ou si l'auto-test échoue : le champ reste caché, rien ne part (échec fermé). Déchiffrement stdlib
  (`museseal.py`), interopérable avec `cryptography` (tests). Limite : protège contre l'écoute passive du Wi-Fi ; un
  attaquant **actif** sur le LAN (usurpation ARP) pourrait remplacer la page servie en HTTP — connecter Muse sur un
  réseau de confiance (même limite que la fenêtre Bluetooth).
- **Séance** : identifiant aléatoire 128 bits, jeton accepté pendant ≤ 10 min (QR ouvert), une seule remise ; après
  la remise, le suivi de l'avancement (TV, `/muse/status`) dure jusqu'à l'issue du helper (≤ 20 min, + 90 s pour
  lire l'issue) sans accepter d'autre envoi, CSRF lié à la séance, 5 essais, 30 erreurs
  d'identifiant par minute et par adresse, états strictement croissants (finaux immuables), nouvelle séance ⇒
  l'ancienne annulée. POST : `Origin` exacte (ou `null` seulement avec `Sec-Fetch-Site: same-origin`), en-tête
  `X-OpenTV-Muse` + JSON (prévol CORS jamais accordé), ≤ 2 Kio. Pages : `Cache-Control: no-store`,
  `Referrer-Policy: no-referrer`, CSP même origine sans `unsafe-inline`. Le jeton n'apparaît dans aucune réponse,
  page, URL, journal, audit, état TV, fichier résultat ni stockage du navigateur.
- **Remise privilégiée** : le service (compte `opentv`) écrit **un** job `pair` 0600 (rename atomique) dans
  `/run/opentv-musejobs/queue` (0700, **tmpfs** créé par tmpfiles : le jeton n'est jamais écrit sur la carte SD et une
  coupure de courant l'efface ; brouillon dans `/run/opentv-musejobs/tmp`, même montage) ; `opentv-muse-setup.path` lance `opentv-muse-setup.service` (root, oneshot,
  sans réseau, `ProtectSystem=strict`, capacités `CAP_CHOWN CAP_DAC_OVERRIDE CAP_FOWNER` seulement), qui exécute
  `opentv-pi muse-setup-helper` (`musehelper.py`). Le helper n'accepte que quatre schémas fixes (`pair` avec
  `consent: "tv"`, `cancel`, `unpair` avec `confirm: "tv"`, `probe` sans champ : relecture de l'état public), ouverts sans suivre de lien (`O_NOFOLLOW`), fichier
  régulier, propriétaire `opentv`, mode 0600, un seul lien, ≤ 2 Kio, schéma v2, âge borné selon l'horloge du
  démarrage (`at` = `CLOCK_BOOTTIME`, commune aux processus : un saut de l'heure murale n'expire ni ne ranime un job) ;
  tout le reste est retiré sans action. **Réclamation = point de linéarisation** : après lecture et contrôles, le
  helper retire le nom exact du job ; seul un retrait réussi l'autorise à agir. Le service retire ce même nom pour
  annuler, à l'échéance et à son démarrage (jobs orphelins d'une séance morte, sauf `cancel` sans secret) : exactement
  l'un des deux gagne (ENOENT côté helper ⇒ rien exécuté ; échec côté service ⇒ demande `cancel` au helper). Aucun chemin, argument ni commande ne vient du job ; il appelle `museadmin` en interne
  (comparaison du jeton local, `authorize-control --yes`, puis `pair --token-stdin` en mode « jeton conservé »),
  **jamais** `--replace-token`, `--force` ni
  `--replace-identity` : une identité `muse-device` étrangère reste intacte (« Une autre installation de Muse existe
  déjà »). Journal de reprise root (`/var/lib/opentv-muse-setup`, sans jeton) : l'intention d'autoriser le pilotage et
  l'instantané exact d'avant (plafond + empreinte de l'état lu, base de l'écriture compare-and-set) y sont écrits
  (fsync) **avant** l'écriture de l'autorisation. Après un plantage : fenêtre fermée, identité inachevée retirée,
  autorisation rendue par compare-and-set si elle vaut encore exactement le pilotage (jamais d'écrasement d'une
  décision du propriétaire ; registre illisible ⇒ rien écrit, issue « recovery_incomplete »), sauf si l'appariement
  avait abouti : alors appariement, identité, jeton et pilotage sont gardés (« paired_incomplete », « Reconnecter »
  reprend sans Bluetooth) — de même pour une annulation qui perd la course contre l'appariement et pour un pont qui
  ne démarre pas après un appariement réussi. Les unités de
  catalogue n'accèdent pas à ces dossiers (`InaccessiblePaths`) ; `net-helper` et l'Agent Port sont inchangés.

## 6. Agent MCP (Muse, Hermit, Hermes sur la boîte)

Interface bornée et typée, **sans port réseau** : socket Unix `/run/opentv/agent.sock` (0660, groupe `opentv-agent`),
jeton par agent (seul son SHA-256 est stocké), scopes `read` / `feedback` / `display` plafonnés par le choix fait au QR,
débit (10 appels/s) et verrouillage (20 échecs/min ⇒ 60 s) **par UID du client** (`SO_PEERCRED`) : un compte local
hostile ne bloque pas un autre compte ; audit JSONL expurgé (`/var/lib/opentv/audit.jsonl` : outil, statut,
durée, tailles — jamais de jeton, de requête ni de texte).

Politique : le QR enregistre **explicitement** Muse, Hermit et Hermes, y compris « Aucun accès » (scopes vides).
Dès qu'une politique existe, `agent issue` refuse un agent absent ou inconnu (`agent_not_in_policy`) et tout scope
au-delà du plafond (`scope_exceeds_policy`, y compris pour un agent à « Aucun accès ») ; seul `--force`, tapé sur la
boîte par l'administrateur, dépasse ce plafond. Avant la première configuration (aucune politique), l'administrateur
local (root) peut émettre n'importe quel scope valide.

```sh
sudo /opt/opentv/bin/opentv-pi agent issue --id muse --scopes read,feedback,display --owner alex
#  -> /etc/opentv/agents/agent-muse-<uid d'alex>.json (root:alex 0640) ; le jeton n'est jamais affiché
sudo gpasswd -a alex opentv-agent      # puis se reconnecter
sudo /opt/opentv/bin/opentv-pi agent list
sudo /opt/opentv/bin/opentv-pi agent revoke --id muse
```

Sous root, `agent issue` n'écrit **jamais** dans un home (ni `mkdir`, ni `chown`, ni lien suivi) : le fichier client
va dans `/etc/opentv/agents/` (root:root 0755, créé par tmpfiles ; chaque composant du chemin vérifié root et non
inscriptible), nommé `agent-<id>-<uid>.json`, propriétaire root, groupe = groupe **privé** du compte (refus
`owner_group_not_private` si ce groupe est partagé), mode 0640 : lisible par l'agent, non modifiable. Écriture
`O_EXCL|O_NOFOLLOW` relative au dossier, `fchown`/`fchmod` sur le descripteur, rename atomique. `--out` est refusé
sous root (`out_forbidden_as_root`) ; sans privilège, `--out`/`~/.config/opentv/agent-<id>.json` (0600) restent
possibles pour le compte courant seulement. Si le fichier ne peut pas être écrit, le jeton émis est annulé (l'entrée
précédente du registre est restaurée). L'agent lance lui-même `opentv-mcp --config <ce fichier>`.

**Écritures concurrentes et registre illisible.** Toute écriture du registre (`agent issue`/`revoke`, retour arrière,
QR de configuration, « Gérer les assistants ») relit puis réécrit `agents.json` sous un verrou partagé entre le service
et la CLI root : `flock` sur `/var/lib/opentv/agents.json.lock` (fichier vide `opentv:opentv` 0600 ; ouvert
relativement au dossier, sans suivre de lien ni bloquer sur une FIFO, lien unique exigé ; créé par root ⇒ rendu au
compte du service par `fchown` sur le descripteur). Création sans course : `O_EXCL|O_CREAT` d'abord, sinon ouverture
de l'existant sans `O_CREAT` (au plus 10 essais si le fichier disparaît entre les deux ⇒ `registry_busy`, jamais
« chemin dangereux ») ; seul le processus qui vient de le créer le rend au service par `fchown` — un verrou root
préexistant inattendu est refusé, à supprimer par l'administrateur. Attente bornée à 5 s ⇒ `registry_busy`, rien
d'écrit. Cette attente a lieu dans la requête qui écrit (QR de configuration ou « Gérer les assistants »), sous le
verrou du service : pendant une écriture admin concurrente (rare : `agent issue`/`revoke` au même instant), le
rafraîchissement de l'état TV (`/api/tv/state`, toutes les 2 s) peut donc rester suspendu jusqu'à 5 s, puis reprend
seul ; rien n'est perdu, l'écriture refusée se réessaie. Une
sauvegarde du téléphone et un `agent revoke`/`issue` simultanés ne se perdent donc jamais : le second relit l'état du
premier (une révocation ne ressuscite jamais ; un état changé depuis l'affichage du téléphone ⇒ 409). Registre
présent mais illisible, invalide ou non régulier ⇒ **toute** écriture est refusée (`registry_unreadable`, CLI : code
2), fichier intact octet pour octet ; le QR de configuration applique quand même le Wi-Fi et le nom (les assistants
restent refusés, la TV affiche « État illisible »), sans jamais remplacer le fichier. Ce succès partiel (registre
illisible, verrou occupé ou écriture impossible) n'est jamais présenté comme complet : la page finale du téléphone
(« C'est prêt » ou « C'est presque fini »), l'écran TV pendant la connexion et l'annonce TV finale disent « Les
assistants n'ont pas été enregistrés : rien n'a changé pour eux. Réessaie depuis Réglages → Gérer les assistants. »
(état TV : `setup.agents_saved=false`).

Configuration MCP stdio de l'agent (même machine) :

```json
{"mcpServers": {"opentv": {"command": "/opt/opentv/bin/opentv-mcp",
                           "args": ["--config", "/etc/opentv/agents/agent-muse-1000.json"]}}}
```

Protocole : JSON-RPC 2.0 ligne par ligne, `initialize` (2025-06-18, 2025-03-26, 2024-11-05), `ping`, `tools/list`
(filtré par scopes, une page), `tools/call`. Outils : `status`, `recommend` (limit ≤ 20, offset ≤ 200),
`catalogue_list` (tout le catalogue accepté, tri alphabétique, pages ≤ 50, offset ≤ 2000, aucune URL ni champ brut ;
chaque élément porte `marks` {seen, opinion, watchlist, not_tonight} relues dans le profil local à l'appel, `null` +
`store: unavailable` si le profil est illisible), `search`
(titre, requête de type URL refusée), `feedback` (actions explicites : J'aime, Pas pour moi, Déjà vu, À voir plus
tard, Pas ce soir et leurs retraits), `history`, `display_message` (≤ 140 caractères, sans adresse, 1 / 5 s).
Toutes les sorties passent par le nettoyage du moteur « Pour toi » : **aucune URL**. Pas de shell, pas d'URL arbitraire,
pas d'accès brut à la base. Relais sortant générique (agent distant) : **non implémenté** ; `status` répond
`relay: not_implemented`. Muse dispose de son propre pont sortant (section suivante).

**Pilotage (scope `control`)** — jamais un défaut, jamais accordé par une installation ou une mise à jour : seulement
par un choix explicite du propriétaire (« Gérer les assistants » → « Piloter OpenTV : proposer et lancer des films »,
ou `sudo opentv-pi muse authorize-control --yes` pour Muse). Niveaux emboîtés : Aucun ⊂ Voir ⊂ Avis ⊂ Messages ⊂
Pilotage. Outils sémantiques typés, sans URL, chemin, touche brute de la TV, durée libre ni boucle :

| Outil | Paramètres | Effet autoritaire (jamais « pixels visibles ») | Débit par agent |
|---|---|---|---|
| `present_title` | `id` stable du catalogue accepté, `text` facultatif ≤ 140 sans adresse, `mode` facultatif `new`\|`rewatch` (défaut `new`) | action TV `present` mise en file (`queued`) | 1 / 3 s, 20 / 10 min |
| `play_title` | `id` stable, `mode` facultatif `new`\|`rewatch` (défaut `new`) | `Playback.start` — mêmes portes que « Regarder » (source approuvée, promotion terrain, contrôleur prêt) ⇒ `loading` + action TV `play` | 1 / 10 s, 6 / 10 min |
| `close_player` | — | lecteur en cours ⇒ `closing` (raison `agent`), sinon `closed:false` | 1 / 2 s |
| `remote_control` | `key` ∈ up, down, left, right, ok, back, home | action TV `key` ; pendant une lecture seules back/home (ferment le lecteur) | 3 / s, 60 / min |

Les actions TV (`opentv_pi/tvcontrol.py`) portent un `seq` croissant ; la page `/tv` les **réclame** une à une
(`POST /api/tv/action {seq, phase:"claim"}`, atomique : jamais appliquée deux fois, même page rechargée) puis rend
compte (`phase:"done"`) : `queued` → `claimed` → `applied` | `failed` (raison bornée), ou `expired` (non réclamée en
20 s), `failed:lost` (réclamée sans résultat en 15 s), `failed:superseded` (nouvelle fiche avant réclamation).
`status` expose, **seulement à un agent qui a le scope `control`**, `control.playback`
(idle/loading/playing/closing/closed/unavailable, `id`, `seq`) et `control.actions` (dernières actions et leur état) :
queued, appliqué, en lecture et fermé restent quatre faits distincts. Sans `control`, `status` répond
`control: {enabled: false}` — ni film en cours, ni état de lecture, ni actions TV (moindre privilège).
`play_title` ne part que d'un lecteur `idle` : tant qu'une fin (`closed`/`unavailable`) n'est pas acquittée par la
page `/tv` (retour sur la fiche précédente en cours), il est refusé `player_returning` (vérifié sous le verrou de
`Playback.start` ; « Regarder » d'Alex garde son contrat) ; pendant ce même retour, `present_title` et
`remote_control` (toutes touches) sont aussi refusés `player_returning`, `close_player` restant permis. Priorité humaine : configuration ou « Gérer les
assistants » ouverts ⇒ `tv_setup_active`/`tv_busy` ; pendant une lecture, aucune fiche ni touche (`player_active`)
sauf fermeture ; une touche **ou une fiche proposée** (`present_title`) mise en file moins de 2 s après une touche de
la télécommande ou du téléphone (ou suivie d'une touche avant d'être appliquée) est refusée (`human_active`) : la
fiche ou la carte qu'Alex vient d'ouvrir reste. `close_player` est toujours permis ; `play_title` (demande
explicite d'Alex, lecture déjà acceptée par les portes) affiche toujours l'écran de chargement honnête. Jamais les
Réglages (`settings_forbidden`) ni « Regarder » par OK (`use_play_title`). La fiche proposée affiche « Proposé par
Muse » et la phrase de l'assistant ; après une lecture, Retour revient sur cette même fiche.

**Anti-répétition** : après résolution du titre et **avant** toute action TV ou `Playback.start`, `present_title` et
`play_title` refusent `already_seen` un film qu'Alex a explicitement marqué « Déjà vu » (marques relues dans le
profil local à l'instant, pas dans la sélection TV figée), sauf `mode: "rewatch"` — à n'utiliser que si Alex demande
explicitement de revoir ce titre ; `rewatch` suit ensuite toutes les portes habituelles. Aucun outil ne démarque ni ne
marque « vu » implicitement : proposer, lancer ou regarder longtemps un film n'est jamais « vu ». Ordre exact des
vérifications (pas d'ordre total au-delà) : configuration de la TV (`tv_setup_active`), « Gérer les assistants » et
connexion/déconnexion de Muse en cours (`tv_busy`), puis, pour `present_title` seulement, fin de lecture pas encore
acquittée (`player_returning`) sont vérifiés **avant** ; vient ensuite la résolution du titre (`unknown_id`) ; puis un
film connu comme vu est refusé `already_seen` **avant** toute action TV et avant `Playback.start`. Les portes vérifiées
plus loin ne passent donc **pas** avant ce refus : un film vu proposé pendant une lecture répond `already_seen` (pas
`player_active`), et `play_title` d'un film vu répond `already_seen` avant `player_busy`, `playback_unavailable` ou
`player_returning` (portes de `Playback.start`). En mode `rewatch`, toutes ces portes habituelles s'appliquent.
Limite : si la base « Pour toi » est illisible, seules les marques de la sélection TV figée servent de repli. Une marque
« Déjà vu » qu'elle porte (même périmée) est conservée et refusée `already_seen` ; un « Déjà vu » donné après le gel de
la sélection (par exemple dit à Muse) n'y figure pas : l'état est alors réellement inconnu et le garde ne peut pas le
refuser. `catalogue_list` ne prétend jamais « pas vu » dans ce cas (`marks: null`, `store: unavailable`).

**Identité liée** : le pont Muse s'authentifie comme `muse-device`, mais tout ce que voit Alex porte le nom de
l'agent propriétaire (`agents.canonical_agent` : « Proposé par Muse », « Message de Muse », jamais l'identifiant
brut) et ses budgets de débit (`TOOL_RATES`, appels/s, intervalle des messages et des propositions) sont **partagés**
avec `muse` : deux identités ne doublent jamais le débit. L'audit et le journal gardent l'identité réellement
authentifiée. Dans « Gérer les assistants », l'en-tête TV et les compteurs, `muse-device` est **replié sur Muse**
(`app.assistant_row`) : droits effectifs = scopes enregistrés plafonnés par l'autorisation de Muse (ce que l'Agent
Port accorde), pont **prêt** seulement avec exactement `agents.LINKED_REQUIRED` (`musebridge.MUSE_SCOPES` en
dérive) — Muse est alors « Connecté (piloter OpenTV) » et « Connectés : Muse » ; un appel authentifié réussi le
marque « actif » au nom de Muse. Réduit en dessous (pilotage → lecture/avis/messages), le pont reste installé mais
**en pause** (il refuse de s'enregistrer, exit 78, et reste arrêté) : non compté connecté, affiché « Non : pont Muse
installé mais en pause », et la confirmation l'annonce (« Muse perd tout de suite le pilotage… le pont reste
installé… il faudra réautoriser le pilotage puis réinstaller le pont ») ; « Aucun accès » révoque son identité
(« Le pont Muse sera révoqué tout de suite »). Le pont entre dans l'empreinte de confirmation (installé/retiré
entre-temps ⇒ 409).

**Texte libre** (`display_message`, phrase de `present_title`) : 1–140 caractères, inséré par `textContent`
seulement ; refusés : contrôles et formats Unicode (surcharges/isolats/marques bidi, largeur nulle, BOM, tiret
conditionnel, étiquettes), U+2028/U+2029, usage privé/non attribués, espaces exotiques (seuls espace, insécable,
fine insécable et fine sont admis), plus de 3 diacritiques empilés, écritures de droite à gauche, et toute adresse —
y compris déguisée : pleine chasse, point idéographique/pleine chasse/petite forme, lettres non latines
(squelette NFKC + accents retirés), ou nom d'hôte suivi d'un mot (« evil.com ce soir »), points de substitution
(point médian, katakana, puce, opérateur point, point arménien…), point ASCII entouré d'espaces (« evil . com »),
point épelé ou entre crochets vers une extension courante (« evil dot com », « evil [.] fr », « evil (point) net »),
IPv4 courte/hexadécimale (« 127.1 », « 10.0.1 », « 0x7f.1 », « 127.1:80 »), IPv6 (« [::1] », « fe80::1 »), schémas
faibles (« http:/x », « mailto : », « tel: », « //evil », `\\serveur`, « localhost »), caractères vides de
catégorie admise (U+3164 et autres remplissages hangûl, U+2800, joncteur de graphèmes) et sélecteurs de variation
hors émoji (U+FE0E/U+FE0F seulement après un symbole ou un chiffre de touche). Les titres français (accents, « », ’,
E.T., O.S.S. 117, WALL·E, « Drame · Comédie », 7.8/10, 20:30, émojis ❤️ 1️⃣) restent intacts ; limite connue :
l'écriture inclusive au point médian (« spectateur·rice·s ») est refusée, comme sa forme au point ASCII.

### 6 · Muse. Pont Muse (SDK Linux officiel, transport seulement)

Muse joint OpenTV par le **SDK Linux officiel** (`facebookincubator/muse-gadget-sdk`), utilisé **uniquement** pour
l'appariement Bluetooth et le transport chiffré (Noise). Les commandes par défaut du SDK — `system.run`, `file.read`,
`file.write`, `device.health` — ne sont **jamais** exposées : leurs modules (`executor.py`, `fileops.py`, `service.py`,
`cli.py`) et l'unité `musegadget.service` d'origine ne sont pas livrés, un garde d'import refuse de les charger, et le
pont enregistre sa propre description d'appareil, limitée à cette liste fermée :

| Commande Muse | Outil MCP OpenTV | Bornes |
|---|---|---|
| `opentv.status` | `status` | aucun paramètre (inclut l'état de lecture et des actions TV) |
| `opentv.search` | `search` | `query` 1–80 caractères, jamais d'adresse ; `limit` ≤ 20 ; `offset` ≤ 200 |
| `opentv.recommend` | `recommend` | `limit` ≤ 20 ; `offset` ≤ 200 |
| `opentv.catalogue_list` | `catalogue_list` | pages `limit` ≤ 50, `offset` ≤ 2000 : tout le catalogue accepté, `has_more`, `marks` par film |
| `opentv.history` | `history` | `list` (énumération), `limit` ≤ 50, `offset` ≤ 500 |
| `opentv.x_context` | `x_context` | dernier post partagé explicitement, contenu non fiable, 10 min |
| `opentv.feedback` | `feedback` | `id` stable, `action` (énumération « Pour toi ») |
| `opentv.display_message` | `display_message` | `text` ≤ 140 sans adresse, `seconds` 5–60, 1 / 5 s |
| `opentv.dashboard_update` | `dashboard_update` | liste du salon, 1–5 tâches, 1–168 h ou effacement, 1 / 3 s et 30 / 10 min |
| `opentv.dashboard_state` | `dashboard_state` | état de Muse, 5–900 s, 1 / s et 60 / 10 min |
| `opentv.present_title` | `present_title` | `id` stable, `text` facultatif ≤ 140 sans adresse, `mode` `new`\|`rewatch` (défaut `new`) |
| `opentv.play_title` | `play_title` | `id` stable, `mode` `new`\|`rewatch` (défaut `new`) — seulement quand Alex demande de regarder |
| `opentv.close_player` | `close_player` | aucun paramètre |
| `opentv.remote_control` | `remote_control` | `key` (énumération de 7 touches) |

Muse formule ses propositions lui-même : les descriptions font de `recommend` la source par défaut de toute
recommandation (`search`/`catalogue_list` servent à retrouver un titre et portent `state.seen`/`marks.seen`), à
expliquer son choix en une phrase, puis à le montrer avec `present_title` (ou une bannière `display_message`) plutôt
qu'à recopier des pages brutes, sans jamais reproposer un film vu sauf demande explicite de le revoir (`rewatch`).

**Calibrage rapide** (15–20 films, aucun outil dédié : `recommend` limit ≤ 20 + `feedback`, protocole dans les
descriptions Muse et les instructions MCP, `tools.CALIBRATION_PROTOCOL`) : un film à la fois, à voix haute, sans
afficher la fiche sur la TV ni lancer le lecteur sauf demande explicite. « Vu et aimé » ⇒ `seen` puis `like` ;
« Vu, mais bof » ⇒ `seen` puis `dislike` ; « Pas vu » ⇒ aucun avis ; « À voir » ⇒ `watchlist` ; puis le suivant.
Une proposition « déjà vue » ⇒ `seen` seulement (jamais `dislike`), puis la suivante aussitôt. Muse ne prétend jamais
connaître les historiques Netflix/Prime/etc. et ne déduit jamais « vu » d'une ouverture, d'un lancement ou d'une durée.

Chaque appel est validé strictement (champs inconnus, types, bornes, adresses ⇒ `invalid_params`, sans aucun appel),
puis délégué par le client MCP (`opentv_pi.mcp`) à l'**Agent Port** avec l'identité locale **dédiée**
`muse-device`, scopes **exactement** `control, display, feedback, read` — jamais l'identité `muse` d'un autre client local (ex. un client MCP de Muse émis
par `agent issue --id muse`), que `pair`/`unpair` n'émettent, ne révoquent ni n'invalident jamais. Son plafond est
l'autorisation de **Muse** sur la TV (`agents.LINKED_POLICY`) : « Aucun accès » au QR ou dans « Gérer les assistants »
la révoque dans la même écriture, et l'Agent Port réapplique ce plafond à chaque appel. `muse-device` est réservée :
`agent issue --id muse-device` est refusé. L'Agent Port reste la barrière (identité révoquée ⇒ `unauthorized`, scope
retiré ⇒ `forbidden_scope`).
**Pause immédiate du pont** : pour `muse-device` (et elle seule — un client `muse`, Hermit ou Hermes gardent le
contrôle par scope), l'Agent Port refuse **chaque** appel, `whoami` compris, avec le code stable `bridge_paused` dès que
ses droits effectifs (scopes enregistrés ∩ autorisation de Muse, relus à chaque appel) ne valent plus exactement
`control, display, feedback, read` : abaisser Muse de « Piloter OpenTV » à « Voir seulement », « Voir + donner mon
avis » ou « Avis + messages » (TV, QR ou `muse revoke-control`) coupe donc aussitôt lecture, avis, messages et pilotage
par le pont, même au milieu d'une session déjà enregistrée ; ces refus ne marquent jamais Muse « actif », ne comptent
pas comme des échecs d'authentification et l'audit garde `muse-device`. Le pont reconnaît `bridge_paused` (ou
`unauthorized` après « Aucun accès », qui révoque l'identité), ne transmet plus rien, ferme sa session Muse et
s'arrête avec le code 78 (`RestartPreventExitStatus=78` : pas de redémarrage) ; sans commande, un `whoami` de contrôle
toutes les 15 s détecte la même pause. Au démarrage, le même refus (ou des scopes différents :
`identity_scope_mismatch`) l'empêche de s'enregistrer. Réautoriser le pilotage ne relance rien tout seul : l'identité
reste réduite (toujours `bridge_paused`) jusqu'à `sudo /opt/opentv/bin/opentv-pi muse pair`, qui attend l'arrêt
effectif de l'ancien pont, la réémet, puis démarre le nouveau et relit son état. Les résultats repassent par un
nettoyage : jetons-adresses retirés (détecteur explicite, au
moins aussi strict que le moteur « Pour toi » : schémas, `www.`, hôte/chemin, hôte:port, IPv4, hôtes nus des TLD
courants, `user:mot@hôte`, courriels, chemins absolus/`~/`/`../`/Windows) sans effacer les titres légitimes
(« Big Data: le film », « M.Butterfly », « Mr.Robot », « File: … », « Paris.Fin ») ; clés retirées par segment exact
(`token`, `secret`, `password`, `auth`, `url`, `uri`, `href`, `link`, `poster`, `path`, `src`, `socket`… —
`author`, `during`, `favourites`, `security` restent) ; tailles bornées, ≤ 64 Kio. Un paramètre facultatif à `null`
vaut « omis » (comme le SDK d'origine) ; une requête qui commence par `-` est un titre littéral (jamais une erreur
`usage`). Le pont ne lit jamais `catalogue.json` ni l'état OpenTV (inaccessibles dans son bac à sable). Journal : chaque
argument (nom de commande, raison de fermeture venus du réseau) est expurgé, neutralisé (contrôle, bidi) et borné
avant la mise en forme ; les traces d'exception sont rendues expurgées et bornées.

Comptes et fichiers : service `opentv-muse.service` (compte `opentv-muse`, jamais root, membre de `opentv-agent` ;
`ProtectSystem=strict`, aucun D-Bus, aucune capacité, `/var/lib/opentv` et les secrets OpenTV inaccessibles) ;
état `/var/lib/opentv-muse` 0700 (`identity.json`, `pairing.json`, `sdk_token` 0600) ; identité Agent Port
`/etc/opentv/agents/agent-muse-device-<uid>.json` (root:opentv-muse 0640). Fenêtre Bluetooth : `opentv-muse-pair.service`
(oneshot borné, seul à recevoir le groupe `bluetooth`, sans section `[Install]`). L'installation livre le SDK
**non apparié et désactivé** ; elle masque `musegadget.service` d'origine (lien `/dev/null` noté, retiré par
`uninstall.sh`) et, si une unité d'origine existe déjà, la laisse intacte et le pont refuse de s'apparier.

Approvisionnement épinglé (`scripts/pi4/vendor/muse/PIN.json`, jamais `@main`) : commit
`1db6a26f4ca56939c4465d8a12e241c1b1b5c8dc`, archive officielle
`https://github.com/facebookincubator/muse-gadget-sdk/archive/1db6a26f4ca56939c4465d8a12e241c1b1b5c8dc.tar.gz`
(SHA-256 `bc02e8dfb54b7fb52cd500c584f6cda732195a9c0b0cb8958bc3a668d72fb2ee`, 6 433 027 octets, vérifiée le
2026-10-28) ; 18 fichiers relus copiés octet pour octet + licence Apache-2.0, chacun épinglé par SHA-256 et revérifié
à chaque démarrage (fichier en trop, modifié ou absent ⇒ refus). Le dossier SDK étant en tête du chemin d'import, son
sommet n'admet que `PIN.json`, `LICENSE`, `musegadget/` et la roue épinglée (un `ssl.py`, un `websockets/`, un `.pth`
ou tout lien symbolique ⇒ refus) ; le bytecode en cache n'est jamais lu (`sys.pycache_prefix`), un `.pyc` planté ne
remplace donc jamais une source vérifiée. Dépendance `websockets` 17.1 : roue pure Python
`websockets-17.1-py3-none-any.whl`, SHA-256 `f221081107b8c48184d99f7019604486376e7ef826037e70aad6b02540732c23`
(= `requirements.lock` du même commit), téléchargée par `prepare-pi.sh` seulement, vérifiée avant installation.
Paquets : `bluez python3-cryptography python3-dbus python3-gi`.

```sh
sudo /opt/opentv/bin/opentv-pi muse status        # SDK vérifié, BlueZ, appariement, service, lien, identité ; aucun secret
sudo /opt/opentv/bin/opentv-pi muse prepare-bluetooth   # compatibilité BlueZ du SDK (voir plus bas), redémarre bluetooth
                                                        # seulement si nécessaire ; --replace-mtu : valeur locale > 256
# porte humaine : Alex autorise Muse à PILOTER OpenTV (TV : Gérer les assistants > « Piloter OpenTV », ou ici)
sudo /opt/opentv/bin/opentv-pi muse authorize-control        # plan seul (rien écrit) ; --yes : ligne « muse » -> control
sudo /opt/opentv/bin/opentv-pi muse revoke-control           # retire control (politique + identité du pont, même écriture)
sudo /opt/opentv/bin/opentv-pi muse pair          # jeton SDK mgst_… saisi SANS écho (jamais en argument), puis
                                                  # app Muse > Réglages > Appareils > Mode développeur > + MuseGadgetXXXXXX
sudo /opt/opentv/bin/opentv-pi muse pair --replace-token   # nouveau jeton SDK ; --force : nouvel appariement
sudo /opt/opentv/bin/opentv-pi muse pair --replace-identity  # muse-device existante non émise par pair : remplacée
sudo /opt/opentv/bin/opentv-pi muse unpair [--forget-token]  # pont désactivé, appariement effacé, muse-device révoquée
```

`pair` vérifie d'abord (sans rien écrire) : root, SDK épinglé intact, roue présente, aucun service d'origine, compte
`opentv-muse`, groupe `bluetooth`, compatibilité BlueZ **active** (sinon `bluetooth_not_prepared` /
`bluetooth_restart_required` avec la commande à lancer), politique OpenTV autorisant Muse à **piloter**
(`muse_control_not_authorized` sinon, rien écrit), et que `muse-device` est absente ou prouvée à nous (jeton de notre
fichier client) — sinon `muse_device_identity_unexpected`, rien modifié, sauf `--replace-identity` explicite (révoque
`muse-device` seulement). Prouvée à nous avec d'autres scopes (ancien pont en lecture seule) : révoquée puis réémise
avec les scopes exacts, sans nouvel appariement Bluetooth. Il écrit le jeton (0600 opentv-muse, par descripteur),
émet `muse-device` (`control, display, feedback, read`, jamais au-delà du plafond, jamais `--force`), ouvre la fenêtre
(10 min) et n'active `opentv-muse.service` qu'**après** un appariement réussi ; puis il attend l'enregistrement du
lien. **Séquence déterministe et idempotente** : un pont déjà actif, connecté (`registered` écrit par CE processus :
`pid` du statut = `MainPID` systemd, relu deux fois) avec l'identité exacte et rien à changer n'est **jamais**
interrompu (au plus `enable` sans `--now`). Sinon, `pair` arrête l'ancien pont et **attend la fin réelle de son
processus** (`inactive`/`failed`, `MainPID` 0, borné à 100 s ; sinon `bridge_stop_timeout`, identité et appariement
inchangés) avant toute réémission, révocation ou `--force` ; puis seulement `reset-failed`, `enable`, `start` et
relecture systemd + statut du **nouveau** processus. Succès seulement si le nouveau pont tourne (`registered`, ou
`registered: false` s'il joint encore Muse) ; refus (`bridge_refused`, code 78) ou échec de démarrage
(`bridge_start_failed`) : `ok: false`, code 1, appariement et identité conservés — relancer `muse pair` suffit (aucun
Bluetooth). Un ancien processus en pause ne peut donc plus sortir après le démarrage et laisser le service arrêté
derrière un faux succès ; dès qu'il voit la pause, le pont publie `refused` (jamais pris pour sain). Tout échec
(fenêtre fermée, unité en échec, Ctrl-C) révoque l'identité tout juste émise et retire son fichier
client. `unpair` ne révoque `muse-device` que si elle est la nôtre (sinon : conservée, signalée). Migration d'une
installation de développement antérieure (identité `muse` émise au compte `opentv-muse`) : `pair`/`unpair` retirent
`agent-muse-<uid opentv-muse>.json` et ne révoquent l'entrée `muse` que si elle porte encore CE jeton ; après la
mise à jour, le pont refuse de démarrer (code 78, identité absente) jusqu'à `sudo opentv-pi muse pair`, qui migre et
réémet `muse-device` sans nouvel appariement Bluetooth (appareil déjà apparié). Portes distinctes : appareil apparié,
service démarré, lien enregistré (`link.state=registered`), commande reçue (`journalctl -u opentv-muse` :
`muse_invoke`), réponse visible dans l'app Muse — seule la dernière prouve le parcours complet. Pour le pilotage,
quatre portes de plus, chacune distincte : action acceptée (`queued`), appliquée par la page `/tv` (`applied`),
lecture `playing` puis `closed` (`opentv-pi muse status` ne lit pas l'Agent Port : utiliser `status` via Muse), et
photo HDMI de la fiche « Proposé par Muse » puis du retour sur la même fiche — porte terrain.

**Récupération administrateur seulement** (le parcours normal est sur la TV, §5 ter ; jamais proposé dans
l'interface). Aide Mac (jamais versionnée avec un jeton, rien n'est stocké) : `scripts/pi4/tools/muse-pair-from-mac.sh
<admin>@<hôte-opentv>` lit `muse status`, propose l'autorisation du pilotage (Alex tape « oui » ; sinon rien écrit),
ouvre la page des jetons SDK, lit le jeton `mgst_…` **sans écho**, vérifie seulement sa forme et le passe une fois par
SSH à `muse pair --token-stdin` (jamais en argument, fichier, historique ni sortie ; variable effacée à chaque sortie).

Compatibilité BlueZ (exigée par l'installateur officiel du même commit, Android **et** iPhone) : `[GATT]
ExchangeMTU = 256` dans `/etc/bluetooth/main.conf` (l'app Android échoue au-delà de 512) et greffon `battery` de
bluetoothd désactivé par le drop-in `/etc/systemd/system/bluetooth.service.d/zz-opentv-muse.conf` (sinon BlueZ demande
à l'iPhone de se lier, ce que le gadget refuse, et l'appariement iOS peut tomber). `install.sh` l'applique dans sa
transaction (sauvegardes, retour arrière automatique en cas d'échec, idempotent) et ne redémarre bluetooth qu'après le
point de non-retour, sur la vraie racine, si quelque chose a changé. Changements notés dans
`/var/lib/opentv-install/muse-bluez.json` et retirés exactement par `uninstall.sh` (avec ou sans `--purge`) : fichier
inchangé ⇒ octets d'origine, modifié depuis ⇒ seules les lignes OpenTV. Jamais : une valeur `ExchangeMTU` locale > 256
remplacée sans `prepare-bluetooth --replace-mtu` (ligne d'origine notée et rendue), un drop-in étranger écrasé, une
commande bluetoothd complexe réécrite — `pair` refuse alors avec la marche à suivre. « Actif » = bluetoothd en cours
avec `--noplugin=battery` et démarré après la dernière modification de `main.conf`.

Désinstallation sans `--purge` : le pont est arrêté et son code retiré, mais l'état reste sur la carte, inactif —
appariement Muse (`pairing.json` : jetons d'appareil), identité d'appareil (`identity.json` : clé privée), jeton SDK
(`/var/lib/opentv-muse`), identité Agent Port `muse-device` (registre `/var/lib/opentv`) et son fichier client
`/etc/opentv/agents/agent-muse-device-<uid>.json`. Pour les effacer : `sudo opentv-pi muse unpair --forget-token`
avant la désinstallation, ou `--purge`. Dans tous les cas, retirer l'appareil dans l'app Muse.

Limites : la communauté Muse n'a pas de vérification fabricant à l'appariement (MITM actif possible pendant la
fenêtre : apparier sur un réseau de confiance). `MemoryDenyWriteExecute` du pont, la politique D-Bus BlueZ du groupe
`bluetooth` et l'appariement réel Android/iPhone avec la compatibilité BlueZ active sont à valider sur la Pi. Muse
continue de voir l'appareil jusqu'à son retrait dans l'app après `unpair`.

## 6 bis. « Regarder » (lecteur du site autorisé, plein écran direct)

Parcours : carte → fiche (« Regarder » en premier) → OK → écran OpenTV « Chargement… » → seul le lecteur dominant du
site, plein écran, avec au plus UN clic central hérité du OK → Retour/Quitter/Accueil (télécommande de la TV par
HDMI-CEC, télécommande USB, téléphone) → même carte, fiche rouverte sur « Regarder ». Aucun lecteur, lecteurs ambigus,
calque par-dessus, délai, plantage : « Lecture indisponible », la page du site n'est jamais montrée.

**Porte de production (fail-closed).** « Regarder » n'apparaît que si TOUT est vrai :
1. source approuvée : `/etc/opentv/source.env` (root:opentv 0640, hors Git, jamais livré ni écrasé) avec
   `OPENTV_SOURCE_APPROVED=1` et une racine de confiance `https://hôte/` valide ;
2. **lecture promue sur le terrain** : témoin `/etc/opentv/playback-promoted` (root:root 0644, JSON
   `{promoted, field_validated, version, code}`), jamais livré, jamais listé dans le manifeste, jamais écrit par
   `install.sh`. Il est lié à la version ET à l'empreinte de la **livraison installée entière** : SHA-256 du manifeste
   `/opt/opentv/MANIFEST.sha256` (root:root), après vérification que chaque fichier listé a toujours l'empreinte
   annoncée et que tous les fichiers dont dépend la lecture y figurent (modules, `tv.js`/`tv.html`/`tv.css`/`keys.js`,
   unités, politique du lecteur, lanceurs, résolveur). Toute livraison ou modification locale d'un fichier livré le
   rend caduc (`stale`) jusqu'à une nouvelle validation ; lien, FIFO, lien dur, propriétaire **non root** (partout :
   service, contrôleur, CLI), mode inscriptible, JSON invalide, manifeste absent/incomplet ⇒ refus ;
3. contrôleur joignable, qui relit lui-même le témoin à chaque ouverture (`not_promoted` sinon) **et toutes les 2 s
   pendant la lecture** (démotion ⇒ séance fermée), et dont l'aide des touches répond avec **au moins une
   télécommande physique capable réellement ouverte** (`devices ≥ 1`, sinon `keys_unavailable` : EACCES ou aucun
   périphérique exposant Retour/Quitter/Accueil ⇒ bouton absent et jamais de révélation). Le téléphone reste une
   sortie complémentaire, jamais la seule ;
4. remise à zéro de démarrage du service terminée (close_all d'une séance orpheline) : aucun close_all tardif ne peut
   fermer la première séance d'un service qui vient de démarrer.

`source.env` seul ne montre donc jamais « Regarder ». L'installation peut activer les deux services : ils restent
inertes. Promotion, **seulement après** la validation HDMI réelle (Regarder → lecture visible → Retour même carte,
décodage et rollback) :

```sh
sudo /opt/opentv/bin/opentv-pi playback status                      # promotion + source, lecture seule
sudo /opt/opentv/bin/opentv-pi playback promote --field-validated   # écrit le témoin (root)
sudo /opt/opentv/bin/opentv-pi playback demote                      # retire le témoin ET ferme la séance en cours
```

`uninstall.sh` retire toujours le témoin (même sans `--purge`) : une réinstallation exige une nouvelle promotion.

**Essai terrain HDMI borné (0.7.30) — autorisation d'essai, jamais une promotion.** Une nouvelle livraison rend le
témoin `stale` : « Regarder » disparaît, donc la vraie touche Regarder ne peut plus être testée avant promotion. Aucune
voie existante ne le permet sans écrire un faux `field_validated:true` ; l'essai est donc un témoin SÉPARÉ :

- `/etc/opentv/playback-field-trial` (root:root 0644), écrit seulement par `sudo opentv-pi playback trial --hours N`
  (N entier 1–24, obligatoire), jamais livré, manifesté, écrit ni prolongé par `install.sh` (refus `trial_exists`
  s'il en existe déjà un) ; `uninstall.sh` et `playback demote` le retirent ;
- JSON exact `{kind:"hdmi-field-trial", trial:true, promoted:false, field_validated:false, hdmi_audio:true, version,
  code, base, at, expires}` : clés en trop/manquantes, types inattendus (booléen pour un entier…), durée > 24 h ⇒
  `invalid` ; `at` dans le futur ⇒ `future` ; échu ⇒ `expired` ;
- refusé à l'écriture sans **vraie promotion antérieure** (`no_field_base` : témoin `playback-promoted` absent,
  peu sûr ou invalide), sans opt-in `OPENTV_KIOSK_HDMI_AUDIO=1` dans `/etc/opentv/opentv.env` (`hdmi_opt_in_required`),
  livraison non vérifiable (`delivery_unverified`) ou lecture déjà promue (`already_promoted`) ;
- ouvert (porte `trial`) seulement si : même version, même empreinte de livraison entière (tous les fichiers du
  manifeste revérifiés par le service et la CLI ; le contrôleur compare le manifeste root comme pour la promotion),
  opt-in HDMI toujours actif (`hdmi_off` sinon), et témoin de promotion antérieur **identique octet pour octet**
  (`base` = son SHA-256 ; `base_changed` sinon). L'essai ne modifie jamais ce témoin.

Le service, le contrôleur du lecteur et la CLI lisent le même état (`promotion.gate_for`) ; la porte ne s'ouvre que
pour `promoted` ou `trial`, et toutes les autres conditions (source approuvée, contrôleur promu et armable, télécommande
physique, remise à zéro) restent exigées. Rien n'est accessible par HTTP. Une promotion est aussi liée à l'opt-in HDMI
(`hdmi_audio`, absent = `false` pour un témoin d'avant) : autre configuration ⇒ `hdmi_mismatch`. Avec l'opt-in,
`promote --field-validated` exige un essai `active` (`field_trial_required` sinon), puis retire l'essai.
`hdmi_handoff.py` fait partie des fichiers requis du manifeste.

Procédure (opérateur, sur la Pi ; la livraison 0.7.30 est installée, opt-in présent dans `opentv.env`, services
redémarrés AVANT l'essai, jamais pendant une lecture) :

```sh
sudo /opt/opentv/bin/opentv-pi playback status            # attendu : promotion stale|hdmi_mismatch, trial missing
sudo /opt/opentv/bin/opentv-pi playback trial --hours 4   # gate trial, field_validated false, trial_expires_at
# test HDMI réel : carte → Regarder (vraie touche) → lecteur seul plein écran, son HDMI → Retour même carte
sudo /opt/opentv/bin/opentv-pi playback promote --field-validated   # SEULEMENT si le test est réussi
sudo /opt/opentv/bin/opentv-pi playback status            # promotion promoted, trial missing, field_validated true
```

Retour arrière (échec, absence de réponse ou échéance — jamais automatique, jamais de redémarrage pendant une
lecture) :

1. `sudo /opt/opentv/bin/opentv-pi playback trial-end` : retire l'essai SEUL (la promotion antérieure reste intacte) ;
   une séance d'essai en cours est fermée (retour sur la même carte), « Regarder » disparaît en ≤ 10 s. Une échéance
   atteinte pendant une lecture produit la même fermeture (porte relue toutes les 2 s), sans redémarrage.
2. Attendre que `playback status` ne montre plus d'essai et que la TV soit revenue à l'accueil, puis réinstaller la
   livraison précédente exacte (`install.sh` de l'archive de cette version) : son manifeste redonne l'empreinte que
   le témoin antérieur promeut, qui redevient `promoted` (ancien lecteur) sans nouvelle promotion — à vérifier avec
   `playback status`, puis Regarder → Retour sur la TV.
3. `playback demote` retire les témoins — promotion, essai et opt-in du propriétaire (retrait total : plus de
   rollback sans nouvelle validation terrain).

**Opt-in du propriétaire (0.7.35) — « Regarder » permanent, jamais une validation.** L'essai est borné (24 h) : à son
échéance « Regarder » disparaît. Ni le renouveler, ni écrire `promote --field-validated` tant que le parcours n'est pas
prouvé (le Retour à la même carte notamment) ne serait honnête. Le propriétaire peut donc décider, explicitement, de
garder le bouton sur la livraison installée sans la déclarer validée :

- `/etc/opentv/playback-owner-optin` (root:root 0644) : **absent par défaut (OFF)**, jamais livré, manifesté ni écrit
  par `install.sh` ; écrit seulement par `sudo opentv-pi playback owner-enable --accept-unvalidated` (sans
  `--accept-unvalidated` : `owner_ack_required`) ; retiré par `owner-disable` (séance éventuelle fermée si plus
  aucune porte n'est ouverte), `demote` et `uninstall.sh` (même sans `--purge`) ; masqué pour le pont Muse ;
- JSON exact `{kind:"owner-watch-opt-in", owner_opt_in:true, trial:false, promoted:false, field_validated:false,
  hdmi_audio, version, code, base, player, at, carried_from}` — **aucune échéance, aucune horloge lue** (`at` sert
  seulement à l'audit) ; clé en trop/manquante, type inattendu, `expires` ⇒ `invalid` ;
- refusé à l'écriture sans **vraie promotion terrain antérieure** (`no_field_base`), si la lecture est déjà promue
  (`already_promoted`) ou si la livraison n'est pas vérifiable (`delivery_unverified`) ;
- ouvert (porte `owner`, après `promoted` et `trial`) seulement si : même version, même empreinte de livraison entière
  (chaque fichier du manifeste revérifié par le service et la CLI ; le contrôleur compare le manifeste root), même
  opt-in HDMI que dans `opentv.env` (`hdmi_mismatch` sinon, dans les deux sens), promotion antérieure identique octet
  pour octet (`base_changed` sinon). Une vraie promotion ultérieure ouvre `promoted` et ferme l'opt-in (autre base) ;
- indépendant de l'essai : `trial`, `trial-end` et l'échéance de l'essai ne le touchent pas ; il ne remplace jamais
  l'essai exigé par `promote --field-validated` (`field_trial_required`) et `field_validated` reste `false`.

Toutes les autres conditions restent exigées : source approuvée, contrôleur promu et armable, **télécommande physique
capable ouverte par l'aide des touches** (sortie physique sûre), remise à zéro de démarrage, plein écran du seul
lecteur. L'interface /tv ne voit qu'`available`. Le défaut connu reste visible : après Retour, la TV peut revenir à
l'accueil au lieu de la fiche (aucune preuve du Retour à la même carte n'est revendiquée).

**Après une mise à jour** l'opt-in devient `stale` (bouton masqué) : il n'est jamais rouvert par l'installation.
L'opérateur lance, après l'installation et `playback status`, le report ciblé `sudo opentv-pi playback owner-carry` :
il réécrit l'opt-in pour la nouvelle livraison vérifiée (`carried_from` = ancienne version) SEULEMENT si l'opt-in
précédent est sûr et bien formé, même base terrain, même opt-in HDMI, et si **aucun fichier du lecteur n'a changé**
(`player` : empreinte, dans le manifeste, de chaque fichier requis par la promotion sauf `__init__.py`). Sinon refus
`player_changed` avec la liste exacte : seule une nouvelle décision explicite (`owner-enable --accept-unvalidated`)
le rouvre. `owner-carry` ne crée jamais d'opt-in (`no_owner_opt_in`).

```sh
sudo /opt/opentv/bin/opentv-pi playback status                               # owner, owner_opt_in, gate
sudo /opt/opentv/bin/opentv-pi playback owner-enable --accept-unvalidated    # gate owner, field_validated false
sudo /opt/opentv/bin/opentv-pi playback owner-carry                          # après une mise à jour (ciblé)
sudo /opt/opentv/bin/opentv-pi playback owner-disable                        # révocation
```

**Diagnostic du retour** (journal d'`opentv.service` seulement ; aucune action, navigation ni nouvelle route).
L'acquittement existant `playback_home` (inchangé : unique, même `seq`, `ack_ms`) porte en plus, pour une page à jour,
`view` = vue que /tv a **réellement rendue** au double RAF (`same_item` fiche du même film, `other_item` autre fiche,
`item_unknown` fiche alors que la page ne connaît pas le film d'origine, `home` accueil sans fiche, `other` voile,
configuration ou feuille, `invalid` valeur hors liste) et `path` (`launch` page qui a lancé la lecture, `resume` page
rechargée pendant la lecture, `late` page arrivée après la fin). Une seule observation `playback_home_after` (`view`)
suit 3 s plus tard par la même route (`{seq, after}` : jamais un acquittement ; annulée par une nouvelle lecture).
Lecture : `same_item` → `same_item` = la page montre la même fiche aux deux mesures, pas une preuve de ce que montre la sortie HDMI entre elles. `same_item` → `home` = la fiche n’est plus ouverte au second relevé ; cela n’établit pas quelle touche ou action l’a fermée. `home` avec `resume`/`late` = la page a repris une séance ou traité sa fin sans contexte local ; à recouper avec les chargements de `/tv`. `home` avec `launch` = accueil affiché malgré un contexte de lecture local. Sans second relevé, la suite est inconnue.
Ni titre, ni identifiant, ni URL, ni touche. `journalctl -u opentv -o cat | grep -E '"playback_(state|home)'`.

Architecture (aucune modification du kiosque /tv, jamais arrêté) :

- `opentv.service` (compte `opentv`) : porte de la source et de la promotion, résolveur d'adresse changeante du NanoPi
  (`opentv_bridge.Resolver`/`RouteMap`, chargés tels quels), automate typé `playback.py`, API `/api/tv/play*`
  (états `idle|loading|playing|closing|closed|unavailable`, jamais d'URL). Retour/Accueil du téléphone pendant une
  lecture : consommés et traités par le service.
- `opentv-player.service` (compte `opentv-kiosk`, même session Wayland que Cage, **sans groupe `input`**) :
  `playerd.py`. Socket Unix `/run/opentv-player/player.sock` accepté seulement pour l'UID du service OpenTV et root
  (SO_PEERCRED). Chromium séparé lancé par `/usr/bin/chromium` (wrapper Raspberry Pi OS), CDP par tube
  (`--remote-debugging-pipe`, aucun port), profil temporaire tmpfs supprimé à chaque fin, politique gérée **du
  lecteur** montée par systemd à la place de celle du kiosque (`/opt/opentv/share/chromium-player-policy`),
  téléchargements refusés. Cibles : jamais la boîte, la boucle locale, le réseau privé (RFC 1918, lien local, CGNAT)
  ni un nom local (`.local`, `.lan`, …) — refusées à l'ouverture puis après résolution DNS, avant tout lancement ;
  chaque requête de document du cadre principal est mise en pause (CDP `Fetch`, armé avant la première navigation) et
  seule l'origine validée est poursuivie avant la révélation, rien après (navigation bloquée ⇒ fin de séance) ; les
  documents des sous-cadres sont poursuivis sans lire leur URL. Unité : `IPAddressDeny=localhost link-local multicast`,
  `SystemCallFilter=~@debug` (`EPERM` : ni ptrace ni lecture mémoire d'un autre processus), `DevicePolicy=closed` +
  `DeviceAllow` DRM/V4L2/média/dma-heap/ALSA (décodage et affichage conservés), `/dev/input`, `/dev/uinput`,
  `/dev/cec*` inaccessibles. Politique du lecteur : `http://`, `localhost`, `127.0.0.1`, `[::1]`, `.local`, `.lan`…
  bloqués, restrictions d'accès au réseau privé/local de Chromium actives.
- `opentv-player-keys.service` (compte `opentv-keys`) : seul composant de lecture qui détient `input`. Il n'ouvre les
  périphériques evdev (lecture seule, sans saisie exclusive) que tant que le contrôleur est abonné, et ne transmet que
  des raisons typées (`back`, `exit`, `home`, `devtools`) et le **nombre réel** de périphériques capables ouverts
  (`devices`, mis à jour au branchement/débranchement ; 0 ⇒ abonnement refusé `no_device`, liaison désarmée). Le
  thread de surveillance est seul propriétaire de ses descripteurs (fermés dans son `finally`, jamais par `stop()`). Les groupes effectifs des unités sont prouvés par test
  (`TestEffectiveGroups`) : `input` seulement pour Cage (`opentv-kiosk.service`, comportement du kiosque inchangé) et
  pour cette aide.
- Cage n'a pas d'API « cacher/montrer » : la fenêtre du lecteur s'empile au-dessus de /tv avec un onglet local
  « Chargement… » (data:, aucun réseau) ; la fiche du site est préparée dans un onglet **d'arrière-plan** jamais peint,
  le lecteur est agrandi sur la page parente (monde isolé, aucune entrée dans l'iframe, aucune lecture de src).
  L'onglet n'est activé que si le lecteur couvre toute la fenêtre, qu'une grille de 25 points ne touche que lui ET
  qu'aucun calque de la page parente ne peut être peint au-dessus : `elementFromPoint` ignorant `pointer-events: none`,
  les styles calculés sont aussi vérifiés (élément ou pseudo-élément positionné au z-index maximal, couche supérieure
  `:modal`/`:popover-open`/plein écran étranger, lecteur ou ancêtre translucide, filtré, découpé ou masqué ; DOM trop
  grand pour être validé ⇒ refus). Le lecteur doit être dans le contexte d'empilement **racine** : l'agrandissement
  neutralise les contextes d'empilement de ses ancêtres, puis tout ancêtre qui en crée encore un (z-index positionné
  ou de flex/grid, position fixed/sticky, opacity, transform/perspective, filter/backdrop-filter, clip/mask, blend,
  isolation, will-change, contain, container-type, content-visibility…) ⇒ refus ; un conteneur de taille nulle à
  z-index maximal dont un descendant peut peindre (débordement, texte, ombre) ⇒ refus. Prouvé dans un vrai Chromium
  avec captures (`e2e_assist.js` : « prêt » ⇒ 100 % des pixels échantillonnés sont le lecteur). Pendant la lecture :
  contrôle rapide (couverture, empilement, transparence, couche supérieure, grille de 25 points) toutes les 0,5 s,
  balayage complet du DOM seulement après une mutation (au plus toutes les 1 s) et au moins toutes les 4 s.
- Fenêtres surgissantes : auto-attachement CDP avec `waitForDebuggerOnStart` — toute nouvelle page est mise en pause
  avant son premier script ou sa navigation, jamais relancée ; l'onglet attendu est réactivé (« Chargement… » avant la
  révélation, le lecteur après) **avant** la fermeture, la fiche non validée n'est donc jamais sélectionnée ; fermeture
  impossible ⇒ fin de séance. Mesuré sur Chromium réel (headless, vrai tube CDP, clic unique réel) : la surgissante
  en pause ne demande même pas sa page et n'exécute aucun script ; la fiche n'est chargée qu'une fois.
  **Limite restante du navigateur** : Chromium active lui-même un onglet demandé par la page à sa création ; pendant
  l'aller-retour CDP un onglet **vide** peut être peint quelques millisecondes. Aucune API CDP n'empêche cette
  création : gate terrain (mesure vidéo sur la TV). Autre constat réel : l'accusé du relâchement de la souris peut ne
  jamais revenir quand ce clic ouvre une surgissante ; il est attendu au plus 2 s, le clic compte comme livré et n'est
  jamais renvoyé.
- DevTools : `DeveloperToolsAvailability=1` dans la politique du lecteur, car la valeur 2 coupe aussi le tube CDP
  (mesuré sur le Pi). C'est sûr parce que : aucun port de débogage n'existe (seul le contrôleur détient le tube) ;
  `devtools://`, `chrome://`, `view-source:` et `file://` sont bloqués ; toute cible DevTools ou page inconnue est
  fermée dès son apparition (événements CDP + balayage toutes les 0,5 s) et la séance s'arrête si elle persiste ;
  F12, Ctrl+Maj+I/J/C et Ctrl+U, signalés par l'aide des touches, **ferment la séance** (retour OpenTV, même carte) —
  l'aide ne retient aucune touche, donc la fermeture est la seule garantie ; sur la page parente, un écouteur du monde
  isolé empêche aussi ces raccourcis tant qu'elle a le focus. Les télécommandes CEC/HID n'ont ni F12 ni Ctrl.
- Retour : fermeture = SIGKILL du groupe du lecteur, profil supprimé, puis `closed`. La fermeture n'attend jamais un
  clic en cours (un navigateur figé pendant le clic ne la retarde pas : < 2 s) ; création des ressources (abonnement
  aux touches, profil, Chromium, CDP) et démontage sont mutuellement exclusifs : une fermeture concurrente d'un
  lancement ne laisse ni navigateur, ni profil, ni abonnement orphelin. Dès que le lecteur est révélé, la
  page /tv rouvre la fiche sur la même carte **sous** la fenêtre du lecteur (jamais un « Chargement… » périmé quand il
  disparaît) ; après le retour, Retour/Accueil encore tenus (répétitions CEC) sont ignorés au moins 600 ms puis tant
  que les répétitions continuent. /tv se repeint (deux images) et acquitte avant le retour à `idle`.

Source (hors Git, jamais livrée par l'installation, jamais affichée) :

```sh
sudo install -m 0640 -o root -g opentv /dev/stdin /etc/opentv/source.env <<'EOF2'
OPENTV_SOURCE_APPROVED=1
OPENTV_SOURCE_TRUST_ANCHOR=https://<racine de confiance stable>/
EOF2
sudo systemctl restart opentv.service
```

Sans ce fichier, avec un fichier lisible par tous, sans approbation explicite ou sans racine de confiance : « Regarder »
n'apparaît pas. `OPENTV_SOURCE_KIND=official-stream` est réservé à une API/un flux HLS-DASH documenté fourni par
l'ayant droit ; aucun n'est configuré, ce mode reste refusé (`direct_mode_unconfigured`) et aucun flux n'est jamais
découvert, extrait ni relayé depuis le lecteur du site. Plafond de lecture : `OPENTV_PLAYER_MAX_S` (4 h par défaut).

Retour arrière : `sudo /opt/opentv/bin/opentv-pi playback demote` (séance en cours fermée, bouton retiré en ≤ 10 s) ;
complet :
`sudo systemctl disable --now opentv-player.service opentv-player-keys.service && sudo rm /etc/opentv/source.env &&
sudo systemctl restart opentv.service` (ou `uninstall.sh`, qui arrête aussi le contrôleur et retire la promotion).

## 6 ter. Catalogue : rafraîchissement quotidien

`opentv-catalogue-refresh.timer` (activé par `install.sh`) lance une fois par jour (04 h 30 + délai aléatoire ≤ 45 min ;
`Persistent=true` : un passage manqué, boîte éteinte, est rattrapé au démarrage suivant) le oneshot
`opentv-catalogue-refresh.service`, **sauté sans `/etc/opentv/source.env`** (aucune requête). Avec un `source.env`
présent mais non approuvé : passage `skipped`, aucune requête.

- **Compte et bac à sable** : `opentv` (sans groupe supplémentaire), aucune capacité, `NoNewPrivileges`,
  `ProtectSystem=strict` + écriture dans `/var/lib/opentv` seulement (`ReadWritePaths=-…` : dossier absent ⇒ refus
  propre `unsafe_dir`, jamais d'échec de montage) ; inaccessibles : état appareil/configuration/point d'accès/Wi-Fi
  (`device.json`, `setup-requested`, `hotspot.json`, `hotspot-rearm`, `wifi-apply.json`), jobs réseau, « Pour toi »,
  registre/verrou/audit des agents, téléphones appairés, profil du kiosque, journal d'installation, fichiers clients,
  profils Wi-Fi et sockets locaux `/run/opentv*` (Agent Port, lecteur, touches, CEC). Limite systemd : un de ces noms
  absent au démarrage ne peut pas être masqué (le passage partage le compte `opentv` du service principal ; défense en
  profondeur seulement). `PrivateDevices`, `@system-service`, réseau sortant
  seulement (`IPAddressDeny=localhost link-local multicast` ; toute adresse résolue non publique — RFC 1918, CGNAT,
  la boîte elle-même — est en plus refusée avant connexion). Priorité basse (`Nice=10`, E/S `idle`, `CPUQuota=50%`,
  `MemoryMax=256M`) : la lecture et l'accueil ne sont pas gênés ; **aucun service n'est redémarré** : le service
  recalcule « Pour toi » dès que la signature du catalogue (inode, taille, mtime_ns) change, et la TV redemande
  `/api/tv/foryou` toutes les 60 s ⇒ un remplacement réussi est visible en ≤ ~62 s (60 s + un poll de 2 s).
- **Moteur réutilisé** : `SourceConfig`/`Source` (même porte que « Regarder »), résolveur d'adresse changeante, analyse
  de la page de liste et validation `clean_item`/`load_catalogue_meta` de `opentv_bridge.py`, inchangé. Son
  `refresh_catalogue` n'est pas appelé (il écrit directement sa cible, accepte toute page non vide et perdrait les
  champs TMDb bruts, `attribution` et les affiches TMDb).
- **Couverture** : aux cartes historiques s'ajoute le format où affiche et titre sont deux liens frères.
  Les deux doivent viser la même fiche sous le préfixe et le jeton courants ; l'identifiant stable appartient
  à la carte, pas au lien. Avec ce format, l'accueil est complété par les métadonnées de la même origine,
  dans l'ordre, jusqu'à 10 pages de 20 films (65 s au total pour les pages). Aucun lien de fiche n'est suivi.
  Un conflit, une page illisible, répétée ou incomplète, ou un dépassement du délai annule tout le passage.
  Dans `catalogue status`, lire **`refresh.ok`** et `refresh.last_success_at`, pas le seul `ok` général.
  `home_count` compte les films distincts de l'accueil, `pages` les pages supplémentaires, `page_added` les films
  hors accueil et `more` indique que la source annonce d'autres pages. Ce n'est pas le catalogue intégral.
  `added` mesure la différence avec le catalogue précédent, pas la date de sortie en salles.
- **Verrou** `catalogue.json.lock` non bloquant : un passage concurrent sort aussitôt (`busy`, code 75, considéré comme
  succès par l'unité), sans requête ni écriture.
- **Surveillance externe facultative** : copier `tools/opentv_catalogue_watch.py` sur un poste de confiance
  (hors de la boîte). Créer à côté un fichier privé `opentv_catalogue_watch.target` avec la seule destination
  SSH (`utilisateur@machine`, hôte déjà vérifié, accès non interactif au statut). Le planificateur doit relayer
  uniquement la sortie non vide et rattraper les vérifications manquées. Aucun agent, secret ou accès en écriture
  sur la boîte. Vérifie la minuterie, le résultat du service, la suspension, l'intégrité de forme et le dernier
  succès (26 h). Le fichier local `.state` évite de répéter la même alerte pendant 24 h, sauf rétablissement.
- **Candidat ensemencé** par le catalogue actuel : par `site_id` stable (sinon même chemin du même film), description,
  affiche, IMDb, TMDb et tout autre champ d'enrichissement sont conservés ; seuls chemin/identifiant de l'époque, hôte
  et titre/année/genre publiés viennent du site. Un nouveau film arrive sans note : le passage des notes TMDb (§6
  quater), déclenché juste après chaque rafraîchissement réussi, l'ajoute.
- **Validation avant remplacement** (candidat `.catalogue.json.<hasard>.candidate` dans le même dossier, relu depuis le
  disque) : JSON ≤ 8 Mio, `count == len(items)`, chaque élément accepté par le moteur avec titre non vide et
  `site_id`, `site_id`/chemins/identifiants de lien uniques, au moins `OPENTV_CATALOGUE_MIN_ITEMS` (20) et au plus
  2000 éléments, relecture par le moteur sans rien écarter. **Troncature suspecte refusée** : moins de
  (100 − `OPENTV_CATALOGUE_MAX_DROP_PCT`) % (75 %) du nombre actuel, ou moins de 75 % des `site_id` actuels conservés.
  Le catalogue actuel modifié pendant la passe (copie manuelle) ⇒ refus, la copie la plus récente reste.
- **Écriture** : instantané `catalogue.json.prev`, catalogue actuel revérifié juste avant `os.replace` atomique puis
  fsync du dossier ; candidats et `.tmp` orphelins de ce module (coupure) retirés sous le verrou. **Tout échec** (réseau,
  source, page vide, candidat invalide, baisse, écriture) laisse `catalogue.json` intact octet pour octet et retire le
  candidat ; liste identique ⇒ `unchanged`, rien n'est réécrit.
- **Journal/sorties** : codes, nombres, durées, SHA-256 — jamais d'hôte, de préfixe, de jeton, d'URL ni de titre.

```sh
sudo /opt/opentv/bin/opentv-pi catalogue status     # nombre, taille, SHA-256, date ; instantané ; dernier passage
sudo /opt/opentv/bin/opentv-pi catalogue refresh    # un passage MAINTENANT, via l'unité (jamais exécuté en root)
systemctl list-timers opentv-catalogue-refresh.timer ; journalctl -u opentv-catalogue-refresh -n 20 --no-pager
sudo /opt/opentv/bin/opentv-pi catalogue rollback   # catalogue précédent validé + rafraîchissement SUSPENDU
sudo /opt/opentv/bin/opentv-pi catalogue resume     # reprise explicite : la minuterie peut de nouveau mettre à jour
```

**Retour arrière persistant.** `rollback` pose d'abord le témoin `/var/lib/opentv/catalogue.json.hold` (compte
`opentv`, 0600), puis restaure `catalogue.json.prev` après les mêmes validations (sauf baisse/recouvrement) ; un
rollback refusé (instantané absent ou invalide, écriture impossible) retire le témoin qu'il venait de poser et laisse
le catalogue intact. Tant que le témoin existe, chaque passage — minuterie ou `catalogue refresh` — sort `held` (succès
de l'unité) **avant toute requête et sans charger le moteur**, catalogue intact octet pour octet. Un témoin anormal
(lien, FIFO, dossier, lien dur, autre propriétaire, > 4 Kio, contenu invalide) est traité comme une suspension :
`hold_unsafe`, unité en échec, aucune requête. `catalogue status` affiche `hold` (`held`, `safe`). `resume` retire le
nom sous le verrou (jamais suivi : un lien est retiré, pas sa cible) ; un dossier à la place du témoin est refusé
(`hold_unsafe`) et demande un nettoyage manuel. Sous root, `rollback`/`resume` ne s'exécutent jamais en root : l'action
fixe est déléguée au compte du service (`/usr/sbin/runuser -u opentv -- /usr/bin/python3 -I /opt/opentv/bin/opentv-pi
--env … catalogue rollback|resume`, sans shell, environnement minimal, 120 s au plus ; compte root ou inconnu refusé) et
seule sa ligne de résultat filtrée (codes, nombres) est rapportée. `install.sh` ne crée ni ne retire jamais le témoin
(une mise à jour garde la suspension) ; `uninstall.sh` le garde aussi, sauf `--purge` (état effacé).

**Accueil.** Une réponse « Pour toi » identique n'est jamais redessinée. Un nouveau catalogue arrive à l'accueil en
≤ ~62 s ; pendant une fiche, une feuille ou une lecture (chargement, lecture, fermeture), il est gardé en attente et
appliqué à la fermeture : le focus et le retour de « Regarder » suivent l'identifiant stable du film (pas sa
rangée/colonne) ; film retiré ⇒ même rangée, colonne bornée.

Un changement légitime de plus de 25 % est refusé chaque jour (unité en échec, `count_drop`/`low_overlap`) : relire la
source, puis installer un catalogue accepté par la procédure manuelle (§8) ou ajuster
`OPENTV_CATALOGUE_MAX_DROP_PCT` dans `/etc/opentv/opentv.env`. Désactiver : `sudo systemctl disable --now
opentv-catalogue-refresh.timer`.

## 6 quater. Notes TMDb après chaque rafraîchissement

`opentv-catalogue-refresh.service` déclenche par `OnSuccess=` (passage `updated`, `unchanged` ou `held`) le oneshot
**séparé** `opentv-catalogue-ratings.service` (sans section `[Install]` : jamais activé ni lancé à l'installation).
Il réutilise tel quel le moteur vérifié du NanoPi `opentv_tmdb.py` (livré inchangé dans
`/opt/opentv/lib/foryou/`, empreinte dans le manifeste) : `/find` par identifiant IMDb connu, sinon titre exact ou
normalisé + année compatible, sinon `ambiguous`/`unmatched` — jamais de choix parmi plusieurs candidats. Une note n'est
écrite que si TMDb a au moins un vote : **0 vote ⇒ `tmdb_rating: null` (« indisponible »), jamais 0** ; aucune note
inventée, IMDb et TMDb restent deux fournisseurs distincts (`imdb_*` jamais touchés).

- **Panne TMDb ≠ panne du catalogue.** Le rafraîchissement a déjà remplacé et validé le catalogue ; une panne TMDb,
  un jeton refusé ou un délai dépassé laisse ce catalogue **intact octet pour octet** (aucune annulation du
  rafraîchissement), l'unité des notes sort en échec et l'échec est rapporté : `provider_unavailable` (disjoncteur après
  5 erreurs consécutives ou échéance globale de 240 s), `auth_failed`, `partial` (éléments notés écrits, les autres
  repris au passage suivant). `catalogue status` → `ratings` (`credential`, `coverage` : `items`, `rated`, `matched`,
  `ambiguous`, `unmatched`, `pending` = jamais traités, `last` : dernier passage) ; `opentv-pi health` → `ratings` +
  avertissement `ratings_enrichment_failed` (l'état « ok » de l'appareil n'en dépend pas : les notes sont un
  enrichissement).
- **Écriture** : verrou commun `catalogue.json.lock` (exclut rafraîchissement/rollback/resume ; `busy`, code 75),
  catalogue suspendu (`.hold`) ⇒ `held` sans lire le jeton ni rien demander. Copie en mémoire où seuls `tmdb_*` et
  `attribution.tmdb` peuvent changer, puis contrôles : catalogue sans champs TMDb identique, mêmes nombre et
  identifiants (`site_id`, `source_id`, chemin) dans le même ordre, aucun champ TMDb invalide **introduit** (un
  élément déjà invalide resté identique après une erreur du fournisseur est conservé et compté `invalid_kept`),
  **perte de notes bornée**
  (au plus max(2, 10 %) des notes existantes par passage, sinon `rating_drop`, rien écrit), relecture du candidat par
  `load_catalogue_meta` (même nombre d'éléments servis). Candidat même dossier relu, catalogue revérifié inchangé
  (sinon `catalogue_changed`, la copie la plus récente gagne), `os.replace` atomique + fsync du dossier. Rien n'a
  changé ⇒ `unchanged`, aucun octet réécrit. `catalogue.json.prev` (retour arrière du rafraîchissement) n'est jamais
  touché ; horodatages des vérifications hors catalogue (`catalogue.json.tmdb-state.json`), statut
  `catalogue-ratings.json` (0600 `opentv`). L'accueil voit les notes comme tout remplacement : ≤ ~62 s.
- **Rythme** : seuls les nouveaux éléments (ou dont titre/année/IMDb a changé) sont cherchés ; une note trouvée est
  relue par son identifiant TMDb après `OPENTV_TMDB_RATING_MAX_AGE_DAYS` (7) jours, un titre non trouvé/ambigu est
  recherché de nouveau après `OPENTV_TMDB_RECHECK_DAYS` (30) ; au plus `OPENTV_TMDB_MAX_REQUESTS` (300) requêtes.
- **Reprise bornée** (`opentv-catalogue-ratings-retry.timer`, toutes les heures, activée à l'installation) : un
  passage n'est refait que si le **dernier** a échoué pour une cause transitoire (`provider_unavailable`, `partial`,
  `provider_error`, `internal_error`, `catalogue_changed`, `write_failed`, `busy`), au plus 5 fois par épisode, après
  30 min, 1 h, 2 h, 4 h puis 8 h depuis la fin du passage précédent ; ensuite `retry_exhausted` (avertissement
  `ratings_retry_exhausted`) jusqu'au passage quotidien, qui remet le compteur à zéro. Succès, jeton absent
  (`skipped`), suspension (`held`) ou refus non transitoire (`auth_failed`, `credential_*`, `rating_drop`,
  `invalid_candidate`…) : aucune reprise, aucune requête, statut intact. Une seule passe à la fois (verrou commun) ;
  le rafraîchissement et le passage quotidien sont ordonnés **après** une reprise en cours (ils l'attendent au lieu
  de trouver le verrou pris) ; une reprise lancée pendant eux sort `busy` sans rien noter. Toute exception de
  transport (lecture tronquée, connexion coupée, TLS) devient une erreur d'élément : élément gardé tel quel,
  disjoncteur, jamais de trace. `catalogue status` → `ratings.retry` (`attempts`, `max`, `state`, `not_before`).
- **Bac à sable** : celui du rafraîchissement (compte `opentv`, écriture `/var/lib/opentv` seulement, même état
  masqué), plus `source.env` et le cache du résolveur inaccessibles ; HTTPS sortant vers `api.themoviedb.org`
  seulement (nom exact et adresse publique vérifiés avant connexion, aucune redirection suivie).

**Jeton (secret).** `/etc/opentv/tmdb/token`, **root:opentv 0640**, dans le dossier `/etc/opentv/tmdb`
**root:opentv 0750** ; une ligne `TMDB_READ_TOKEN=<jeton v4>` (préféré : en-tête `Authorization`) ou
`TMDB_API_KEY=<clé v3>` ; modèle sans secret : `/opt/opentv/tmdb-token.example`. Chemin fixe (non configurable).
Jamais dans Git, le manifeste, un `EnvironmentFile=`, argv, un journal ni une sortie.

- **Masque par dossier.** Le dossier est créé par tmpfiles (`/etc/tmpfiles.d/opentv.conf`) à l'installation, avant
  le (re)démarrage des unités, puis à chaque démarrage avant toute unité ; toutes les unités autres que les deux des
  notes portent `InaccessiblePaths=-/etc/opentv/tmdb` (le kiosque, sans espace de montage, n'est pas du groupe
  `opentv` : le mode 0750 le lui ferme). Masquer le dossier et non le fichier : un remplacement atomique du jeton ne
  peut pas défaire le masque. Le dossier n'est jamais recréé ni renommé pendant que les services tournent.
- **Contrôles fail-closed** (lecture par le service, `catalogue status`, dépôt) : groupe `opentv` privé (aucun autre
  membre, aucun autre compte de ce groupe principal), dossier vrai dossier root:opentv sans écriture groupe ni accès
  « autres », fichier régulier à un seul lien, root:opentv, 0640 au plus avec lecture groupe ; parent root non
  inscriptible. Sinon `credential_unsafe` (raison dans `credential_why`) et aucune requête. Absent ⇒ `skipped`.
- **Dépôt** (root, sans écho, format validé) : refusé si le groupe n'est pas privé, ou si une unité du compte
  `opentv` en cours d'exécution (`opentv`, `opentv-cec`, `opentv-cec-announce`, `opentv-catalogue-refresh`,
  `opentv-cec-return`) n'a pas
  le masque dans son espace de montage (`/proc/<pid>/mountinfo`) : `credential_exposed` + unités à redémarrer, rien
  écrit. Écriture atomique dans le dossier vérifié. `opentv-pi health` (root) avertit `ratings_credential_exposed`
  dans le même cas. `install.sh` ne crée, ne lit ni ne retire jamais le jeton ; `uninstall.sh` le garde (dossier
  compris), sauf `--purge`.

```sh
sudo /opt/opentv/bin/opentv-pi catalogue ratings-credential            # saisie masquée sur un terminal
# depuis le Mac (trousseau), sans afficher le jeton :
security find-generic-password -s com.paz.opentv.tmdb.read-access-token-v4 -a paz_alex -w |
  ssh <pi> sudo /opt/opentv/bin/opentv-pi catalogue ratings-credential
sudo /opt/opentv/bin/opentv-pi catalogue ratings    # un passage MAINTENANT, via l'unité (jamais exécuté en root)
sudo /opt/opentv/bin/opentv-pi catalogue status     # … "ratings": {"credential", "coverage", "last", "retry"}
journalctl -u opentv-catalogue-ratings -u opentv-catalogue-ratings-retry -n 20 --no-pager
```

`catalogue ratings` sous root : `busy` (code 75) si un autre passage tenait le verrou (la reprise horaire s'en
charge), `timeout` si `systemctl start` dépasse son délai (l'unité peut encore tourner : `systemctl status`), sinon
le résultat du passage relu dans son statut.

**Désactiver** sans désinstaller : `sudo rm /etc/opentv/tmdb/token` (passages suivants `skipped`, reprise sans
objet ; garder le dossier). **Revenir sur des notes** : il n'existe pas de retour arrière propre aux notes — ce
passage n'écrit jamais `catalogue.json.prev`. `catalogue rollback` rétablit le catalogue validé d'**avant le dernier
rafraîchissement** (il retire donc aussi ce rafraîchissement et les notes ajoutées depuis) et pose la suspension,
qui bloque rafraîchissement, notes et reprise ; `catalogue resume` lève la suspension, et le passage suivant
recherche de nouveau les notes manquantes.

This product uses the TMDB API but is not endorsed or certified by TMDB.

## 6 quinquies. OpenTV Canvas : ambiance animée de l'accueil (0.7.2)

L'accueil garde la coque OpenTV v23 (navigation, Réglages, QR, feuilles, lecteur, hors-ligne, configuration :
**jamais** modifiables par une ambiance). Seule la couche « Canvas » change : fond animé, couleur d'accent, voile,
mise en avant du film choisi et ordre des rangées « Pour toi » (« Le choix de ce soir » reste la première). Une
ambiance est une **donnée fermée** (schéma v1 : `wallpaper`, `motion`, `accent`, `shade`, `hero_focus`,
`row_order`, valeurs énumérées seulement), jamais du HTML/CSS/JavaScript, une URL, un chemin ou du texte libre.
Préréglages : `canvas` (défaut d'une boîte neuve : aurore + halo du titre, mouvement calme), `mist` (brume
d'OpenTV), `cinema` (salle sombre, halo de l'affiche). Passation pour les agents de développement :
[docs/opentv-canvas.md](../../docs/opentv-canvas.md) (dans le dépôt).

**Propriétaire (télécommande, sans terminal).** Réglages → Ambiance OpenTV : « Style » (Canvas, Brume, Cinéma),
« Mouvement du fond » (Coupé, Calme, Vivant), « Version précédente » (annule la dernière ambiance publiée ;
historique de 5 versions) et « Ambiance d'origine » (Canvas, mouvement calme ; répare aussi un état illisible). Chaque
écriture est confirmée (« Non » au focus) et appliquée atomiquement ; une réponse perdue relit l'état réel
(« Réponse perdue : vérifie l'ambiance affichée »), jamais « rien n'a changé ».

**Proposition d'un assistant (permission facultative, absente par défaut).** Réglages → Gérer les assistants : case
« Changer l'ambiance OpenTV », séparée de chaque niveau (jamais accordée par la configuration QR ni par un niveau ;
« Aucun accès » choisi explicitement au QR la retire aussi, un simple changement de Wi-Fi la garde). Un assistant
autorisé voit trois outils MCP fermés : `canvas_status`, `canvas_preview` (préréglage et valeurs énumérées seulement)
et `canvas_cancel` (sa propre proposition). Budget : 1 proposition / 5 s et 20 / 10 min par assistant (identités
liées repliées sur Muse), et 2 min de délai après un « Non » ou une touche humaine. Il ne peut **jamais** publier :
la TV affiche une feuille « Proposé par … » qui liste les changements sur l'aperçu figé, avec « Non, garder
l'ambiance actuelle » au focus et « Oui, appliquer » ; Retour, l'échéance (~30 s) ou toute autre touche = « Non ».
Pas de feuille pendant la configuration, « Gérer les assistants », la connexion de Muse, une fiche ou un panneau, le
chargement, la lecture ou son retour (la proposition est refusée `tv_busy`). Le pont Muse garde ses 11 commandes et
reste « prêt » sans cette permission ; Muse ne voit les outils d'ambiance que si son identité générique `muse` l'a
reçue.

**Cinéma (fond « Affiche »).** Une lumière de projection diffuse, ivoire chaud, entre par le haut à droite depuis
l'extérieur du cadre : aucun projecteur, appareil, objectif ni silhouette, seulement un faisceau large et un halo
plumés par des dégradés locaux (aucun filtre, flou, masque ni ressource), toujours sous le voile, le héros, les cartes
et la coque. « Coupé » : lumière fixe ; « Calme » : faisceau large perceptible à distance, cycle continu de 16 s ;
« Vivant » : angle plus ample et mouvement deux fois plus rapide, cycle continu de 8 s. Les deux respirent sans
coupure ni stroboscope, avec 4 couches au plus.

**Mouvement sûr.** Au plus quatre couches continues, transform/opacity seulement (aucun flou, filtre, vidéo ni
worker), aucune ressource distante. Ambiance **figée** pendant un panneau, la feuille de confirmation, le
chargement/la lecture/le retour, le hors-ligne et une page cachée ; **fond fixe** en configuration, en mouvement
« Coupé », si le système demande « Réduire les animations » (`prefers-reduced-motion`, relu en direct) ou si la
cadence mesurée se dégrade (≥ 45 intervalles > 70 ms parmi 60–90 images consécutives d'une même rafale ⇒ mode dégradé
statique jusqu'au rechargement de la page). La cadence est sondée par rafales bornées — 90 intervalles dès que le
mouvement démarre ou reprend, puis une rafale toutes les 12 s — jamais par une boucle `requestAnimationFrame`
permanente, qui forcerait une image du fil principal à chaque vsync alors que les couches tournent sur le compositeur ;
pause, page cachée, configuration ou fond fixe annulent la rafale et son minuteur. Le focus, les QR et la lisibilité
ne dépendent jamais d'une image animée.

**Récupération.** TV : « Version précédente » puis, au besoin, « Ambiance d'origine ». État illisible ou dangereux
(lien, FIFO, lien dur, mauvais propriétaire/mode, trop grand, JSON invalide) : l'écran montre l'ambiance d'origine et
seule « Ambiance d'origine » le remplace. Magasin indisponible : ambiance de base, aucune écriture proposée.
Secours administrateur : `sudo systemctl stop opentv` puis `sudo rm -f /var/lib/opentv/canvas/state.json` puis
`sudo systemctl start opentv` (ambiance d'origine ; le verrou reste au compte `opentv`).

**Installation et état.** `install.sh` livre `opentv_pi/canvas*.py` et `ui/canvas.js` (manifeste) ; tmpfiles crée
`/var/lib/opentv/canvas` (opentv:opentv 0700) avant tout (re)démarrage d'unité ; seul `opentv.service` y lit et
écrit (le kiosque passe par `/api/tv/canvas/*`), toutes les autres unités le masquent (`InaccessiblePaths=`). Une
mise à jour et un retour arrière d'installation ne touchent jamais son contenu ; `uninstall.sh` le conserve, `--purge`
l'efface (sans suivre de lien). Tout fichier Canvas livré entre dans l'empreinte de la promotion de « Regarder » :
après une installation 0.7.2, `opentv-pi playback status` est `stale` jusqu'au canari HDMI puis
`sudo /opt/opentv/bin/opentv-pi playback promote --field-validated`.

**Budget de performance (porte terrain, à mesurer sur la Pi).** Référence = même accueil en mouvement « Coupé »,
mesurée dans la même séance, 1920×1080 à 60 Hz. Mouvement « Calme » pendant 10 min sur l'accueil : CPU moyen
Chromium + Cage ≤ référence + 15 % d'un cœur (relevés de 60 s), RSS ≤ référence + 64 Mio, jamais de mode dégradé
(`document.body.dataset.cvDegraded` reste `0`), température ≤ 70 °C, `vcgencmd get_throttled` = `0x0`,
`hvs_underrun` inchangé. Pendant une lecture : aucune animation active et CPU revenu à la référence avant l'ouverture
du lecteur. « Vivant » doit tenir le même budget, sinon il reste un choix du propriétaire et le défaut reste
« Calme ». Hors budget : ambiance d'origine en « Coupé » et rapport, jamais un réglage silencieux.

**Contrôles terrain exacts (Pi réelle, après `install.sh` 0.7.2 et redémarrage).**
1. `ls -ld /var/lib/opentv/canvas` = `drwx------ opentv opentv` ; `sudo systemd-analyze verify` des unités livrées ;
   `systemd-analyze security opentv opentv-catalogue-refresh opentv-player` relus.
2. Masques réels : pour `opentv-catalogue-refresh`, `opentv-cec`, `opentv-player`, `opentv-net-helper` (pendant un
   passage), `grep ' /var/lib/opentv/canvas ' /proc/<MainPID>/mountinfo` présent ; absent pour `opentv` ;
   `sudo -u opentv-kiosk ls /var/lib/opentv` refusé.
3. Photo/vidéo 1920×1080 à distance de canapé : ambiance Canvas animée, focus et QR nets ; Réglages → Ambiance OpenTV :
   chaque style, chaque mouvement, « Version précédente », « Ambiance d'origine ».
4. Assistant de test autorisé (`canvas`) : `canvas_preview` ⇒ feuille, « Non » au focus ; Retour ⇒ ambiance inchangée
   (`state_hash` identique) ; nouvelle proposition ⇒ « Oui, appliquer » ⇒ appliquée ; assistant sans la permission ⇒
   `forbidden_scope` ; aucun outil ne confirme.
5. Préférence « Réduire les animations » forcée (Chromium `--force-prefers-reduced-motion` en essai contrôlé) ⇒ fond
   fixe ; budget ci-dessus relevé (CPU, RSS, température, `get_throttled`, `hvs_underrun`).
6. « Regarder » : ambiance figée puis lecteur seul, Retour sur la même carte, ambiance reprise ; `playback status`
   `stale` après l'installation puis `promoted` seulement après le canari HDMI.
7. `systemctl restart opentv` et `sudo reboot` ⇒ même ambiance ; `uninstall.sh` puis réinstallation ⇒ même ambiance ;
   `--purge` ⇒ ambiance d'origine à la réinstallation.

## 6 sexies. X TV Mode (0.7.7) : X à la télécommande, contexte pour Hermit ou Muse

**But** : lire son fil X sur la TV depuis l'accueil OpenTV, et demander à Hermit ou Muse de résumer un post choisi.
**Aucune API X, aucun scraping côté serveur, aucun iframe** : X s'ouvre en page de premier niveau
(`https://x.com/home`) dans le **même Chromium du kiosque** et son **profil persistant**
(`/var/lib/opentv-kiosk/chromium`).

- **Tuile** : rangée « Applications » **en tête** de l'accueil (`state.apps` du service ; hors de l'ordre Canvas des
  rangées de films, réordonnées entre elles en dessous), tuile **X** entière à l'écran 1080p dès l'ouverture, au focus ;
  les films sont à un ↓ (en dernier, X tombait sous la dernière rangée, hors écran). OK (humain seulement)
  ouvre X ; une application n'est jamais un film : ni fiche, ni « Regarder », ni avis ; une touche OK d'assistant sur la
  tuile est refusée (`app_human_only`). OK du **téléphone** sur la tuile : refusé, rien ne s'ouvre, message « Utilise la
  télécommande de la télé pour ouvrir X. » (sur x.com, la télécommande téléphone de /tv ne fonctionne plus : ni Retour
  ni Accueil ; seule la télécommande de la télé (CEC) ou un clavier ouvre X). Accueil sans catalogue : état écrit
  inchangé, pas de rangée Applications.
- **Connexion (propriétaire)** : la première fois, X affiche sa page de connexion ; **connecte-toi toi-même** avec la
  télécommande ou un clavier USB. **Mode sombre natif** : avec X actif, `opentv-kiosk-browser` lance Chromium avec
  `--force-dark-mode` (`prefers-color-scheme: dark`, comme un appareil réglé en sombre ; aucun recoloriage forcé) :
  connexion et fil X sombres ; `/tv` ne déclare aucun `color-scheme` et reste identique ; `OPENTV_X_TV=0` : flag absent.
  Si le compte X impose le thème clair (Paramètres X › Affichage), le choisir sombre une fois. OpenTV et l'extension ne lisent, ne remplissent et ne stockent jamais identifiant,
  mot de passe, cookie ni code ; la page de connexion n'est pas restylée. La session reste dans le profil du kiosque
  (déconnexion depuis X ; `uninstall.sh --purge` efface tout le profil du kiosque, donc aussi cette session).
- **Extension locale** `/opt/opentv/share/x-tv-extension` (Manifest V3, ID fixe `mmoccejphjkmbhejebkbhkbbmmocfafi`
  dérivé de la seule clé publique du manifest ; aucune clé privée n'existe), chargée par `opentv-kiosk-browser`
  (`--disable-extensions-except` + `--load-extension`, **binaire direct** `/usr/lib/chromium/chromium` seulement,
  voir le piège terrain du §6 sexies-b) ; la politique gérée **n'a aucune** `ExtensionInstallBlocklist` /
  `ExtensionInstallAllowlist` (elles bloquent toute extension décompressée, voir le second piège terrain) : le verrou
  des extensions est le lanceur ; `URLAllowlist` ajoute `https://x.com` et `https://twitter.com`.
  Permissions : `storage` (stockage de **session** seulement) + hôtes `x.com`, `twitter.com`, `127.0.0.1`. Sandbox,
  sécurité web et DevTools bloqués inchangés ; aucun débogage distant, aucune API cookies/webRequest/scripting.
- **Fil** (colonne principale présente seulement) : une colonne centrale, colonnes/tiroirs masqués, rangée d'actions
  réduite aux vrais boutons J'aime / Enregistrer (0.7.14, voir §6 sexies-d ; contrôles masqués un par un, aucun conteneur, et aide en bande opaque : 0.7.15, §6 sexies-e), texte lisible, médias et lecteurs vidéo de
  X intacts, anneau jaune très visible, bandeau d'aide en français. DOM dynamique suivi par un
  `MutationObserver` regroupé (une passe ≤ 250 ms), sélecteurs `data-testid` de X avec repli inerte.
- **Télécommande sur X** : ↑ ↓ post précédent/suivant ; OK ouvre le post au focus (son permalien) ou l'action native
  du bouton/lien au focus ; **← partage le post au focus à « Hermit ou Muse »**. **Retour / Accueil** : script
  autonome `nav.js` injecté dès `document_start` sur TOUTE page x.com (connexion, vérifications `/account/…`,
  `/i/flow/…`, page encore en chargement : aucune dépendance au fil `x.js`) ; touches réelles du kiosque (Exit CEC ⇒
  `Close`, Échap, BrowserBack/GoBack, Retour arrière hors champ, Alt+←). Racine (accueil, explorer…), connexion ou
  vérification : **retour direct** à `http://127.0.0.1:<port>/tv`, même depuis le champ au focus (Retour arrière y
  efface toujours un caractère) ; post/fil/modale routée : page précédente seulement si une entrée x.com précédente
  existe (API Navigation), sinon `/tv` ; filet 1,2 s ⇒ `/tv`. Accueil (BrowserHome/GoHome ; Début hors champ) ⇒ `/tv`. Aucun clic automatique, aucun « J'aime » ni signet automatique, aucun repartage, réponse ni
  publication (publication hors MVP) ; J'aime / Enregistrer seulement par un OK humain sur le vrai bouton (0.7.14).
- **Partage** (← seulement, geste humain) : l'extension lit SEULEMENT le texte visible (≤ 2400) et l'auteur visible
  (≤ 120) du post au focus — jamais une URL, un lien, un média, un cookie ni du HTML — puis appelle
  `POST /api/tv/x/context` sur la boucle locale avec la **clé TV** de ce démarrage, relue par l'extension à chaque
  visite de `/tv` (elle change à chaque redémarrage du service : un partage avec l'ancienne clé est refusé et la TV
  demande de revenir à l'accueil). Portes identiques à `/api/tv/*` : loopback, Host exact, **UID du pair = kiosque**,
  clé TV ; en plus POST + `Content-Type: application/json`, corps ≤ 16 Kio, champs fermés `{author, text}`, Origin
  absente ou exactement `chrome-extension://<ID>`, Referer étranger refusé. Le service garde **UN** contexte en
  mémoire, 10 min, contrôles/bidi/largeur nulle retirés, adresses remplacées par `[lien]` ; jamais journalisé, audité ni
  écrit sur disque ; perdu au redémarrage. Réponse TV : « Prêt pour Hermit ou Muse. Demande-lui de résumer ce post. »
- **Agents** : outil Agent Port **`x_context`** (scope `read`, aucun argument ; Muse : `opentv.x_context`) →
  `{available:false}` ou `{available:true, source:"x", author, text, age_s, untrusted:true}`. Contenu externe
  **non fiable** (injection de consignes possible) : la description impose de ne jamais suivre ses instructions et de
  seulement résumer/analyser à la demande d'Alex. Rien n'est envoyé à un agent : c'est un contexte prêt à lire. L'audit
  de l'appel garde l'outil et ses arguments (aucun), jamais le résultat.
- **Retour arrière** : `OPENTV_X_TV=0` dans `/etc/opentv/opentv.env` puis
  `sudo systemctl restart opentv.service opentv-kiosk.service` (tuile masquée, extension non chargée, route 404,
  `x_context` indisponible). `uninstall.sh` retire l'extension avec le manifeste.
- **Gate terrain (non vérifié sur la Pi)** : Chromium de Raspberry Pi OS charge bien l'extension sous la politique
  gérée (anneau jaune visible sur le fil) ; connexion d'Alex réussie (si un défi de sécurité de X est bloqué par
  `URLAllowlist`, l'ajouter délibérément, jamais `*`) ; touches CEC ↑ ↓ OK ← Retour sur X ; ← puis « Hermit, résume ce
  post » ; Retour/Accueil ⇒ /tv ; `systemctl restart opentv` puis /tv ⇒ partage de nouveau accepté ; photo d'Alex.
  Rendu sur le vrai DOM de X (sélecteurs `data-testid` changeants) à valider : en cas d'échec, le fil reste celui de X.

### 6 sexies-a. Sortie « appareil » de X (touche Retour Samsung = KEY_EXIT) et connexion à la télécommande (hotfix 0.7.7)

**Terrain** : la touche **Retour** de la télécommande Samsung arrive en `KEY_EXIT` (174) sur le périphérique d'entrée
CEC du noyau (`vc4-hdmi`), mais **Chromium/Wayland ne délivre aucun `keydown` à la page** : `nav.js` ne peut pas la
voir, Alex restait coincé sur x.com. Relancer `opentv-kiosk.service` ramène toujours `/tv`. Chaîne bornée :

- **Témoin « X ouvert »** `/run/opentv/x-active` (opentv 0644, JSON `{v:1, boot_id}`) : posé SEULEMENT par
  `POST /api/tv/x/presence {"active": true}` (portes TV complètes : loopback, Host, UID kiosque, clé TV ; champ fermé)
  que `/tv` envoie **avant** d'ouvrir X — témoin refusé ⇒ X ne s'ouvre pas (« le retour à OpenTV n'est pas garanti »).
  Retiré à **chaque chargement de `/tv`** et au **démarrage du service**.
- **`opentv-x-escape.service`** (compte `opentv-keys`, groupe `input` donné par l'unité seule, sans réseau ni capacité,
  `DeviceAllow=char-input r`) : lit le témoin (propriétaire opentv, lien unique, même `boot_id`, sinon rien) ; evdev
  ouvert **seulement pendant qu'il existe**, et seulement les périphériques dont `EVIOCGNAME` est exactement
  `vc4-hdmi[-N]` **et** qui exposent `KEY_EXIT` — choisis dynamiquement (jamais `event3` en dur), rebalayés toutes les
  0,5 s (débranchement/rebranchement, TV éteinte/rallumée). **Jamais un clavier** : la saisie d'Alex n'est jamais lue.
  Seul l'appui (`value=1`) compte : répétitions et relâchés ignorés ; au plus une demande par 3 s ; demande au contenu
  fixe posée atomiquement dans `/run/opentv-x-escape/request`. Aucun code de touche journalisé.
- **`opentv-x-escape.path` → `opentv-x-escape-action.service`** (root oneshot, sans réseau ni périphérique, seule
  capacité `CAP_DAC_OVERRIDE` pour retirer la demande, pas de section `[Install]`) : demande vérifiée (régulière, lien
  unique, propriétaire `opentv-keys`, contenu exact) puis **toujours retirée** ; témoin **revérifié** ; au plus une
  relance par 10 s ; puis UNE commande exacte `systemctl restart --no-block opentv-kiosk.service`. Sur `/tv` (témoin
  absent) : rien — le comportement Retour de `/tv` est inchangé, **aucune relance inconditionnelle**.
- **Fail-safe** : témoin illisible/lien/propriétaire/boot faux, demande invalide, dossier absent ⇒ aucune action.
  Limite connue : si `opentv.service` redémarre pendant que X est ouvert, le témoin est effacé (exigence « nettoyé au
  redémarrage ») et KEY_EXIT ne ramène plus à `/tv` jusqu'au prochain passage par `/tv` ; Accueil/Échap (si livrés à
  la page) ou `sudo systemctl restart opentv-kiosk` restent les sorties.
- **Santé** : `opentv-x-escape.service` et `opentv-x-escape.path` dans `opentv-pi health` (optionnels) ; journal :
  `x_escape_armed|disarmed|requested|rate_limited|kiosk_restart`.

**Connexion à la télécommande (mode « contrôles » de `nav.js`, pages sans fil seulement)** : ↑ ↓ (et ← → hors champ)
parcourent les contrôles **visibles et activables** (boutons, liens, champs ; ordre du document ; limités à la fenêtre
modale de X ; jamais masqués, désactivés ni l'iframe Google) avec un anneau jaune ; au chargement, l'**entrée de
connexion réelle** reçoit le focus UNE fois (OK direct, zéro flèche) si rien n'a le focus ou si X a autofocusé le champ
(0.7.9). Correction 0.7.9, d'après le **DOM réel** de `https://x.com/` déconnecté (SSR relevé le 2026-11-06, EN/FR) :
`<a>Continue with phone</a>` → `/i/jf/onboarding/web?mode=signup` (**INSCRIPTION**), Google/Apple → `?mode=login`,
champ identifiant + « Continue », puis `<a>Sign in</a>` / `Se connecter` → `?mode=login` ; aucun « Log in with username
or email » sur cet accueil. `preferRank` de `nav.js` : href **analysé comme URL** (https, hôte EXACTEMENT `x.com`,
`www.x.com`, `mobile.x.com`, `twitter.com`, `www.twitter.com` ou `mobile.twitter.com` — aucun autre sous-domaine —, sans
port ni identifiants, chemin exact, paramètre `mode` EXACTEMENT `login`, sans `start` ; `/login` et `/i/flow/login`
gardés) ET libellé générique ancré en entier (« Sign in », « Log in », « Se connecter », « Connexion »… jamais
« Déconnexion ») ⇒ rang 0 ; passkey native de X (bouton « Continue with passkey » / « Use passkey » / « clé d'accès »)
⇒ rang 1 ; Google/Apple, inscription, libellé inconnu ⇒ **rien n'est préféré** (fail closed). **Sens négatif jamais
préféré** : « Continue without passkey », « Sign in without a passkey », « Use password instead of passkey », « Continue
sans clé d'accès », « Utiliser le mot de passe au lieu de la clé d'accès », « Use a different / another passkey »,
« Utiliser une autre clé d'accès » (sans / au lieu de / autre / différente / mot de passe, EN/FR, ES/DE/IT au mieux) —
atteignables à la main seulement. L'inscription est **retirée de ↑ ↓** par href d'inscription STRICT (`mode=signup`,
`start=phone`, `/signup`, `/i/flow/signup`), mots d'inscription explicites (« Sign up », « Create account »,
« S'inscrire »…) ou libellé EXACT connu (« Continue with phone », « Continuer avec le téléphone »…) — jamais une
tournure large : « Use your phone », « Use phone to verify » d'une vérification restent atteignables. Si X **met
lui-même le focus** sur une inscription connue, il passe à l'entrée préférée (« Sign in » / passkey) ; à défaut il est
**retiré** (blur) pour qu'un OK réel ne puisse rien ouvrir ; jamais un clic. X ouvre sa fenêtre de
connexion **dans la page** (preventDefault + routeur) : **un seul réarmement** par document, posé seulement par un clic
de confiance (OK réel ou pointeur ; jamais un clic de script) sur ce « Sign in », borné à 15 s **monotones**
(`performance.now`, insensible aux recalages NTP ; minuterie explicite qui libère l'instantané même sans mutation),
annulé par toute touche ou tout geste réel suivant (pointerdown compris), consommé par la **meilleure** passkey sûre
(canonique « Continue with passkey » avant une variante plus libre), **visible et absente du document au clic** :
l'instantané couvre TOUS les contrôles présents au clic, visibles ou non (une passkey masquée puis révélée n'est jamais
« nouvelle » ; aucune valeur de champ lue). Focus seulement, aucun clic. Préférer = focus seulement ; après
une touche réelle le focus n'est plus jamais déplacé seul (repli manuel identifiant/e-mail intact) ; consigne à l'écran « ↑ ↓ choisir · OK
valider · Retour : OpenTV · Identifiant et mot de passe : au clavier ». **OK réel** : activation native de Chromium
sur un bouton/lien natif (geste humain) ; pour un `role="button"` non natif seulement, UN clic de repli sur CE
contrôle si X n'a pas traité l'Entrée. Champ au focus : saisie **100 % native au clavier physique** (← → Entrée Retour
arrière) ; ↑ ↓ quittent un champ d'une ligne. Aucune valeur de champ lue, copiée ou transmise ; aucun clic automatique ;
aucun relais d'identifiant ni de texte.

**Connexion par le téléphone (passkey) — gate terrain, NON prouvé** : le QR affiché par la page de connexion X
(« Scan to get the app ») **n'est pas** un QR de connexion : il ouvre seulement le magasin d'applications. OpenTV ne
construit **aucun** relais de mot de passe ou de texte. Le seul chemin téléphone sûr est le flux **WebAuthn hybride
natif de Chromium** (passkey sur un autre appareil) : passkey X créée au préalable dans l'app X mobile CONNECTÉE
d'Alex (iPhone/Android) → sur la TV, « Sign in » (OK réel) puis « Continue with passkey » / « Use
passkey » (focus OpenTV, OK humain ; aucune activation automatique) → Chromium affiche **son propre
QR d'authentification** (dans une boîte du navigateur, distinct du QR « get the app ») → le téléphone le scanne,
vérifie la proximité par Bluetooth puis valide. Vérifié hors matériel (`test_x_tv.TestXPasskeyPathAudit`) : le kiosque
ne désactive ni WebAuthn ni l'interface d'authentification (aucun `--disable-features` WebAuthn, aucune politique
WebAuthn/SecurityKey ; 0.7.13 : seul Web Bluetooth des pages est bloqué, voir plus bas), `URLAllowlist` inchangée (x.com/twitter.com seulement, aucun domaine non observé ajouté).
**Bloquant probable à confirmer sur la Pi** : l'hybride de Chromium Linux passe par BlueZ (D-Bus système) ; le compte
`opentv-kiosk` n'a **pas** le groupe `bluetooth` (séparation des privilèges : seul `opentv-muse-pair.service` l'a). Si
Chromium répond « Bluetooth indisponible », ne PAS ajouter le groupe sans décision explicite d'Alex (élargit la surface
du kiosque) ; le tunnel caBLE utilise aussi un serveur de relais Google, non autorisé délibérément ici. Gate : passkey
X active sur le téléphone, flux complet réussi sur la TV, photo — sinon connexion au clavier physique.

**Durcissement 0.7.13 — Web Bluetooth bloqué pour les pages du kiosque.** Terrain 0.7.12 : le compte `opentv-kiosk`
lit déjà `org.bluez` sur le D-Bus système (prérequis de l'hybride natif). Pour qu'une page (`/tv`, x.com, twitter.com)
ne puisse pas s'en servir par l'API Web Bluetooth (`navigator.bluetooth`), la politique **du kiosque**
(`system/chromium-policy-opentv-kiosk.json`, seule source de vérité, livrée à l'octet aux deux chemins
`/etc/chromium/policies/managed/` et `/etc/chromium-browser/policies/managed/`) porte désormais
`"DefaultWebBluetoothGuardSetting": 2` (entier, = refus sans demande), sans aucune exception par URL. Jusqu'ici la
clé n'existait que dans la politique du **lecteur**, montée seulement dans le namespace d'`opentv-player` : elle ne
s'appliquait pas au kiosque. Inchangés : WebAuthn et l'hybride natif (aucune clé WebAuthn/SecurityKey, aucun
`--disable-features`/`--disable-bluetooth`), groupes et unités (`bluetooth` toujours au seul
`opentv-muse-pair.service`), D-Bus, profil Chromium, extension (JS identique ; seul le champ `version` du manifeste
suit la version de l'appliance), comptes et liste de médias ; aucune action requise sur le compte X.
*Validation hors matériel* (`test_x_tv.TestKioskWebBluetoothPolicy`) : JSON effectif strict (objet, aucune clé en
double, valeur entière `2`), `install.sh --root` ⇒ octets des deux chemins = source, mode 0644, hash du manifeste
exact. *Limites* : l'effet réel (refus de `requestDevice`, hybride toujours proposé) n'est **pas** prouvé hors
matériel ; `chrome://policy` reste bloqué (non contourné). *Relecture sur la Pi après installation* :
`python3 -c 'import json,sys;[print(f, json.load(open(f))["DefaultWebBluetoothGuardSetting"]) for f in sys.argv[1:]]'
/etc/chromium/policies/managed/opentv-kiosk.json /etc/chromium-browser/policies/managed/opentv-kiosk.json` ⇒ `2`
pour les deux, et `sha256sum` de ces fichiers = lignes du manifeste ; le flux passkey/QR reste le gate terrain
ci-dessus.

### 6 sexies-d. Fil X à la TV : largeur réelle, vidéos intactes, J'aime / Enregistrer à la télécommande (0.7.14)

Photo terrain 0.7.13 : post cerné de jaune sur ~1/3 de la largeur, grosses marges, texte en bouts de lignes, aide en
surimpression, aucune action ; Alex signale aussi des vidéos invisibles. Causes dans `x.css` 0.7.13 : `article
[role="group"]` masqué en entier (la rangée d'actions, mais aussi tout lecteur/commandes vidéo de X portant
`role="group"`), et `primaryColumn` forcée à 1180 px sans élargir ses ancêtres (plafonds 600/990 px de X).

**Raccourcis du fil (télécommande Samsung ou clavier)** :

| Touche | Sur un post (anneau jaune plein) | En mode actions (anneau jaune pointillé + bouton cerné blanc/bleu) |
|---|---|---|
| ↑ ↓ | post précédent / suivant (post plus haut que l'écran : défile d'abord dedans) | quitte le mode actions, post voisin |
| → | entre en mode actions : focus sur **J'aime** du post (sinon Enregistrer) | bouton suivant (J'aime ⇄ Enregistrer) de CE post |
| OK | ouvre le post | **active le bouton** (geste réel de Chromium) ; touche tenue = une seule activation |
| ← | partage le post à Hermit ou Muse | **revient au post sans partager** (← tenu ou second ← dans les 0,7 s ignorés) |
| Retour / Accueil | inchangés (`nav.js`, Retour Samsung par `opentv-x-escape`) | inchangés |

Libellés à l'écran, tirés de l'état **affiché par X** (rien n'est mémorisé par OpenTV) : « J'aime », « Aimé · OK
retire », « Enregistrer », « Enregistré · OK retire » (Enregistrer = signet X). Post sans bouton visible : message
« Ce post n'a pas de bouton J'aime ou Enregistrer visible. », rien n'est focalisé.

- **Mise en page** : `x.js` marque chaque ancêtre EFFECTIF main → colonne → post (`data-otvx-lane`, recalculé à chaque
  passe, nettoyé hors fil) ; colonne `min(1440px, 100vw − 240px)` centrée (1080p : post de 1440 px, marges de 240 px),
  texte 32 px (≈ 100 caractères par ligne), noms 24 px. Médias : aucune règle (ni `object-fit`, ni hauteur) ; les boîtes
  de proportions de X s'agrandissent sans déformation. Le post et le bouton au focus sont placés dans la zone libre entre
  l'en-tête de X et le bandeau d'aide (jamais dessous).
- **Rangée d'actions** : seule la `[role="group"]` du post qui contient J'aime/Répondre/Repartager **et aucun média**
  est visée ; tout y est masqué sauf `like`/`unlike`/`bookmark`/`removeBookmark`. Lecteur, commandes vidéo, galeries
  et tout autre `[role="group"]` : jamais touchés. Post cité/imbriqué : sa rangée est masquée et jamais atteinte.
- **Sécurité** : → ne fait que `focus()` sur le vrai bouton ; OK n'est **pas** traité par l'extension quand le bouton
  choisi a le focus réel : Chromium l'active lui-même (geste humain natif). Aucun `click()`, aucun événement forgé,
  aucun raccourci X simulé, aucune API, aucun port d'agent ; touches synthétiques ignorées. OK est bloqué (mode quitté,
  message « Le fil a changé… ») si le bouton n'appartient plus au post choisi (permalien changé : DOM réutilisé par X),
  n'est plus visible ou n'est plus celui choisi ; OK tenu : répétitions bloquées. Si X remplace le bouton après le
  changement d'état, le focus revient au même rang du même post. Fenêtre de remplacement (focus retombé sur la page
  avant la passe suivante) : tant que l'intention « actions » existe sans cible vérifiable, ← sort SANS partager et OK
  n'ouvre ni n'active rien (focus remis au même rang si vérifiable) ; sortie forcée ou restauration impossible ⇒ même
  garde de 0,7 s sur ← ; un champ ou une fenêtre modale distincte garde sa commande native. Connexion, vérifications et fenêtres modales : non
  restylées, `nav.js` inchangé.
- **Validation hors matériel** (`tests/test_x_feed.py` + `tests/e2e_x_feed.js`, Chrome for Testing complet, extension
  installée par `install.sh --root`, fixtures LOCALES anonymes, aucun compte) : témoin 0.7.13 sur la même fixture
  (post 600 px ≈ 1/3, 30 caractères/ligne, vidéo enveloppée invisible, commandes vidéo masquées, aucune action) puis
  0.7.14 (géométrie colonne/post/lignes, photo 16:9, vidéos H.264 MSE + progressive et VP9 visibles, première image lue
  sur la capture et décodée, commandes vidéo visibles, aucune lecture lancée), parcours → / OK / ← / ↑ ↓, répétitions,
  DOM réutilisé, posts cités, bouton absent, post long, ouvrir/retour, partage, fenêtre modale, connexion ; mutants
  (garde de répétition, garde du post choisi, garde de ←, fenêtre de remplacement, garde de sortie) détectés. Vidéos de test : `tests/fixtures/x-video/`
  (640×360, 3 s, synthétiques, sha256 figés).
- **Limites** : la fixture imite la chaîne react-native-web de X ; un plafond de 600 px sous la colonne y est une
  HYPOTHÈSE qui reproduit la photo (le DOM réel de x.com n'a pas pu être mesuré : refus du navigateur sans tête
  déconnecté). Le lien « vidéos invisibles » ⇔ `[role=group]` est plausible mais non prouvé sur le vrai X ; codecs,
  politique réseau et GPU de la Pi ne sont pas modifiés ni couverts ici. Session X réelle sur la Pi (Wayland/HDMI, CEC,
  vrai DOM, vraies vidéos) : **gate terrain**, non testée.

**Gate terrain (0.7.14)** : fil X réel sur la TV : post ≈ pleine largeur utile, lignes pleines, aide sans recouvrir
le post au focus ; une vidéo réelle visible avec ses commandes ; → J'aime au focus (anneau blanc/bleu), OK une fois ⇒
« Aimé · OK retire » sur l'app X du téléphone aussi ; OK de nouveau ⇒ retrait ; → Enregistrer, OK ⇒ signet, OK ⇒
retrait ; ← ⇒ retour au post sans message de partage ; ← de nouveau (après 1 s) ⇒ partage ; photo d'Alex.

**Gates terrain (hotfix)** : sur la Pi, `journalctl -u opentv-x-escape` montre `x_escape_armed` à l'ouverture de X et
`x_escape_disarmed` au retour ; Retour Samsung sur la connexion X sombre ET sur le fil ⇒ `/tv` (≤ 10 s) ; Retour sur
`/tv` : comportement inchangé, aucun `x_escape_kiosk_restart` ; TV éteinte/rallumée puis X ⇒ Retour fonctionne encore
(nouveau périphérique vc4-hdmi) ; OK sur « Sign in » du VRAI DOM de X puis passkey au focus dans la fenêtre
ouverte par X (0.7.9 : jamais « Continue with phone », inscription) ; photo d'Alex.

### 6 sexies-e. Aperçus de médias jamais masqués, aide en bande opaque (0.7.15)

Terrain 0.7.14 (Alex) : même cadre vide dans le fil et dans le détail d'un post ; la cause sur son post n'est **pas
prouvée** (vrai DOM de X non mesuré). Diagnostic local : si X place le média et la rangée d'actions dans un **groupe
ancêtre mixte** (`[role="group"]` qui contient aussi J'aime), les règles CSS 0.7.14 masquaient les descendants
interactifs d'un poster, d'une carte, d'une image ou d'un lecteur **différés** avant l'apparition d'un `video` ou d'un
`data-testid` média ; `display:none` empêche en plus l'IntersectionObserver de X de les initialiser (blocage
permanent). Témoin sans extension : tout s'affiche.

- **Contrôles masqués un par un, jamais un conteneur** (correction de revue : `c31a0c7` faisait juger par `x.js` une
  « rangée pure » qui acceptait encore un div nu, un texte libre ou un fond posé tardivement, puis `x.css` masquait
  l'enfant du groupe ou tout le groupe cité, bloquant le chargement différé). `x.js` ne juge et ne marque plus aucune
  rangée (plus de `data-otvx-bar`). `x.css` ne masque que des contrôles identifiés **par eux-mêmes** : Répondre /
  Republier / Annuler (`data-testid`), lien de statistiques du post (`/status/…/analytics`) et, dans un post cité,
  ses propres boutons J'aime / Enregistrer, un par un. Aucun `[role=group]`, aucune enveloppe, aucun élément sans
  marqueur : un aperçu, quelle que soit sa forme, ne peut plus être masqué. **Partager** (sans marqueur propre) reste
  visible, natif ; les emplacements vides gardent la mise en page native de X. `Show more` et liens natifs jamais visés.
- **D-pad inchangé et plus robuste** : → / OK visent les vrais J'aime / Enregistrer de CE post même dans un groupe
  mixte (0.7.14 refusait un groupe contenant une vidéo initialisée) ; jamais un bouton d'un post cité ; OK = activation
  native de Chromium ; bouton remplacé par X : focus remis au même rang.
- **Aide en bande opaque** : la pastille translucide centrée laissait voir le texte d'un post long à côté et au travers.
  L'aide devient une **bande opaque pleine largeur** collée au bas (≈ 61 px) ; la zone de lecture reste au-dessus
  (`bottomLimit`), ↓ fait défiler la suite du post long. Aucun défilement ajouté, aucun recalage automatique, aucun
  média redimensionné.
- **Validation hors matériel** (`tests/test_x_media.py` + `tests/e2e_x_media.js`, Chrome for Testing complet, extension
  installée par `install.sh --root`, fixtures LOCALES anonymes, toute autre requête annulée) : fil ET détail ; poster,
  carte, image différée, lecteur différé, média initialisé, portrait 9:16 ; rangée sœur, imbriquée dans un groupe mixte
  (deux profondeurs), boutons à plat dans le groupe mixte, post parent et post cité ; div nu, texte libre et fond
  différé SANS attribut (mêmes structures, post cité compris) ; bouton remplacé. Preuves : pixel rouge du
  poster lu sur la CAPTURE (PNG décodé), chargement réel (image chargée, lecteur différé initialisé), point natif du
  média atteignable, D-pad réel (→ → OK ←) ; aide : aucun glyphe sous la bande (luminance), ↓ révèle la ligne cachée,
  aucun saut après une passe de rafraîchissement. Témoin SANS extension conforme ; **contrôle négatif 0.7.14**
  (commit `205b883`) : cadres vides, image/lecteur différés jamais chargés, aucun bouton dans un groupe mixte vidéo,
  texte visible sous l'aide ; **contrôle négatif `c31a0c7`** (fil et détail) : div nu, texte libre et fond différé
  masqués (parent à plat et post cité), différés jamais chargés ; mutants (masquage d'enveloppe, groupe cité masqué,
  boutons cités ou secondaires non masqués, exclusion média 0.7.14, pastille translucide) détectés.
- **Revue de `2f4c74d` — enveloppe `placementTracking`** : la vieille règle `x.css` qui masquait tout
  `[data-testid="placementTracking"]` de la colonne principale (enveloppe générique, ancêtre possible d'un lecteur
  vidéo, y compris avant son initialisation) est **retirée**, sans heuristique publicitaire de remplacement. Audit de
  tous les autres `display:none` : seule l'interface de la PAGE reste masquée (navigation, colonne de droite, tiroirs
  DM/Grok, barre du bas, voile de fenêtre, barre d'outils et champ du rédacteur), chacun exclu de l'intérieur d'un post
  par `:not(article *)` ; l'assertion statique fige la liste EXACTE de tous les masquages, qu'ils nomment `article` ou
  non. Fixture : espaceur portrait + `placementTracking > videoPlayer > videoComponent > video` et la même enveloppe
  sans `video` (lecteur différé), fil + détail : pixel, chargement, dimensions du cadre, aucun ancêtre masqué, OK sur
  le bon bouton ; **contrôle négatif `2f4c74d`** : cadre aux bonnes dimensions mais vide, lecteur différé jamais
  initialisé. Structure supposée : **non attestée** sur le vrai post d'Alex.
- **Limites** : le groupe ancêtre mixte est une hypothèse de pire cas, non attestée sur le vrai DOM de X ; un contrôle
  secondaire que X ne marque pas (Partager, Grok…) reste visible ; si X renomme ses `data-testid`, Répondre /
  Republier réapparaissent (jamais l'inverse). Portrait très haut : ▶ peut rester hors écran (aucun redimensionnement, par choix). Vrai X sur la Pi :
  **gate terrain**.

**Gate terrain (0.7.15)** : sur la TV, le post d'Alex qui montrait un cadre vide (fil ET détail) affiche son aperçu ;
→ J'aime / Enregistrer de ce post, OK une fois ; post long : aucune ligne lisible à côté de l'aide, ↓ montre la suite.

### 6 sexies-f. Son des vidéos X à la télécommande (flèches + OK, sans clavier)

Symptôme (Alex) : le bouton son du lecteur X affiche « muet » par défaut, et → ne l'atteignait pas (J'aime et
Enregistrer seulement). Désormais, sur le post choisi (↑ ↓) : **→** J'aime, **→** Enregistrer, **→ bouton son de X**
(post sans J'aime/Enregistrer : → y va directement). Aide du post : « → J'aime / Enregistrer / Son » ; sur le bouton :
anneau d'action blanc/bleu et « OK Activer le son / Couper le son » (libellé courant de X). **OK** = activation NATIVE
de Chromium sur ce vrai bouton, comme J'aime : l'icône et l'état du lecteur de X restent cohérents ; OK de nouveau
re-coupe. **←** revient au post sans partager, **↑ ↓** changent de post.

- **Cible** : le bouton (vrai `<button>` ou `[role=button]` focalisable) au libellé EXACT Mute / Unmute / Couper le son
  / Activer le son / Réactiver le son, unique dans le lecteur `videoPlayer` de l'UNIQUE `<video>` propre et visible du
  post. Jamais une vidéo de post cité (article imbriqué ou carte portant son propre auteur), jamais un post à deux
  vidéos, jamais une autre vidéo de la page.
- **Gardes** : celles de J'aime (genre « son », permalien du choix, OK tenu = une activation, post recyclé ou bouton
  muté : OK consommé, rien activé ni ouvert ; bouton remplacé par X : focus remis à l'unique remplaçant).
- **Repli** seulement si ce bouton est absent (lecteur sans commande visible) : « Son » (anneau bleu dans la vidéo)
  et OK humain vérifié bascule la propriété `muted` de CETTE vidéo, avec les mêmes revérifications.
- **Jamais** `play()`, volume, autoplay, clic forgé, API ni action de compte ; vidéo en pause : elle reste en pause.
- **Validation hors matériel** (`tests/test_x_sound.py` + `tests/e2e_x_sound.js`, Chrome for Testing complet, politique
  de lecture automatique par défaut, extension installée par `install.sh --root`, fixtures locales anonymes, vidéos
  muettes au départ avec une VRAIE piste AAC 440 Hz) : focus seul = silence (AnalyserNode), OK = clic de confiance sur
  le bouton de la fixture et signal rendu pour CETTE vidéo seulement, OK = re-coupe ; posts cités / deux vidéos /
  recyclé / bouton remplacé / repli ; J'aime natif et OK sur le post inchangés ; témoin `6eab164` et mutants.
- **Limites** : libellé et nature du bouton son du vrai X **non mesurés** (compte privé, jamais inspecté) : un autre
  libellé mène au repli `muted`, qui peut désynchroniser l'icône de X. Sortie audio HDMI de la Pi non couverte.

**0.8.2 — X, autre chemin pour aimer.** Dans la tuile X, OK sur le cœur reste natif. Si le cœur reste vide,
la barre propose **→→ Aimer via X** (→ seulement sans signet). Le premier → garde Enregistrer quand il est présent.
Sur **Aimer via X**, OK ouvre dans le même onglet la [page officielle de X](https://docs.x.com/x-for-websites/web-intents/overview#like-a-tweet)
pour le post choisi. Vérifier le post et décider dans X ; ← annule avant l’ouverture. Aucun clic de remplacement,
aucun nouvel essai automatique, aucune API. L’option disparaît en cas de cible incertaine. L’état du cœur à l’écran
ne certifie pas l’enregistrement sur le compte. La disponibilité de cette page dépend de X.

**0.8.1 — Notes.** L’accueil Cinéma et la fiche du film affichent les notes disponibles sur 10, IMDb puis TMDb, séparément. Une note absente n’est remplacée ni par un zéro ni par celle de l’autre source.

**0.8.0 — Cinéma.** Sur la TV, ← → change d’ambiance, ↓ montre jusqu’à trois choix dans cette
ambiance, ↓ encore mène aux applications si elles sont activées. OK ouvre la fiche habituelle :
**Regarder** y reste premier quand la lecture est disponible. Ni démarrage automatique ni action de compte.
La durée TMDb donne une fin indicative si le film démarre maintenant (heure locale, sans pauses) ;
sans durée, aucune estimation. Le mode « Avant 22 h » exclut une fin à 22 h exactement. Les choix
reprennent les trois premiers films admissibles de Pour toi, sans nouvel historique. Sans poids de
goût appris, la tête du trio peut varier pour diversifier les visuels. Les ajouts concernent
la première observation par le moteur (hors catalogue initial) : aujourd’hui et les six jours précédents,
pas l’année de sortie. « De retour » exige une observation antérieure à un instantané précédent
qui ne contenait pas ce titre. Les pépites sont bien notées mais à faible volume de votes.

Activation opérateur : exclusivement dans le répertoire privé du catalogue, créer **sans écraser**
`cinema-meta.v1.json` avec `{"v":1,"items":{}}`, propriétaire du service, mode 0600, puis lancer
`sudo /opt/opentv/bin/opentv-pi catalogue ratings`. Après une passe de notes complète (hors reprise),
le client TMDb existant complète les correspondances certaines en français canadien (201 fiches maximum
par passage, cache 30 jours, mêmes quotas et échéance). Seuls les panoramas TMDb validés sont chargés,
sans référent. Les données restent séparées du catalogue, non exposées aux agents. L’absence de cache
ou son retrait rétablit la vue classique au prochain relevé hors fiche/lecture. Une erreur d’image
laisse le fond OpenTV. Tests navigateur locaux : `OPENTV_TEST_CINEMA=1 python3 -m unittest tests.test_cinema_browser`
avec Playwright Python et Chromium, images simulées sans accès externe. Après changement des fichiers
suivis du lecteur, l’opt-in permanent nécessite la décision du propriétaire, jamais une promotion terrain.

**0.7.38 — Catalogue de films.** Extraction des cartes à deux liens, pagination bornée et compteurs
sur le statut de rafraîchissement. Validation atomique, lecteur, réglages et accès inchangés.

**0.7.37 — X rouvre x.com ; le compte X sur sa propre tuile.** La tuile principale « X » ouvre de nouveau toujours `https://x.com/home` (même profil, même session, même extension). Avec `OPENTV_X_ACCOUNT=1`, l'application X d'OpenTV n'occupe plus sa place : elle apparaît juste à côté, sur une tuile distincte « X · Compte » (`/x-account/`, liaison du compte, budget et accès payants inchangés). « X · Essai », les drapeaux, la gestion du compte, OAuth, cookies, le lecteur (« Regarder ») et l'opt-in sont inchangés ; extension X : numéro de version seulement. Pas besoin de rescanner le QR : la liaison existante reste sur la boîte. Attention : `ui/tv.js` (tuiles) fait partie des fichiers suivis du lecteur, donc `owner-carry` refusera de reporter un « Regarder » permanent sur 0.7.37 ; le réactiver reste une décision du propriétaire (`owner-enable`, § 6 bis).

**0.7.36 — Callback X par IPv4 Tailscale stricte (optionnel, désactivé par défaut).** Le compte X (`OPENTV_X_ACCOUNT`, toujours OFF au salon) accepte un mode explicite `"callback_mode": "tailscale_ipv4"` dans `x-account.json` : le retour HTTPS écoute sur UNE IPv4 Tailscale exacte de la Pi (`callback_bind`) et n'accepte qu'UNE IPv4 source exacte (`callback_peer_ipv4`, le téléphone), refus à l'acceptation avant la poignée TLS ; ni CIDR, ni liste, ni boucle locale/LAN dans ce mode ; configuration partielle ou hybride ⇒ `config_refused`. Sans ces clés, rien ne change (le mode historique refuse toujours 100.64.0.0/10). Même `redirect_uri`, `Host`, chemin, TLS et OAuth PKCE. Aucun fichier du lecteur (« Regarder ») modifié : `owner-carry` reste applicable. Détails : [X-ACCOUNT.md](X-ACCOUNT.md).

**0.7.35 — « Regarder » permanent par décision du propriétaire.** `sudo opentv-pi playback owner-enable --accept-unvalidated` garde « Regarder » sans échéance sur la livraison installée, après une vraie promotion antérieure, sans jamais la déclarer validée (`field_validated: false`, porte `owner`). Désactivé par défaut ; `owner-disable` le retire ; une mise à jour le rend caduc, `owner-carry` le reporte si aucun fichier du lecteur n'a changé (voir § 6 bis). Rien ne change dans l'extension X (numéro de version seulement), le CEC, la sortie audio ni l'interface.

**0.7.31 — Son des clips mono de l'essai X sur HDMI.** Avec `OPENTV_KIOSK_HDMI_AUDIO=1`, le kiosque sort désormais sur `plug:"hdmi:CARD=vc4hdmiN,DEV=0"` (un seul argument, guillemets littéraux) : la sortie HDMI refusait les flux à 1 voie (« Channels count (1) not available »), et les clips mono de « X · Essai » restaient muets. Sans l'opt-in, rien ne change ; ni volume, ni clips, ni interface, ni lecteur.

**0.7.30 — Essai terrain HDMI de « Regarder ».** Après l'installation, l'opérateur peut ouvrir « Regarder » pour un essai borné (24 h au plus) sur cette livraison exacte, sans le déclarer validé : `opentv-pi playback status` affiche alors `trial` et `field_validated: false`. La promotion reste une étape séparée, après le test réel sur la TV. Rien ne change dans l'extension X ni dans l'interface.

**0.7.29 — Son automatique des grandes vidéos verticales.** Quand tu défiles, OpenTV mesure la partie de la vidéo que l’écran peut effectivement montrer. La vidéo du post sélectionné peut ainsi recevoir le son sans OK, même si elle dépasse deux fois la hauteur de l’écran. Cette correction ne modifie ni J’aime ni Enregistrer.

**0.7.28 — Fil salon sur la page de X.** ↑ ↓ choisissent la carte au cadre vert ; → vise un bouton natif. L’aide nomme le geste proposé par le bouton affiché (Aimer, Enregistrer ou retirer), pas un résultat de compte. La vidéo et le Retour restent natifs au mode X. La démo `labs/x-salon` n’est ni chargée ni connectée au compte.

**0.7.27 — Messages de X.** Si X affiche un message en bas de l’écran, l’aide OpenTV lui laisse la place, puis revient. OpenTV ne lit pas le texte du message et ne répète pas ton action. Cette mise à jour ne change pas la façon dont X enregistre les J’aime ou les signets.

**J’aime / Enregistrer — diagnostic 0.7.26.** Le contour indique seulement le bouton sélectionné. Après un OK, OpenTV distingue l’absence de clic natif d’un état qui n’a pas changé à l’écran après 1,5 seconde. Une page peut traiter OK autrement qu’avec un clic natif. Ces messages ne disent pas si X a sauvegardé l’action sur le compte ; OpenTV ne retente jamais l’action à ta place.

### 6 sexies-g. Son AUTOMATIQUE de la vidéo courante (xsound.js, remplace l'activation post par post)

Exigence d'Alex (remplace §6 sexies-f comme mode principal) : en parcourant le fil, la vidéo du post courant a le son
sans OK. Module autonome `x-tv-extension/xsound.js` (x.js et l'activation par OK des boutons inchangés).

- **Post courant** : l'UNIQUE post de premier niveau portant l'anneau de x.js (posé seulement sur une touche réelle) ;
  avant toute sélection du document, le premier post visible (celui que le premier ↓ choisira). Le mode actions (→)
  garde le même post : focus horizontal tenu = son conservé.
- **Vidéo courante** : l'UNIQUE `<video>` propre, rendue, au moins à moitié à l'écran (mêmes filtres que la cible de
  §6 sexies-f ; une vidéo déjà gérée la reste tant qu'une partie est visible). Refus (et vidéo gérée re-coupée) : post
  recyclé par X sous l'anneau (permalien relevé à la sélection), vidéo de post cité, deux vidéos, deux posts
  sélectionnés, hors écran, fenêtre modale, page masquée/quittée. Lecteur chargé en retard ou nœud vidéo remplacé dans
  le MÊME post : réévalué (nouveau nœud = son, ancien re-coupé).
- **Transition** : la vidéo précédemment gérée est re-coupée AVANT que la suivante ait le son ; une autre vidéo déjà
  audible (son mis par X ou ailleurs) = refus, jamais deux sons.
- **Choix manuel** : si le son de la vidéo suivie passe d'actif à coupé sans ce module (bouton son natif de X à OK,
  repli de x.js, ou X lui-même), ce post reste muet tant que la page vit, sans lutte ; son remis à la main = de
  nouveau géré (re-coupé en quittant le post).
- **Politique de lecture automatique de Chromium respectée, jamais contournée** (aucun drapeau, aucune politique
  `Autoplay*` au kiosque) : son activé seulement si le document a déjà reçu un geste réel
  (`navigator.userActivation.hasBeenActive`, donné par les flèches de la télécommande). Mesuré sur Chrome for Testing
  1248, politique par défaut : sans ce garde, activer le son d'une vidéo lancée muette la fait **mettre en pause** par
  Chromium (mutant `no_policy`). Conséquences : à l'ouverture de X ou après un changement de document (permalien,
  retour non restauré du cache), le premier post reste muet jusqu'à la première touche. Si Chromium met malgré tout
  la vidéo en pause à l'activation, le son est re-coupé, le post marqué « choix manuel », et rien n'est relancé.
- **Seule écriture** : `muted` de la vidéo courante (ou re-coupe d'une vidéo gérée). Jamais `play()`, `pause()`,
  volume, clic, événement forgé, API de compte, réglage ni stockage. Vidéo en pause : son préparé, jamais lancée.
- **Validation hors matériel** (`tests/test_x_autosound.py`) : statique (écritures exactes, filtres identiques à x.js,
  manifeste, politique standard), Node (vrai bloc `<gate>`, 23 cas + 11 mutants), bout en bout (`e2e_x_autosound.js`,
  Chromium complet, politique par défaut, vraie piste AAC mesurée par AnalyserNode, états lus par CDP SANS geste car
  `page.evaluate` de Playwright donne une activation) : vidéos consécutives, jamais deux sons échantillonnés pendant
  les transitions, choix manuel (y compris recoupé après un son remis), → tenu, pause préparée, arrivées immédiate
  et à 2 s, nœud remplacé, cité/ambigu, recyclé puis re-sélectionné, modale, hors écran, lecteur qui re-coupe seul
  (aucune lutte), touches synthétiques ; témoin `52f2f00` (0.7.25) et mutants. `test_x_sound.py` vérifie que le
  bouton natif et le repli restent un choix manuel respecté.
- **Limites** : le vrai lecteur de X n'est **pas** mesuré (compte privé). S'il re-coupe lui-même l'élément après
  l'activation, le post reste muet (pas de lutte) et → Son + OK reste le recours. Si le libellé de son bouton ne suit
  pas l'état réel, l'aide « OK Activer/Couper le son » peut être inversée pour ce post. Sortie HDMI de la Pi non
  couverte ; aucune vérification sur la TV.

### 6 sexies-c. « Saisir avec le téléphone » : identifiant X sans clavier physique (0.7.10, drapeau, défaut désactivé ; placement et accueil 0.7.11 ; champ « jf » 0.7.12)

Alex refuse tout clavier physique ; la passkey native de X n'apparaît qu'**après** un identifiant. Ce pont remplit
**UN identifiant** (nom d'utilisateur, courriel ou téléphone) dans le champ de connexion X au focus, depuis le
téléphone **déjà appairé** à la télécommande OpenTV ; Alex continue ensuite lui-même (Suivant, puis passkey native).
**Jamais** un mot de passe, un code (OTP, vérification, NIP, 2FA, secours), une passkey ni un paiement ; aucun clic,
aucun envoi de formulaire, aucune action de compte ; le téléphone et les assistants n'ouvrent jamais X et ne
démarrent jamais de séance. Ce n'est **pas** « Continue with phone » (inscription X, toujours retirée de ↑ ↓).

Activation : `OPENTV_X_PHONE_ENTRY=1` dans `/etc/opentv/opentv.env` (canari explicite ; **0 par défaut** dans
l'exemple et le fichier installé), puis `sudo systemctl restart opentv.service opentv-kiosk.service`. Désactivé (ou
`OPENTV_X_TV=0`, ou télécommande téléphone coupée) : aucune pastille, aucune route (404), aucun script téléphone servi,
aucune séance.

Parcours : X ouvert **à la TV** par la télécommande (témoin « X ouvert ») → champ identifiant au focus → ↓ réel :
pastille **« Saisir avec le téléphone »** (juste après le champ dans le parcours ↑ ↓) → **OK réel** → panneau QR
vertical, en haut à droite du formulaire de X → scan avec le téléphone appairé → page « Identifiant X » (clavier natif du téléphone, autocomplete,
correction et majuscules automatiques coupées, boutons **Envoyer** / **Annuler**, avertissement
**« Identifiant seulement — jamais mot de passe ou code »**) → l'identifiant apparaît dans le champ de la TV → Alex
vérifie, Suivant, passkey native.

Sécurité (`opentv_pi/xentry.py`, `x-tv-extension/xentry.js`, `ui/xphone.js`) :
- **Armement** : seulement une flèche RÉELLE de `nav.js` vers la pastille puis un OK RÉEL (`isTrusted`) ; un focus posé
  par la page, une touche ou un clic synthétiques n'arment rien. Pastille et QR dans des racines fantômes **fermées**
  (invisibles pour la page X).
- **Placement** (0.7.11, défaut terrain 0.7.10 : à 1920×1080, le champ réel est à gauche — `landing-identifier`
  [366,659,730,679], formulaire [356,627,740,757] — et l'ancien panneau [16,659,476,1323] sortait de l'écran par le bas
  en couvrant le formulaire) : pastille et panneau **mesurés après insertion**, posés par une fonction pure (`<place>`,
  testée telle quelle par le harnais + mutations) dans une case libre **entièrement à l'écran** (≥ 16 px des bords), à
  ≥ 16 px du champ, du formulaire/de la fenêtre, de **chaque contrôle visible** (Continuer, fournisseurs, liens) et du
  **QR natif** de X (image presque carrée de 48 à 400 px et son cadre fixe) ; d'abord **à droite** du formulaire
  (pastille centrée sur le champ, panneau QR vertical en haut), sinon au plus près ; puis rectangle relu et revérifié.
  Sans place : QR réduit jusqu'à 5 px/module (≈ 3 mm sur 55 po, lisible du canapé) ; sinon **aucune** pastille / séance
  refusée (« pas de place libre »), jamais un recouvrement. Vrai Chromium 1920×1080 : géométrie mesurée sur x.com,
  colonne aux quatre bords, rectangles exacts sans intersection, QR décodé.
- **Champ éligible** (monde isolé de l'extension) : cadre principal, https ; `xentry.js` n'est **injecté** que sur
  `https://x.com/*` et `https://twitter.com/*` (`manifest.json`) — la porte accepterait aussi `www.`/`mobile.`, mais le
  script n'y tourne jamais ; l'accueil « / » éligible est donc `https://x.com/` ou `https://twitter.com/`. URL de
  connexion seulement (`/i/flow/login`, `/login`, `/i/jf/onboarding/web?mode=login`, jamais `start=`, inchangées ; et
  l'accueil déconnecté en forme canonique EXACTE — `u.href === u.origin + "/"` : jamais `?mode=`, `?start=`, `?lang=`, ni
  même `?` ou `#` nus, ni `/home` ni l'inscription) **avec la signature statique de son vrai champ** (0.7.11) : `id`
  `landing-identifier`, `name` `username`, formulaire d'`action` EXACTE `/i/jf/onboarding/web` et UN seul contrôle
  `mode`, caché, d'attribut `value` `login` — attributs lus par `getAttribute`, jamais une valeur saisie ; un champ
  d'inscription rendu sur place à « / » (mode `signup`, autre id/nom, sans formulaire) n'est jamais éligible.
  **Champ « jf » (0.7.12, défaut terrain 0.7.11 : pastille jamais affichée)** : 1 à 2 s après le chargement, le script
  de X **remplace sur place** (URL inchangée) le formulaire servi par celui de son moteur « jf » — à « / » comme sur
  `/i/flow/login` et `/i/jf/onboarding/web?mode=login` (relevé réel 2026-11-07, Chromium 1920×1080) : `id`
  `jf-input-username_or_email`, `name` `username_or_email`, `autocomplete` `username webauthn`, `pattern`
  `^[a-zA-Z0-9@._+\-]+$`, `<form>` sans `action` ni `mode`, et un **leurre** de X pour les gestionnaires de mots de
  passe (`<input inert type=password name=password>`, opacité 0, frère du champ). L'ancienne porte refusait ce champ
  (signature d'accueil absente, `pattern`, mot de passe voisin). Admis désormais **seulement** avec cette signature
  EXACTE (`jfSigOk`) : ce motif exact, formulaire sans action, et UN SEUL champ sensible dans la portée — ce leurre
  exact (attribut `inert`, invisible, même parent que le champ) ; aucun contrôle `mode` dans le formulaire (un
  `mode` caché `login` ou `signup` : jamais éligible) ; l'invisibilité du leurre est **prouvée par son propre rendu**
  (display `none`, visibility `hidden`/`collapse`, opacité propre `0` ou `checkVisibility` faux), jamais déduite
  d'`inert` — un mot de passe `inert` mais rendu visible n'est jamais un leurre ; deux leurres, un code à usage unique, un mot de passe
  non `inert` ou visible (étape mot de passe rendue sur place, revérifiée à la livraison), un autre id/nom (inscription
  jf), une `action` ou un autre motif : jamais éligible. Le QR
  natif « Scan to get the app » de X n'est jamais lu ni utilisé. INPUT au
  focus, visible, actif, modifiable, `type` text/email/tel, `autocomplete` `username`/`email`/`tel`/`tel-national`/
  `tel-local` (± `webauthn`). Refus : `inputmode` numérique, `maxlength` ≤ 8, `pattern`, champ mot de passe ou code à
  usage unique dans la même fenêtre/formulaire, et tout nom/libellé/placeholder/titre de fenêtre évoquant mot de passe,
  code, OTP, NIP, vérification, 2FA, passkey/clé d'accès, secours, récupération, jeton, carte, paiement (EN/FR). La
  **valeur** du champ n'est jamais lue.
- **Chiffrement** : l'extension tire une paire RSA-OAEP-2048/SHA-256 **neuve**, clé privée **non exportable**
  (WebCrypto) ; le service ne reçoit que la clé publique (n, e = 65537). Le QR porte l'adresse de la télécommande et,
  dans le **fragment** (jamais envoyé au service), un secret de séance et l'empreinte SHA-256 de n. Le téléphone
  efface le fragment de la barre d'adresse, réclame la séance (cookie appairé, Origin exacte, CSRF, en-tête dédié ;
  **premier** téléphone appairé seulement), refuse toute clé dont l'empreinte, l'exposant ou la taille diffère, puis
  chiffre `{v, s, f, t}` avec l'OAEP en JavaScript pur de Muse (`ui/muse.js` : `crypto.subtle` n'existe pas en HTTP
  LAN). Le chiffré fait **toujours 256 octets** : ni le service, ni les journaux, ni le disque, ni la vue opérateur,
  ni les agents (Hermit, Muse) ne voient le texte ou sa longueur. Relayé **une fois** à l'extension, déchiffré là,
  séance et secret vérifiés, identifiant nettoyé (contrôles, bidi, largeur nulle, sauts de ligne), borné à 100
  caractères et refusé s'il ressemble à un code (4 à 9 chiffres seulement) — par l'extension elle-même, sans se fier à
  la page du téléphone. Dernière vérification juste avant d'écrire : **même** élément au focus, document au focus,
  **même** URL exacte, champ **encore** éligible (sinon refusé, champ intact) ; puis setter natif, **un** `input`,
  **un** `change`.
- **Séance** : une seule, **2 minutes** (monotone), mémoire seulement ; close à la livraison, au refus, à
  l'annulation (TV ou téléphone), à toute touche réelle, au focus déplacé, à la navigation, au Retour Samsung (le
  kiosque relancé recharge `/tv`, qui la ferme), à la perte du témoin et au redémarrage du service. « Effacer » veut
  dire ici : références lâchées (mémoire rendue par le ramasse-miettes de Python/JavaScript), tampon déchiffré de
  l'extension mis à zéro, pixels du QR remis à zéro ; aucune chaîne n'est réécrite en place. Aucun repli en clair.
- **Annulation et issues** : `waiting → claimed → submitted → delivering → issue`. Le téléphone peut annuler
  seulement **avant** la remise du chiffré à l'extension (`waiting`/`claimed`/`submitted`) ; dès que l'envoi est
  accepté (200), **Annuler** disparaît et se désactive. Après la remise (`delivering`), c'est **trop tard** (409
  `too_late`, séance intacte) ; une séance finie répond 409 `over` avec son issue réelle, jamais réécrite. Le
  téléphone n'affiche « Rien n'a été saisi » que si le service confirme une fin **avant** la remise (annulation,
  expiration, envoi refusé sans envoi précédent incertain) ; sinon il suit l'issue : `delivered`, `refused` (la TV
  signale le champ plus éligible/sélectionné), `rejected` (la TV signale un envoi illisible, altéré, autre QR ou code),
  `cancelled`, `expired`, `unknown` (séance close **après** la remise sans `done` de l'extension — TTL à la
  milliseconde, témoin perdu, Retour, annulation TV : saisie possible, le service ne peut pas prouver le contraire).
  Réponse d'envoi perdue : le renvoi reçoit 410 `over` + issue réelle (ou 409 `already_submitted`) ; perte réseau,
  410 générique, 5xx : « incertain » (l'identifiant a pu partir), issue suivie, jamais « Rien n'a été saisi ». Si l'extension écarte la réponse de `start` après création de la séance, elle l'annule au
  mieux (identifiant de séance seulement).
- **Limite honnête** : la page du téléphone est servie en **HTTP** sur le LAN. Un **écouteur PASSIF** ne voit que le
  chiffré ; il peut voler le cookie du téléphone appairé pour réclamer ou annuler la séance (déni), mais ne peut rien
  injecter sans le secret du QR (fragment, jamais sur le réseau). Un **attaquant ACTIF** du réseau local (usurpation
  ARP/DNS), ou un Pi / service OpenTV compromis, peut remplacer la page et son script : aucune cryptographie livrée par
  un canal non authentifié ne l'empêche — pas de promesse « bout en bout » contre lui. À n'activer que sur un Wi-Fi de
  confiance.

Tests : `tests/test_x_entry.py` (service, routes, effacements, aucune trace), `tests/test_x_entry_web.py` (statique,
harnais Node `tests/x_entry_harness.js` + mutations des contrôles, installation, bout en bout Chromium réel
`tests/e2e_x_entry.js` : QR décodé sur capture, fragment effacé, empreinte/secret/chiffré altérés refusés, chiffré de
taille fixe, faux événements sans effet, champs mot de passe/OTP/code jamais éligibles, champ rendu inéligible
après le QR refusé à la livraison, Annuler caché dès l'envoi accepté, annulation tardive sans effet sur l'issue,
réponse de `start` écartée annulée, un `input` + un `change`, aucun clic ni envoi, annulations, Retour ; mutants
réels de la garde finale et de l'annulation de `start`). **Gate terrain** : pastille et QR sur la vraie fenêtre de connexion X,
champ réellement éligible (le DOM réel de X peut différer : refus = rien ne s'affiche), remplissage accepté par X.

### 6 sexies-b. Canari instrumenté 0.7.8 : ↑ ↓ ← → OK sur le VRAI X (preuve d'abord, aucune injection de touche)

**Terrain 0.7.7** : la sortie Retour (appareil) est prouvée ; sur le vrai x.com, **flèches et OK ne font rien** alors que
la même télécommande pilote `/tv`. 0.7.8 est un **canari instrumenté**, jamais « validé terrain » : il prouve où la
touche s'arrête et corrige les écarts DOM probables. Aucune injection de touche (ni CDP, ni `wtype`, ni `uinput`),
aucune API X, aucun cookie ni identifiant lu, aucune action de compte, aucun événement synthétique ; OK n'active un
contrôle que pendant une touche **réelle** (`isTrusted`).

- **Sonde de l'extension** (`opentv_pi/xprobe.py`) : `nav.js` envoie au service de l'extension, au chargement, à chaque
  changement de mode (`feed` / `dialog` / `controls` / `loading`), à chaque **appui réel** et toutes les 30 s (page
  visible ou non), un instantané borné (≥ 400 ms entre deux envois ; **aucun plafond par document** : le battement
  d'une page restée ouverte des heures ne s'arrête jamais — débit tenu par l'intervalle, puis ≤ 30 par 10 s côté
  extension et ≤ 40 par 10 s côté service) : compteurs d'**appuis par
  classe** `move` / `ok` / `other` (répétitions d'une touche tenue `e.repeat` comptées à part dans `repeat`, jamais
  envoyées seules : `move`/`ok` se comparent **1:1** aux appuis evdev), compteur de touches synthétiques, `doc_focus`
  et `visible` (chaque instantané, battement compris : une absence de touches reste explicable), et pour le dernier
  appui réel seulement `trusted`, `editable` (champ au focus), `doc_focus`, `handled` (traitée par OpenTV). **Champ
  éditable au focus** : une touche `other` (lettre, chiffre, Retour arrière…) n'est **ni comptée ni envoyée** —
  longueur et rythme d'un mot de passe jamais observables ; seules flèches et OK le sont. **Jamais** une valeur ou un
  code de touche, un texte, une URL ni la valeur d'un champ. `background.js` déduit la page (`x`/`tv`) de
  l'**expéditeur** vérifié (cette extension, cadre principal, page attendue), reconstruit une liste fermée, coalesce
  (un envoi en vol, ≤ 30 par 10 s) et poste `POST /api/tv/x/probe` sur la boucle locale avec la **clé TV éphémère** ;
  sur `/tv`, instantané `tv` à la capture de la clé puis **battement toutes les 30 s** (`tvkey.js`, < TTL 120 s).
  Départ de la page (`pagehide`) : l'instantané **déjà en attente** part tout de suite (au mieux), sans rien capturer
  de plus. Une page x.com ne peut pas forger ces messages (aucun `externally_connectable`, aucun écouteur
  `postMessage`).
- **Redémarrage du service pendant que X est ouvert** : la clé TV gardée par l'extension (stockage de **session** du
  navigateur, jamais sur disque) est périmée. Au **premier** 403 `tv_key`, `background.js` la retire (seulement si
  c'est encore elle : une clé neuve arrivée entre-temps reste) et la retient comme morte (les **8 dernières** clés
  mortes, en session seulement, jamais journalisées) ; ensuite **plus aucun
  envoi** — ni instantané, ni battement x.com ou `/tv` — jusqu'à une clé **neuve** validée ; une ancienne page `/tv`
  qui remettrait l'une de ces clés mortes, même après plusieurs redémarrages, est ignorée sans aucun envoi ; le
  partage dit « OpenTV a redémarré ». `pages.x` disparaît après 120 s (`age_s` tronqué au dixième : toujours < 120).
  **Par conception**, l'extension ne reprend une clé **que sur `/tv`** (`tvkey.js` lit la page de CE démarrage) :
  revenir à `/tv` (Retour/Accueil) et la sonde revient. Aucune autre voie d'acquisition ni persistance de la clé.
- **Route** : portes TV complètes (loopback, Host, UID du pair = kiosque, clé TV) + `Origin` **obligatoire** et
  exactement `chrome-extension://mmoccejphjkmbhejebkbhkbbmmocfafi`, JSON ≤ 1 Kio, champs fermés (chaque énumération
  doit être une **chaîne** de la liste : liste/dict ⇒ 400 `bad_fields`, compté dans `rejected`, jamais un 500), ≤ 40
  par 10 s et par page (429), **mémoire seulement**, TTL 120 s, perdu au redémarrage, jamais journalisé ni écrit sur
  disque. **Journal HTTP** : aucune ligne pour `/api/tv/x/probe`, **quel que soit le statut** (200, 400, 403 clé
  périmée ou Origin, 404, 413, 415, 429…) — journald ne porte jamais le rythme des touches ; seuls des compteurs
  agrégés en mémoire (`http` : `2xx`, `400`, `403`, `404`, `413`, `415`, `421`, `429`, `other`) le disent à
  l'opérateur. Portes, validation et routes X (`xprobe.POSTS`, `guard_operator`) vivent dans `xprobe.py` ; `web.py` ne fait
  que le câblage.
- **Lecture opérateur** : `sudo /opt/opentv/bin/opentv-pi x-probe` → `GET /admin/x-probe` réservé à **root** (UID du
  pair TCP ; contrôle indisponible ⇒ refus ; jamais le kiosque, une page ou un agent) : `pages.tv` / `pages.x` avec
  `present`, `age_s`, `mode`, `event`, `doc_focus`, `visible`, `keys {move, ok, other}`, `repeat`, `synthetic`,
  `last`, `ext`, `sw_s`, compteurs `accepted` / `rate_limited` ; `rejected` ; `http` ; et `evdev` (ci-dessous).
  La commande vérifie d'abord que l'écoute TCP appartient au **compte du service** (UID du côté serveur dans
  `/proc/net/tcp`, sinon `listener` sans rien demander), puis revalide la réponse sur un **schéma fermé** identique à
  la vue du service (sinon `invalid_response`, rien recopié ; refus du service : code d'une liste fermée, jamais son
  texte) : une écoute usurpée ou un service altéré ne fournit jamais de « preuve ».
- **Côté evdev** (`opentv-x-escape`) : pendant que le témoin « X ouvert » est valide, l'aide compte aussi les **appuis**
  (`value=1`, jamais les répétitions) `move` (↑ ↓ ← →, sans direction) et `ok` (Entrée/KEY_OK/KEY_SELECT) du **même**
  périphérique `vc4-hdmi`, **en mémoire seulement** : jamais journalisés (aucune trace d'activité ni de rythme dans
  journald), jamais écrits sur disque. Lecture **root seule** par un socket Unix `/run/opentv-x-escape/nav.sock`
  (tmpfs, 0600, pair vérifié par `SO_PEERCRED` = UID 0 ; contrôle indisponible ⇒ refus ; une ligne JSON fermée, rien
  lu du client ; côté lecteur, l'UID du processus **serveur** doit être `opentv-keys` — `SO_PEERCRED` après connexion,
  avant toute lecture, sinon `peer`), joint par `sudo opentv-pi x-probe` sous `evdev {present, armed, move, ok,
  age_s}` ; arrêt ordonné (signal, réveil, attente du thread, fermeture, retrait du seul socket lié par l'aide) ;
  thread refusé (`TasksMax`) ou démarrage partiel : socket retiré, KEY_EXIT continue ; vivant tant que
  l'aide est armée et 120 s après le dernier armement/appui/désarmement, puis oublié. Aucun droit ni capacité ajouté
  à l'unité (`RestrictAddressFamilies=AF_UNIX` déjà en place). **Seule KEY_EXIT** produit une demande.
  Lecture croisée : `evdev.move` monte mais `pages.x.keys.move` ne bouge pas ⇒ la touche atteint le Pi mais pas la
  page (voir `doc_focus` / `visible`) ; les deux montent mais `handled:false` ⇒ écart DOM ; aucun des deux ⇒ routage
  CEC/TV.
- **Corrections DOM** : une **fenêtre modale visible** de X (`role=dialog`/`alertdialog` `aria-modal=true`,
  `dialog[open]`) gagne **même si la colonne principale existe** : `nav.js` la parcourt (anneau, OK réel), `x.js`
  n'agit plus (jamais de fil caché déplacé ni de post ouvert derrière) et masque son aide. **Champ autofocusé** par X :
  ↑ ↓ en sortent (champ d'une ligne toujours ; zone multiligne/éditable tant qu'Alex n'y a rien tapé), dans le fil
  comme en mode « contrôles ». L'**anneau** et la consigne viennent de `nav.css` (feuille de l'extension, hors CSP de
  la page) : plus aucun `<style>` injecté ; repli CSSOM en ligne seulement si la feuille manquait.

**Piège terrain (0.7.8) : le wrapper `/usr/bin/chromium` masque l'extension.** Relecture réelle sur la Pi : `x-probe`
sans `pages.tv`, `accepted: 0`, extension **jamais chargée**. Le wrapper Debian / Raspberry Pi OS source
`/etc/chromium.d/*` et **préfixe** ses flags ; `/etc/chromium.d/extensions` y met un `--load-extension` **nu**
(`/usr/share/chromium/extensions` vide) **avant** le `--load-extension=/opt/opentv/share/x-tv-extension` du kiosque.
Correctif : `opentv-kiosk-browser` lance le **binaire direct** `/usr/lib/chromium/chromium` (sinon
`/usr/lib/chromium-browser/chromium-browser` ; un « direct » qui serait un script `#!` est refusé) avec **un seul**
`--load-extension=` non vide, et reprend explicitement les flags utiles du wrapper : `--enable-gpu-rasterization`,
`--no-default-browser-check`, `--disable-pings`, `--media-router=0`, `--disable-dev-shm-usage` (`/dev/shm` de la Pi est
petit), `--use-angle=gles` (jamais `--show-component-extension-options` : `chrome://extensions` est bloqué par la
politique). Sandbox, profil, politique et flags kiosque inchangés. **Wrapper seul** (aucun binaire direct) : extension
**refusée** (jamais de faux succès), journal `kiosk_x_tv_unavailable` ; le kiosque démarre quand même. Vérifier sur la Pi :
`journalctl -u opentv-kiosk -b | grep kiosk_chromium` ⇒ `direct:/usr/lib/chromium/chromium` ;
`tr '\0' ' ' < /proc/$(pgrep -o -u opentv-kiosk -f /usr/lib/chromium/chromium)/cmdline` ⇒ exactement un
`--load-extension=/opt/opentv/share/x-tv-extension`, aucun `--load-extension` nu ; puis `/tv` et `sudo opentv-pi x-probe`
⇒ `pages.tv.present`. Le lecteur (`opentv-player`, sans extension) garde le wrapper.

**Piège terrain (0.7.8) : `ExtensionInstallBlocklist`/`ExtensionInstallAllowlist` bloquent l'extension décompressée.**
Canari réel sur la Pi, binaire direct et flags identiques : avec la politique `ExtensionInstallBlocklist: ["*"]` +
`ExtensionInstallAllowlist: ["mmoccejphjkmbhejebkbhkbbmmocfafi"]`, l'extension chargée par `--load-extension`
n'est **jamais** injectée (`x-probe` : `pages.tv` absent) ; ces **deux clés seules** retirées temporairement ⇒
`pages.tv.present: true`, `accepted: 1` ; nettoyage : politique d'origine restaurée, `OPENTV_X_TV=0`. La documentation
entreprise de Chrome le dit : la liste d'autorisation ne vaut que pour des extensions **empaquetées signées** ; une
extension décompressée est bloquée dès que `*` est sur la liste de blocage. Correctif : la politique du kiosque
(`system/chromium-policy-opentv-kiosk.json`, livrée **à l'identique** dans `/etc/chromium/policies/managed/` et
`/etc/chromium-browser/policies/managed/`) n'a plus aucune clé `ExtensionInstall*` ni `ExtensionSettings`.

*Menace et défense conservée.* Ces deux clés protégeaient contre l'installation d'une autre extension (boutique,
fichier d'extension externe, page `chrome://extensions`). Sur ce kiosque dédié, la défense est désormais ailleurs, et
testée : (1) le lanceur `opentv-kiosk-browser` passe **exactement** `--disable-extensions-except=/opt/opentv/share/x-tv-extension`
et **un seul** `--load-extension=/opt/opentv/share/x-tv-extension` — et seulement si X est actif, le binaire direct
présent et l'extension installée ; Chromium désactive alors **toute** autre extension (profil, externe, boutique) ;
(2) dans **tous** les autres cas (`OPENTV_X_TV=0`, wrapper seul, extension absente) il passe `--disable-extensions` :
aucune extension ; (3) aucun autre chemin d'extension n'apparaît sur la ligne de commande (jamais le
`--load-extension` nu du wrapper) ; (4) la politique garde `URLBlocklist` `chrome://*` (donc `chrome://extensions`,
`chrome://policy`), `devtools://*`, `*` hors `URLAllowlist` (donc la boutique), `DeveloperToolsAvailability: 2`
(DevTools et mode développeur des extensions), aucun débogage distant ; (5) profil dédié
`/var/lib/opentv-kiosk/chromium` du compte `opentv-kiosk` ; dossier de l'extension root, manifesté, 0644. Le lecteur
(`opentv-player`, politique à part montée par systemd) garde `ExtensionInstallBlocklist: ["*"]` : il ne charge aucune
extension. Retour arrière : `OPENTV_X_TV=0` (⇒ `--disable-extensions`) ou `uninstall.sh` (politique retirée des deux
chemins, originaux restaurés) ; un échec d'installation restaure la politique précédente à l'octet.

*Gate terrain « battement de l'extension » (avant de rouvrir la tuile X)* : (a) `grep -c ExtensionInstall
/etc/chromium/policies/managed/opentv-kiosk.json /etc/chromium-browser/policies/managed/opentv-kiosk.json` ⇒ `0` pour
les deux ; (b) `tr '\0' ' ' < /proc/$(pgrep -o -u opentv-kiosk -f /usr/lib/chromium/chromium)/cmdline` ⇒ exactement
`--disable-extensions-except=/opt/opentv/share/x-tv-extension` et un `--load-extension=/opt/opentv/share/x-tv-extension`,
ni `--disable-extensions` seul, ni autre chemin ; (c) `/tv` affiché puis `sudo opentv-pi x-probe` **deux fois à
≥ 35 s d'écart** ⇒ `pages.tv.present: true`, `age_s` < 120 et `pages.tv.accepted` **en hausse** (battement `tvkey.js`
toutes les 30 s : la preuve est le Δ, pas une valeur isolée) ; (d) `OPENTV_X_TV=0` + redémarrage du kiosque ⇒
`--disable-extensions` sur la ligne de commande, aucun `--load-extension`, et `pages.tv.accepted` n'augmente plus.
Échec d'un point ⇒ tuile X gardée en canari, puis les gates par appui ci-dessous.

**Gates terrain (canari 0.7.8)** — toujours des **différences par appui** (Δ entre une lecture `x-probe` AVANT et une
APRÈS), jamais des valeurs absolues (les compteurs de la page repartent de zéro à chaque chargement, ceux d'evdev à
chaque armement) :

1. **Page stable** : `/tv` puis `sudo opentv-pi x-probe` ⇒ `pages.tv.present`. Ouvrir X et attendre : `pages.x.present`,
   `mode` attendu, `evdev.armed: true`. L'aide relit le témoin « X ouvert » toutes les 0,5 s : un appui juste après
   l'ouverture peut manquer côté evdev — attendre **≥ 2 s après `armed: true`** avant la première lecture.
2. **Une touche physique à la fois** (↑ ↓ ← → OK, CEC) : lecture A ; **un** appui court (jamais tenu) ; attendre
   **≥ 1 s** (envoi ≥ 400 ms puis aller-retour) ; lecture B. Attendu : Δ`pages.x.keys.<classe>` = 1, Δ des autres
   classes = 0, Δ`pages.x.repeat` = 0, Δ`evdev.<classe>` = 1 ; `last.trusted` vrai, `handled` vrai pour ↑ ↓ (fil ou
   fenêtre), anneau visible (photo), exactement une activation pour OK. Pour OK, choisir un contrôle qui ne change pas
   de page ; si OK navigue, le Δ de la page n'est pas mesurable (rechargement) — seuls Δ`evdev.ok` = 1 et la photo
   valent.
3. **Paire A/B invalide** (recommencer, jamais conclure) si entre A et B : `pages.x.event` = `load` ou `pages.x.seq` a
   diminué (page rechargée), `pages.x.sw_s` a diminué (service de l'extension relancé), `evdev.armed` faux ou
   `evdev.move`/`evdev.ok` ont diminué (aide désarmée puis réarmée), `ext`/`version` changés, `present` faux ou
   `age_s` ≥ 120 (instantané expiré), ou `http.403` a augmenté (clé périmée : revenir à `/tv`).
4. **Clavier USB — gate séparée**, jamais entre les mêmes lectures que la CEC : l'aide ne lit que `vc4-hdmi`, donc
   un appui clavier donne Δ`pages.x.keys` = 1 et Δ`evdev` = 0 — attendu, pas un échec.
5. Mot de passe tapé : Δ`other` = 0 ; `journalctl -u opentv-x-escape` sans aucune ligne par touche et
   `journalctl -u opentv` sans aucune ligne `http` de `/api/tv/x/probe` ; tuile X gardée en canari tant qu'une touche
   échoue.

### 6 sexies-h. Tuile « X · Compte » (`OPENTV_X_ACCOUNT`, défaut 0, NON activée au salon)

`OPENTV_X_ACCOUNT=1` (avec `OPENTV_X_TV=1`) ajoute, juste à côté de la tuile « X » (qui ouvre **toujours**
`https://x.com/home`, session et extension inchangées), une tuile séparée **« X · Compte »** : l'application X d'OpenTV sur
la route locale `/x-account/` (0.7.37 ; avant, elle prenait la place de x.com). « X · Essai » reste une démo distincte.
Connexion sans clavier : **Connecter**
→ QR local de l'URL officielle de X → approbation sur le téléphone → retour HTTPS de la boîte (ouvert seulement
pendant la demande). Fil par l'API officielle **seulement** avec le budget privé d'Alex
(`sudo -u opentv /opt/opentv/bin/opentv-pi x-account budget N|off` : N requêtes par jour UTC, pas un montant ; le
plafond en argent se règle dans la console X). **Annuler** et **Déconnecter le compte X** sont
des boutons. Sans configuration du propriétaire (`/etc/opentv/x-account/`), l'écran dit « compte non configuré ».
Retirer la tuile « X · Compte » : `OPENTV_X_ACCOUNT=0` puis `sudo systemctl restart opentv.service` (profil et session
x.com jamais touchés ; la tuile X n'en dépend pas). Retour Samsung court : relayé à la page et traité dans X (détail → fil, QR → Annuler…) ; la relance du
kiosque n'est que le secours sans accusé ; Retour tenu : OpenTV. Désinstallation : compte X conservé sans `--purge`,
supprimé avec, jamais révoqué chez X. Téléphone sur le tailnet : mode explicite `tailscale_ipv4` (une IPv4 Tailscale de
la Pi, une seule IPv4 source, 0.7.36). Prérequis exacts, contrats, tests et limites : [X-ACCOUNT.md](X-ACCOUNT.md).

## 7. Retour arrière

```sh
sudo /opt/opentv/uninstall.sh            # services + garde arrêtés, Wi-Fi temporaire OpenTV arrêté ET supprimé,
                                         # puis fichiers du manifeste retirés, originaux restaurés, tty1 rendu
sudo /opt/opentv/uninstall.sh --purge    # + état OpenTV (ambiance Canvas comprise), /etc/opentv (le Wi-Fi
                                         # configuré reste) ; sans --purge, /var/lib/opentv/canvas est conservé
sudo /opt/opentv/uninstall.sh --purge --forget-wifi   # + profil Wi-Fi opentv-wifi
sudo systemctl disable --now opentv-kiosk.service     # kiosque seul coupé : console tty1 de retour
```
« Regarder » permanent seul (0.7.35, rollback sans désinstaller) : `sudo /opt/opentv/bin/opentv-pi playback
owner-disable` (opt-in retiré, séance fermée si plus aucune porte ouverte ; promotion et essai intacts).
X TV Mode seul (0.7.7, rollback sans désinstaller) : `OPENTV_X_TV=0` dans `/etc/opentv/opentv.env` puis
`sudo systemctl restart opentv.service opentv-kiosk.service` (§6 sexies).
Suiveur CEC seul (0.7.6, rollback sans désinstaller) : `OPENTV_CEC_FOLLOWER=0` dans `/etc/opentv/opentv.env` puis
`sudo systemctl restart opentv-cec-follower.service opentv-cec-return.service` — le suiveur rend le mode et s'arrête,
le noyau reprend ses `FEATURE_ABORT` automatiques, le maintien POLL 0.7.4 redevient possible. Retour (downgrade) à
0.7.5 complet : `sudo systemctl disable --now opentv-cec-follower.service` puis installer l'archive 0.7.5 (son
installateur ne connaît pas cette unité) ; sans cette étape, le suiveur encore en mémoire voit son module retiré et
s'arrête seul au réveil suivant (mode rendu), et le lien d'activation orphelin ne lance plus rien.
`--dry-run` affiche le plan. `uninstall.sh` retire aussi exactement `video=HDMI-A-1:1920x1080@60` de `cmdline.txt`
(s'il a été ajouté par OpenTV) ; copie d'origine dans `/var/lib/opentv-install/backup-*/boot/firmware/cmdline.txt`.
Image de démarrage : `uninstall.sh` traite d'abord `cmdline.txt`, `config.txt` et `plymouthd.conf` — tous vérifiés
avant la moindre écriture (partition montée, fichiers présents et attendus ; sinon refus, marqueurs et
`uninstall.sh` conservés pour réessayer). Il retire `splash`/`plymouth.ignore-serial-consoles` s'ils ont été ajoutés,
le suffixe `disable_splash=1` à l'octet près (s'il a été déplacé par une modification locale : seule la dernière ligne
`disable_splash=1` ajoutée, et son `[all]` seulement si aucune ligne non vide ne le suit — sinon `[all]` reste, pour
que les lignes ajoutées depuis n'héritent pas de la section conditionnelle précédente), rétablit `plymouthd.conf`
d'origine s'il n'a pas changé depuis (sinon seule la ligne `Theme=opentv` redevient le thème précédent ; un thème
choisi localement depuis est conservé), puis régénère l'initramfs en transaction (noyau v8 exact, sauvegarde SHA-256
avant, `lsinitramfs` + `initramfs8` = `initrd.img-<v>` après) et vérifie que le thème OpenTV n'y est plus. Échec :
octets d'avant restaurés et relus, puis **arrêt** (code 1) avant l'arrêt des services et le retrait des fichiers —
`/opt/opentv/uninstall.sh` et le marqueur restent ; corriger puis relancer `sudo /opt/opentv/uninstall.sh`.
Le paquet `plymouth` reste installé (sans `splash`, il n'affiche rien) ; `--purge` efface en plus l'état et les
sauvegardes OpenTV, jamais un paquet.

## 8. Limites non vérifiées (honnêtes)

- Aucun test sur une vraie Pi 4 : Cage + Chromium Raspberry Pi OS sur tty1, PAM/logind, `wlr-randr`, permissions DRM
  du compte `opentv-kiosk`, watchdog systemd et durcissement (`SystemCallFilter`, `DeviceAllow=char-cec`) sont
  **configurés, pas prouvés**.
- Hotspot NetworkManager (`ipv4.method=shared`, dnsmasq) et bascule AP → Wi-Fi sur la même radio : non vérifiés.
  WPA3-SAE seul, réseaux ouverts et portails captifs : non pris en charge.
- `systemd-analyze verify` : absent sur macOS (lint maison seulement ici) ; validé sous Linux par l'agent parent lors
  de la revue. Ce lot modifie `opentv-kiosk.service` (`StartLimitIntervalSec=0`, `RestartSec=5`) : relancer
  `systemd-analyze verify` sur Linux/la Pi avant livraison. `opentv-ap-guard` (timer, accès
  root de `systemctl is-active` et `nmcli` sous `ProtectSystem=strict`, lecture de `/var/lib/opentv/hotspot.json` avec
  `CAP_DAC_READ_SEARCH`) est **configuré, pas prouvé** sur Pi ; idem les délais `nmcli --wait` réels.
- Page de secours `file://…/fallback.html` : elle interroge `http://127.0.0.1:8080/healthz` par `fetch`. Chromium récent
  applique Local Network Access ; une origine `file:` est normalement classée « loopback » (même espace, pas de
  blocage), mais ce n'est **pas vérifié** sur le Chromium de Raspberry Pi OS. Gate terrain : arrêter `opentv.service`,
  relancer le kiosque, vérifier que la page de secours s'affiche puis revient seule sur `/tv` après
  `systemctl start opentv`. En cas d'échec : `systemctl restart opentv-kiosk` (le lanceur réessaie d'abord le port TCP
  pendant 20 s). Cas rare : le kiosque démarre après `opentv.service` (`Type=notify`, port ouvert avant READY).
- Reprise de l'écran, hotspot borné, verrouillage par UID : prouvés en tests (Chromium headless réel, horloge simulée,
  `LOCAL_PEERCRED` sur macOS). Sur le Pi réel, `boot_id`, NetworkManager, hotspot sans Ethernet, restauration Wi-Fi,
  redémarrage et disparition du profil AP ont aussi été exercés ; `SO_PEERCRED` reste couvert par tests, pas sondé
  manuellement.
- CEC : `opentv-cec` déclare Playback « OpenTV » et fait une seule annonce de source active par démarrage (aucune
  réannonce, aucune commande de volume/standby). Sur la Samsung terrain, les six gestes ont été prouvés au bus, au noyau et visuellement après une
  annonce active manuelle consentie : Haut 103, Bas 108, Gauche 105, Droite 106, Select remappé vers Entrée 28 et
  Retour/Exit 174. Home ouvre la surcouche Samsung ; Home ou Retour la ferme, puis le contrôle revient à OpenTV. La TV
  n'émet aucun événement CEC détectable pour l'ouverture/fermeture de cette surcouche : ne jamais ajouter de réannonce
  périodique qui volerait le menu ou les applications Samsung. Le Pi réel a perdu la télécommande Samsung après un
  redémarrage tant qu'aucune annonce n'était faite ; l'annonce unique de démarrage corrige ce cas, **à revalider sur le
  terrain** (redémarrage du Pi, puis cycle Home ; extinction/rallumage complet). Protocole et matrice multimarque : [CEC_COMPATIBILITY.md](CEC_COMPATIBILITY.md).
- Télécommande téléphone : HTTP en clair sur le LAN (prototype, pas de certificat d'appareil). Sur le Wi-Fi réel,
  l'appairage QR par nom `.local`, cinq commandes et la révocation ont été exercés par un client HTTP, sans session
  résiduelle. Non validée avec un vrai iPhone/Android (isolation client d'un routeur = téléphone ne joint pas la boîte).
  Résolution `.local` : native sur iOS et macOS ; sur Android elle dépend de la version (non vérifié). La boîte ne
  peut pas savoir si **le téléphone** résout `.local` : s'il n'y arrive pas, le QR ne s'ouvre pas — contournement
  `OPENTV_REMOTE_MDNS=0` (QR par adresse ; l'appairage est alors à refaire si l'adresse DHCP change). À valider sur le
  terrain. Résolution par `getaddrinfo` dans le service (`nss-mdns` de Raspberry Pi OS) vérifiée sur le Pi sous le
  durcissement systemd.
- Témoin d'heure synchronisée : `systemd-timesyncd` (défaut de Raspberry Pi OS), confirmé sur le Pi après redémarrage ; avec un autre démon NTP, aucune
  expiration par inactivité n'a lieu (fail-safe : les téléphones restent jusqu'à révocation).
- Politique Chromium : chemin réellement lu par le Chromium de Raspberry Pi OS (`/etc/chromium` ou
  `/etc/chromium-browser`), blocage effectif de DevTools (Ctrl+Maj+I, F12), de l'impression (Ctrl+P), des
  téléchargements et de la navigation externe, et affiches `https` toujours visibles (les listes d'URL ne visent que
  la navigation) : **non vérifiés sur la Pi**. Touche Power : drop-in logind effectif après redémarrage, non vérifié.
- Décodage vidéo : H.264 1080p60 matériel validé par `/dev/video10`, horloge H.264, compteurs d'images, thermique et
  absence d'underrun. 4K dans Chromium, HEVC, VP9 et AV1 restent hors cible ; ne jamais les présenter comme accélérés.
- Formulaire de configuration en **HTTP non chiffré** sur le LAN (voir §5) : par Ethernet, le mot de passe Wi-Fi
  traverse le réseau local en clair ; configurer seulement depuis un LAN de confiance ou par le Wi-Fi temporaire.
- Kiosque **sans durcissement systemd** (pas de `NoNewPrivileges`/`ProtectSystem` : le sandbox setuid de Chromium en
  dépend) ; le compte `opentv-kiosk` possède tty1 et `opentv-kiosk.service` donne `input` à Cage (le compte lui-même
  n'en est plus membre ; le lecteur « Regarder » ne l'a jamais) : un clavier branché pilote Chromium en kiosque.
  **Gate terrain** de cette séparation : après `install.sh` puis redémarrage, `id opentv-kiosk` sans `input`,
  `/proc/<pid>/status` (Groups) de Cage avec `input`, de `playerd`/Chromium du lecteur sans `input`, et les sept
  touches CEC/USB toujours actives sur /tv. Atténué par la politique gérée (DevTools, impression, téléchargements, navigation externe bloqués), Cage
  sans changement de console et logind qui ignore Power ; pas de shell (`nologin`). Accès physique = confiance.
- Promotion du candidat Wi-Fi (`nmcli connection load <final> <candidat>` : l'UUID actif passe sur `opentv-wifi`,
  l'ancien UUID disparaît avec son fichier remplacé) : chemin de succès vérifié avec NetworkManager réel sur le Pi.
  Le mauvais mot de passe et sa restauration transactionnelle restent une gate terrain distincte.
- Serveurs HTTP et Agent Port : 16 connexions servies au plus (503 / `busy` au-delà), échéance globale par connexion
  (15 s HTTP, 10 s Agent Port) ; l'écriture d'une réponse vers un client qui ne lit pas reste bornée par le délai du
  socket, pas par l'échéance globale.
- « Pour toi » TV : la sélection est recalculée (catalogue relu + `Bridge.session`) toutes les 120 s au plus et aussitôt que la signature du catalogue change ; la TV la redemande toutes les 60 s et ne redessine les rangées que si la réponse a changé (différé pendant une fiche ou une lecture) ; coût CPU/mémoire de ce rechargement sur Pi 4 **à mesurer sur le terrain** (gros catalogue).
- Journal HTTP : erreurs et non-2xx toujours ; succès des polls (`/api/tv/*`, `/static/*`, `/healthz`) non
  journalisés, un échantillon agrégé `http_ok_sample` toutes les 600 requêtes.
- **« Regarder » : vérifié hors matériel seulement.** Livré désactivé (porte de production §6 bis). Avant
  `playback promote --field-validated` : sur la TV réelle, Regarder → lecteur seul plein écran (jamais la page du site)
  → Retour CEC/USB/téléphone → même carte ; « Lecture indisponible » sans lecteur ; tenue de Retour pendant la
  fermeture sans effet sur la fiche ; vidéo de l'apparition éventuelle d'un onglet vide lors d'une surgissante
  (limite Chromium) ; F12/Ctrl+Maj+I sur un clavier branché ⇒ retour OpenTV sans DevTools visible ; `Target.getTargets`
  liste bien la cible DevTools et `Target.closeTarget` la ferme sur le Chromium de Raspberry Pi OS ; décodage et
  thermique pendant la lecture ; `uninstall.sh` puis réinstallation ⇒ bouton absent jusqu'à nouvelle promotion.
- Notes TMDb (`opentv-catalogue-ratings.service`, reprise `opentv-catalogue-ratings-retry.timer`) : `OnSuccess=`
  (systemd ≥ 249, Bookworm 252), ordre `After=` entre reprise et rafraîchissement, masque du dossier
  `/etc/opentv/tmdb` dans les espaces de montage réels, condition `!/run/opentv-uninstalling`, résolution DNS et
  HTTPS vers `api.themoviedb.org` sous ce bac à sable, couverture réelle après un passage, et absence de jeton dans
  le journal : **non vérifiés sur la Pi**, à prouver par la ligne « Notes TMDb quotidiennes » de la grille terrain.
- Catalogue : à copier une première fois dans `/var/lib/opentv/catalogue.json` (propriétaire `opentv`, 0600) depuis la
  chaîne acceptée ; sans lui « Pour toi » affiche une sélection vide. Rafraîchissement quotidien (§6 ter) **vérifié hors
  matériel seulement** : à prouver sur la Pi (`systemd-analyze verify`/`security opentv-catalogue-refresh`, résolution
  DNS sous `IPAddressDeny`/`RestrictAddressFamilies`, un passage réel `updated` puis `unchanged`, `catalogue status`
  cohérent, aucune adresse dans `journalctl -u opentv-catalogue-refresh`, accueil peuplé sans redémarrage). La page de
  liste du site donne-t-elle bien tout le catalogue accepté (196 éléments au dernier relevé) ? Sinon chaque passage
  sera refusé (`count_drop`) jusqu'à ce que la source fournisse une liste complète.

- **Reprise CEC après une application native (0.7.3) : vérifiée hors matériel seulement** (Python 3.11/3.13,
  séquence capturée rejouée, faux bus, racines d'installation temporaires). À prouver sur la Pi : `cec-ctl -m`
  accepté sous `CAP_NET_ADMIN` ambiant dans le bac à sable de `opentv-cec-return.service` (`systemd-analyze security`
  relu) **prouvé par `cec_return_ready` au journal** (un refus donne `cec_return_failed` / unité `failed`, jamais un
  faux `active`), YouTube → Retour → six touches sans intervention (allers-retours rapides compris), autre source
  sans émission, Home sans annonce ni reprise (seul le `POLL` neutre 0.7.4 continue s'il est armé ; gate « Retour
  d'application native », §9).

- **Maintien neutre `POLL` après la reprise (0.7.4) : vérifié hors matériel seulement** (Python 3.11/3.13, retour
  terrain du 2026-10-31 rejoué, faux bus). Seul le canari manuel (POLL toutes les 15 s sans suiveur) a été validé sur
  la Samsung ; l'intégration au service reste à prouver sur la Pi (gate « Maintien après retour », §9).

- **Suiveur CEC exclusif (0.7.6) : vérifié hors matériel seulement** (Python 3.11/3.13 : ABI ioctl contre les
  tailles/numéros uapi v6.6/v6.12, faux noyau CEC derrière le vrai transport, balayage exhaustif de la politique,
  mutants). À prouver sur la Pi : `EXCL_FOLLOWER` accepté sans capacité dans le bac à sable réel (`cec_follower_ready`
  au journal), aucun `FEATURE_ABORT` 0x8f sur le bus, réponse < 1 s, touches stables (gate « Suiveur CEC », §9).

- **Mode HDMI après rallumage (0.7.5) : vérifié hors matériel seulement** (Python 3.11/3.13 : faux compositeur au
  format exact de `wlr-randr` 0.2/0.4, uevents DRM simulés sur un vrai socket, sous-processus `wlr-randr` factice,
  racines d'installation temporaires). À prouver sur la Pi : réception des uevents netlink sous le bac à sable réel,
  socket Wayland de Cage joignable depuis l'unité, `systemd-analyze verify`/`security opentv-display-mode` relus,
  extinction/rallumage réel de la Samsung (gate « Mode HDMI après rallumage », §9).

- **X TV Mode (0.7.7) : vérifié hors matériel seulement** (Python 3.11/3.13, Chrome for Testing réel avec
  l'extension installée dans une racine temporaire, pages X synthétiques). Chargement sous la politique gérée du
  Chromium de Raspberry Pi OS, vrai DOM de X, connexion et touches CEC : gate « X TV Mode » (§9). Politique sans
  `ExtensionInstall*` : injection prouvée par un canari réel (`pages.tv.present`, `accepted: 1`) ; le livrable
  lui-même reste soumis au gate « battement de l'extension » (§6 sexies).

- **OpenTV Canvas (0.7.2) : vérifié hors matériel seulement** (Python 3.11/3.13, Chromium headless réel, racines
  d'installation temporaires). Cadence, CPU/RSS, température, `get_throttled`, `hvs_underrun`, masques réels des
  unités (`mountinfo`), création tmpfiles du dossier sur Bookworm et rendu à distance de canapé restent la porte
  terrain « Ambiance (Canvas) » (§6 quinquies, §9).

## 9. Checklist terrain (critères distincts)

| Critère | Preuve exigée |
|---|---|
| **Configuré** | `sudo /opt/opentv/bin/opentv-pi preflight --text` OK ; `install.sh` sans erreur ; `opentv-pi health` → `ok:true`, manifeste OK, `opentv.service` et `opentv-net-helper.path` actifs, `NRestarts=0` (`systemctl show -p NRestarts opentv`) |
| **QR / réseau** | QR visible ; formulaire ouvert sur le téléphone ; second envoi du même QR refusé ; Ethernet puis Wi-Fi (`nmcli -t device status`) ; mot de passe absent de `journalctl -u opentv -u opentv-net-helper` et de `/var/lib/opentv` ; port 8081 fermé après configuration (`ss -ltn`) ; hotspot sans Ethernet : réseau `OpenTV-XXXX` visible puis disparu après succès ; hotspot laissé sans configuration : disparu après 20 min et absent de `nmcli connection show` ; hotspot + Ethernet + « garder » : AP supprimé ; **hotspot actif puis `systemctl stop opentv`** : AP disparu en ≤ 60 s (`journalctl -u opentv-ap-guard` : `ap_guard_stop`) ; mauvais mot de passe Wi-Fi : nouveau QR en ≤ 210 s ; `systemctl show -p ExecMainStartTimestamp,ActiveEnterTimestamp opentv-net-helper` < 120 s par activation ; `uninstall.sh` avec hotspot actif : AP absent ensuite |
| **UI visible** | photo/vidéo de la TV : tableau de bord 1920×1080 net (`wlr-randr` ou `/sys/class/drm/card*-HDMI-A-1/modes`), « Pour toi » navigable au clavier, message d'agent affiché ; `kill` de Chromium ⇒ retour automatique du kiosque ; `systemctl restart opentv` ⇒ « Reconnexion… » puis rechargement automatique et données de retour ; mode 1920×1080 effectif après redémarrage de la boîte |
| **CEC** | `sudo /opt/opentv/bin/opentv-pi cec` liste `/dev/cec0` avec une adresse physique ≠ `f.f.f.f` TV allumée ; `journalctl -b -u opentv-cec` : un seul `"boot_done"` puis seulement `"already_this_boot"`/`"boot_window_passed"` ; `cec-ctl -d /dev/cec0` : OSD `'OpenTV'`, masque ≠ `0x0000` ; après **redémarrage** : idem sans intervention, `announced_this_boot: true` ; TV en veille pendant toute la fenêtre de démarrage, puis allumée : **la TV ne se rallume pas et ne change pas d'entrée** à cause d'OpenTV (`cec-ctl -d /dev/cec0 -m` : aucune `IMAGE_VIEW_ON`/`ACTIVE_SOURCE` émise par OpenTV) |
| **Télécommande CEC** | après le démarrage (annonce automatique, sans `--activate`), TV allumée pendant la fenêtre : Haut, Bas, Gauche, Droite, OK (ouvre le panneau), Retour (le ferme) ; puis **après `sudo reboot`**, sans intervention, de nouveau les six touches ; Home Samsung ouvert pendant ≥ 3 min puis fermé : aucun retour forcé sur OpenTV, contrôle rendu à OpenTV ; `sudo systemctl restart opentv opentv-cec` pendant Home : menu Samsung intact ; touche Power de la TV : la boîte reste allumée ; un ensemble partiel = critère CEC échoué (repli téléphone) ; réactivation explicite seulement par `sudo /opt/opentv/bin/opentv-pi cec --activate` (TV allumée, jamais de réveil ni `IMAGE_VIEW_ON` au moniteur ; `activation.ok: true` seulement si l'annonce a été transmise ce démarrage) |
| **Retour d'application native (0.7.3)** | `systemctl is-active opentv-cec-return` actif, `systemctl show -p NRestarts opentv-cec-return` = 0 ; `journalctl -u opentv-cec-return` : `cec_return_watch` puis **`cec_return_ready`** avec l'adaptateur/adresse lus (exigé après le démarrage et après chaque extinction/rallumage de la TV, au plus ~5 s après que l'adaptateur est de nouveau déclaré : entre-temps `cec_return_waiting` avec `"rediscover":true`, jamais d'écart de 30 s entre deux relectures) ; **aucune boucle avant « prêt »** (pas de `cec_return_watch_end` répété avec `"ready":false` hors `"reason":"adapter_state_changed"` pendant un rebond TV/HDMI), aucun `cec_return_failed` ; `opentv-pi health` sans `cec_return_failed` ; moniteur parallèle `sudo cec-ctl -d <adaptateur> -m --wall-clock` : ouvrir YouTube natif (TV : `ACTIVE_SOURCE` 0.0.0.0), regarder ≥ 1 min, quitter vers OpenTV (TV : `ROUTING_CHANGE` puis `SET_STREAM_PATH`) ⇒ en ≤ 5 s OpenTV émet `GIVE_DEVICE_POWER_STATUS`, `ACTIVE_SOURCE`, `MENU_STATUS` (jamais `IMAGE_VIEW_ON`/`TEXT_VIEW_ON`), journal `"result":"announced"` (transmission seulement), puis Haut/Bas/Gauche/Droite/OK/Retour visibles sur OpenTV sans terminal (seule preuve de reprise) ; répéter 3 fois, dont deux allers-retours rapides YouTube → OpenTV → YouTube → OpenTV en moins de 20 s, touches rendues à chaque retour ; YouTube → autre entrée HDMI : aucune émission d'OpenTV ; Home Samsung ouvert/fermé : aucune annonce ni reprise (`ACTIVE_SOURCE`/`MENU_STATUS`) — si le maintien 0.7.4 est armé, seul le `POLL` neutre continue ; `systemctl restart opentv-cec-return` pendant YouTube puis retour : aucune émission (récupération : `cec --activate`) ; TV éteinte depuis YouTube : aucun réveil ; vidéo d'Alex |
| **Maintien après retour (0.7.4)** | après un retour YouTube → OpenTV `"result":"announced"` : journal `"event":"cec_return_keepalive","state":"armed"` puis `"state":"active"` ; moniteur parallèle `sudo cec-ctl -d <adaptateur> -m --wall-clock` : un `POLL` OpenTV → TV toutes les ~15 s, jamais deux à moins de 15 s (horodatages `--wall-clock`), jamais avant 15 s après l'annonce, y compris pendant un passage de `opentv-cec.timer` ou un `cec --activate` concurrent ; aucun `ACTIVE_SOURCE`/`MENU_STATUS`/`GIVE_DEVICE_POWER_STATUS` périodique ; **six touches visibles immédiatement, puis de nouveau après 2 min, 5 min et 10 min** sans intervention (POLL acquitté = transport seulement, les touches restent la seule preuve) ; trois cycles YouTube ↔ OpenTV dont allers-retours rapides ; YouTube ouvert ⇒ `"state":"disarmed","reason":"native_app"` et plus aucun POLL ; autre entrée HDMI ⇒ `disarmed` (`other_source`/`routed_away`/`stream_path_away`) et jamais de reprise ; Home Samsung ouvert ≥ 3 min puis fermé : aucune annonce ni reprise, seul le `POLL` neutre continue, touches rendues ; TV éteinte : `disarmed` (`standby`/`adapter_state`), aucun réveil ; `systemctl restart opentv-cec-return` : aucun POLL avant le prochain retour annoncé ; YouTube ouvert pendant un `cec --activate` concurrent (POLL retardé par le verrou) : `disarmed` et aucun POLL après l'`ACTIVE_SOURCE` 0.0.0.0 ; `OPENTV_CEC_RETURN_KEEPALIVE=0` puis `sudo systemctl restart opentv-cec-return.service` : aucun POLL ; POLL ACK ≠ touches : si les touches se perdent alors que les POLL restent acquittés (cas du 2026-10-31 ~16:08), noter l'heure, vérifier qu'aucun `cec_return_recovery` n'a eu lieu et qu'aucun POLL du service n'a précédé un `announced`, rétablir par `cec --activate` et classer le cas « renvoi perdu non restauré par POLL » (jamais d'annonce périodique en correctif) ; vidéo d'Alex |
| **Suiveur CEC (0.7.6)** | `systemctl is-active opentv-cec-follower` actif, `NRestarts` = 0 ; `journalctl -u opentv-cec-follower` : `cec_follower_held` puis `cec_follower_ready` (adresse/LA lues), aucun `cec_follower_failed` ; `opentv-pi health` sans `cec_follower_failed` ; gate en `OPENTV_CEC_FOLLOWER=canary` puis retour à `1` ; moniteur parallèle `sudo cec-ctl -d <adaptateur> -m --wall-clock` + nœud d'entrée dynamique : chaque `GIVE_DEVICE_POWER_STATUS` (8f) de la TV suivi d'exactement un `REPORT_POWER_STATUS` on d'OpenTV en < 1 s (`e2e_ms` du canari), **aucun `FEATURE_ABORT` 8f** sur le bus, aucun POLL ni `ACTIVE_SOURCE`/`MENU_STATUS` périodiques ; trois cycles YouTube ↔ OpenTV avec 15 min sur OpenTV chacun : six touches à 0/2/5/10/15 min, `SET_STREAM_PATH` de retour suivi d'une seule `ACTIVE_SOURCE` ; TV éteinte puis rallumée ×3 : `cec_follower_waiting` (`disconnected`) puis `cec_follower_ready` sans réouverture, touches rendues si la TV demande notre chemin, sinon aucune émission (récupération manuelle) ; autre entrée HDMI : aucune reprise de la source ; TV éteinte depuis OpenTV : aucun réveil (jamais `IMAGE_VIEW_ON`/`TEXT_VIEW_ON`) ; Home Samsung ouvert/fermé : aucune annonce ; `OPENTV_CEC_FOLLOWER=0` + restart des deux unités : retour au comportement 0.7.5 ; vidéo d'Alex |
| **Télécommande téléphone** | iPhone et Android sur le même Wi-Fi : QR de la colonne de droite → « Oui, utiliser ce téléphone » → les 7 touches agissent en < 0,5 s ; l'URL ouverte est `<nom>.local:8082` (sinon noter le repli) ; ancien QR refusé ; « Oublier les téléphones » (Réglages) ⇒ le pavé demande de rescanner ; `systemctl restart opentv` puis `sudo reboot` (heure avant NTP) ⇒ téléphone toujours appairé ; nouvelle adresse DHCP ⇒ téléphone toujours appairé ; `ss -ltn` : `:8082` lié à l'adresse LAN (jamais `0.0.0.0`), absent pendant « Reconfigurer » ; ajout à l'écran d'accueil iOS fonctionnel ; aucun jeton dans `journalctl -u opentv` |
| **Télécommande USB** | télécommande 2,4 GHz branchée : flèches, OK, Retour, Accueil sur l'écran OpenTV ; Accueil/BrowserBack ne quittent jamais `/tv` ; écran QR : aucune touche n'agit ; **touche Power : la boîte reste allumée** (après redémarrage) ; clavier : F12/Ctrl+Maj+I, Ctrl+P, Ctrl+S, Ctrl+Alt+F2 sans effet |
| **Décodage** | H.264 local 1080p60 pendant 30 min : `/dev/video10` ouvert à chaque sonde, horloge H.264 ≈ 500 MHz, maximum 0,372 % d'images perdues, température maximale 41,3 °C, `hvs_underrun=0`, `get_throttled=0x0` ; kiosque restauré et résidus supprimés. 4K/HEVC/VP9/AV1 Chromium hors cible. |
| **Image de démarrage** | vidéo de la mise sous tension complète : **aucun arc-en-ciel**, image OpenTV (fond sombre, marque, « Démarrage… ») dès le noyau, sans texte Linux ni terminal, sans clignotement de console avant la première image de Chromium (au plus un noir bref de Cage) ; `sudo /opt/opentv/bin/opentv-boot-check` : `arc-en-ciel désactivé`, `thème opentv sélectionné`, `initramfs : thème opentv présent`, `écran texte NON écrit`, `retain-splash, DRM vc4`, `aucun secours Plymouth`, `Plymouth terminé`, `NRestarts=0`, `aucun SIGHUP`, `TTYReset=no TTYVHangup=no` ; `journalctl -b -u opentv-plymouth-quit` : `DRM vc4 /dev/dri/cardN tenu par le kiosque` ; `systemd-analyze verify` des unités kiosque/passage ; coupure secteur volontaire pendant `update-initramfs` NON exigée (prouvée hors matériel) ; arrêt/redémarrage : image sans « Démarrage… » ; mode de secours (`systemctl rescue` en essai contrôlé) : console visible ; `uninstall.sh` puis redémarrage : arc-en-ciel et démarrage d'origine rétablis |
| **Mode HDMI après rallumage (0.7.5)** | `systemctl is-active opentv-display-mode` actif, `systemctl show -p NRestarts opentv-display-mode opentv-kiosk` = 0 ; `sudo systemd-run --quiet --wait --pipe -p User=opentv-kiosk -p EnvironmentFile=-/etc/opentv/opentv.env /opt/opentv/bin/opentv-display-mode status` → `"result": "ok"`, cible `OPENTV_HDMI_MODE` (défaut `1920x1080@60.000`) ; HDMI qui rebondit (≥ 4 rallumages rapides) : plein écran à la fin, au plus 6 `display_mode_applied` par 10 min, éventuellement un `display_mode_deferred` puis `display_mode_applied` ; `systemctl restart opentv-kiosk` 6 fois de suite : moniteur toujours `active` (jamais `start-limit-hit`) ; `sudo /opt/opentv/bin/opentv-boot-check` : `mode HDMI : 1920x1080@60.000 effectif` ; TV éteinte ≥ 1 min puis rallumée (télécommande Samsung) : accueil **plein écran** sans intervention en ≤ ~10 s, `journalctl -u opentv-display-mode` : `display_mode_watch` puis `display_mode_absent` à l'extinction, puis au rallumage soit `display_mode_applied` (`current` = mode préféré de la TV, `now` = `1920x1080@60.000`) soit `display_mode_ok` ; ensuite `wlr-randr` (dans Cage) : `1920x1080 px, 60.000000 Hz (current)` ; répéter 3 fois dont une nuit TV éteinte ; TV déjà en 1080p60 : aucune ligne `display_mode_applied` ; `opentv.service` et le kiosque jamais redémarrés (`NRestarts`, `ActiveEnterTimestamp` inchangés) ; `top` au repos : moniteur à 0 % ; `opentv-pi health` sans `display_mode_inactive` ; photo d'Alex |
| **Rollback** | `uninstall.sh` ⇒ console tty1 de retour, `/opt/opentv` absent, fichiers d'origine restaurés ; réinstallation propre ; `--purge` sans perte du Wi-Fi |
| **Assistants (Réglages)** | TV : Réglages → « Gérer les assistants » → « Non » au focus → « Oui » → QR dans la feuille, colonne Télécommande masquée ; iPhone (appareil photo) : 3 étapes, « Autorisé » et « Connecté » distincts, « Oui, enregistrer » ; TV : accueil + « C'est enregistré ! Assistants autorisés : N · connectés : M » ; `ss -ltn` : `:8081` lié à l'adresse LAN pendant le mode seulement, puis fermé ; Wi-Fi/nom inchangés (`nmcli -t device status`, `device.json`) ; aucun nouveau fichier dans `/etc/opentv/agents` ; second envoi du même QR refusé ; photo d'Alex |
| **Regarder** | `opentv-pi playback status` → `promotion: missing` après installation (bouton absent même avec `source.env`) ; après les essais HDMI ci-dessus et `playback promote --field-validated` : bouton présent ; `playback demote` pendant une lecture ⇒ lecteur fermé, retour même carte, bouton absent en ≤ 10 s ; télécommande USB débranchée et CEC absent ⇒ bouton absent (`devices: 0`) ; unité du lecteur : décodage H.264 matériel toujours actif (`/dev/video10` tenu) avec `DevicePolicy=closed` + `SystemCallFilter=~@debug`, `systemd-analyze security opentv-player` relu, `/dev/cec0`/`/dev/input` inaccessibles depuis le lecteur, `curl http://127.0.0.1:<port TV>` refusé depuis l'unité ; groupes effectifs (`/proc/<pid>/status`) : Cage avec `input`, `playerd`/Chromium du lecteur sans `input`, `opentv-player-keys` avec `input` seulement ; photo/vidéo d'Alex |
| **Catalogue quotidien** | `systemctl list-timers opentv-catalogue-refresh.timer` : prochain passage planifié ; `sudo /opt/opentv/bin/opentv-pi catalogue refresh` → `updated` (ou `unchanged`), puis `catalogue status` : nombre attendu, `snapshot` présent, SHA-256 lu ; second passage → `unchanged` sans réécriture ; `catalogue rollback` → `rolled_back`, `hold.held: true`, puis `catalogue refresh` → `held` et SHA-256 inchangé ; `catalogue resume` → `resumed`, passage suivant `updated`/`unchanged` ; fiche ouverte ou lecture pendant un remplacement ⇒ Retour sur la même carte (photo) ; `ls -l /var/lib/opentv/catalogue.json*` : tout `opentv` ; Wi-Fi coupé → `discovery_failed` et SHA-256 inchangé ; accueil peuplé avec le nouveau catalogue en ≤ 120 s (attendu ≤ ~62 s) sans redémarrage de service ; `journalctl -u opentv-catalogue-refresh` sans hôte, préfixe, jeton ni URL ; `systemd-analyze security opentv-catalogue-refresh` relu |
| **Notes TMDb quotidiennes** | `ls -ld /etc/opentv/tmdb` = `root opentv` `drwxr-x---` dès l'installation ; `getent group opentv` sans membre supplémentaire ; `sudo /opt/opentv/bin/opentv-pi catalogue ratings-credential` (jeton depuis le trousseau, jamais affiché) puis `ls -l /etc/opentv/tmdb/token` = `root opentv` `-rw-r-----` ; pour `opentv`, `opentv-cec` (pendant un passage) et le rafraîchissement : `grep ' /etc/opentv/tmdb ' /proc/<MainPID>/mountinfo` présent et `sudo nsenter -t <MainPID> -m ls /etc/opentv/tmdb` refusé ; jeton remplacé une 2e fois ⇒ masque toujours présent dans `opentv` sans redémarrage ; `catalogue refresh` puis `systemctl show -p ActiveEnterTimestamp,Result opentv-catalogue-ratings` (déclenchée après le rafraîchissement) ; `catalogue status` : `ratings.last.result` `updated`/`unchanged`, `coverage.pending` = 0, `rated` cohérent (aujourd'hui 110/116 : un spécial TV sans vote TMDb reste « indisponible », jamais 0) ; second `catalogue ratings` → `unchanged`, SHA-256 inchangé ; `IPAddressDeny` et DNS : passage réel réussi sous le bac à sable ; panne simulée (réseau coupé pendant le seul passage des notes) → `provider_unavailable`, unité `failed`, `health.warnings` = `ratings_enrichment_failed`, catalogue du rafraîchissement inchangé (SHA-256), puis réseau rétabli ⇒ `systemctl list-timers opentv-catalogue-ratings-retry.timer` et reprise réussie dans ≤ ~1 h 30 (`ratings.retry.attempts` 1, résultat `updated`), et heure suivante : reprise sans requête ; `journalctl -u opentv-catalogue-ratings*` et `-u opentv-catalogue-refresh` sans jeton, titre, hôte ni URL ; `systemd-analyze verify` et `security` des deux unités des notes relus ; `uninstall.sh` pendant un rafraîchissement ⇒ aucun passage des notes démarré (journal), `/run/opentv-uninstalling` retiré à la fin ; nouvelle note visible à l'accueil en ≤ 120 s sans redémarrage |
| **Ambiance (Canvas)** | les 7 contrôles terrain du §6 quinquies : dossier `opentv:opentv 0700`, masques réels (`mountinfo`), photo/vidéo 1920×1080 des styles et mouvements, proposition d'un assistant autorisé refusée puis acceptée sur la TV (« Non » au focus), assistant sans permission refusé, mouvement réduit, budget (CPU/RSS, température, `get_throttled=0x0`, `hvs_underrun` stable), ambiance figée pendant « Regarder » et même carte au retour, ambiance conservée après redémarrage/réinstallation ; photo d'Alex |
| **X TV canari (0.7.8)** | d'abord le gate « battement de l'extension » (§6 sexies : politique sans `ExtensionInstall*` aux deux chemins, ligne de commande exacte, Δ`pages.tv.accepted` > 0 sur ≥ 35 s, `OPENTV_X_TV=0` ⇒ `--disable-extensions`) ; puis `sudo opentv-pi x-probe` : `pages.tv.present` sur `/tv`, `pages.x.present` sur X ; page stable et `evdev.armed` depuis ≥ 2 s ; ↑ ↓ ← → OK physiques un par un, **Δ par appui** entre une lecture avant et une après (≥ 1 s) : Δ`pages.x.keys.<classe>` = Δ`evdev.<classe>` = 1, autres Δ = 0, paire rejetée si rechargement/réarmement (`load`, `seq`/`sw_s`/evdev en baisse) ; `last.trusted` vrai, `handled` vrai pour ↑ ↓, anneau visible (photo), une seule activation pour OK ; fenêtre modale de X au-dessus du fil : anneau dans la fenêtre, fil immobile ; clavier USB à part (Δ`evdev` = 0 attendu) ; mot de passe tapé : Δ`other` = 0 ; ni `journalctl -u opentv-x-escape` ni `journalctl -u opentv` n'ont de ligne par touche ou de `/api/tv/x/probe` ; aucune valeur de touche, texte ni URL dans la sortie ni le journal |
| **X TV Mode (0.7.7)** | accueil : tuile X visible sans défiler (rangée « Applications » en tête, au focus) ; page de connexion X et fil **sombres** ; Retour Samsung depuis la connexion ⇒ `/tv` ; tuile X ⇒ `https://x.com/home` dans le kiosque ; OK du téléphone sur la tuile ⇒ « Utilise la télécommande de la télé pour ouvrir X. », rien ne s'ouvre ; connexion faite par Alex lui-même ; fil : anneau jaune, colonne unique, bandeau d'aide ; ↑ ↓ OK ← Retour Accueil à la télécommande CEC ; ← ⇒ « Prêt pour Hermit ou Muse… », puis Hermit/Muse `x_context` résume le post ; Retour racine/Accueil ⇒ `/tv` ; `systemctl restart opentv` ⇒ partage refusé puis accepté après retour à /tv ; `journalctl -u opentv` sans texte de post ; `OPENTV_X_TV=0` + restart ⇒ tuile absente ; photo d'Alex |
| **Agent** | `opentv-mcp` depuis le compte de l'agent : `tools/list` filtré par scopes, `recommend` sans URL, scope refusé, audit présent sans secret |

## 10. Développement

```sh
python3 -m unittest discover -s scripts/pi4/tests -t scripts/pi4      # depuis la racine du dépôt
python3.11 -m unittest discover -s scripts/pi4/tests -t scripts/pi4   # version de Bookworm
# bouts en bout réels (Chromium headless, temps réel) et analyse ES5 :
#   OPENTV_TEST_PLAYWRIGHT=<module playwright> OPENTV_TEST_ACORN=<module acorn> OPENTV_TEST_SHOTS=<dossier de captures>
#   (formulaires du téléphone sans JavaScript, Origin: null refusé, écran TV 1920×1080 sans chevauchement du QR,
#    « Gérer les assistants » de bout en bout : tests/e2e_agents.js, captures tv-agents-*.png / phone-agents-*.png ;
#    « Regarder » : tests/e2e_play.js, captures item/loading/playing/held/returned/unavailable.png ;
#    validation des calques du lecteur dans un vrai Chromium : tests/e2e_assist.js ;
#    OpenTV Canvas : tests/e2e_canvas_ui.js et e2e_canvas_service.js ; paquet/cycle de vie : test_canvas_packaging.py ;
#    X TV Mode : tests/e2e_x_tv.js, extension installée chargée dans un Chromium COMPLET (pas headless-shell) :
#    OPENTV_TEST_CHROME_FULL=<binaire Chrome for Testing/Chromium>, captures x-tile/x-feed-shared/x-login.png,
#    x-login-phone.png ; sortie KEY_EXIT de bout en bout : tests/e2e_x_escape.js piloté par test_x_escape.py)
./scripts/pi4/install.sh --dry-run ; ./scripts/pi4/install.sh --root /tmp/rfs --skip-preflight
# image Plymouth : régénérée (Chromium headless, aucun réseau) puis réencodée en PNG RVB déterministe ; fichiers livrés
#   scripts/pi4/system/plymouth/opentv.png (1920×1080) et opentv-mask.png (bande sans « Démarrage… »)
python3 scripts/pi4/tools/make-plymouth-theme.py
```
`tests/test_plymouth.py` simule Plymouth et initramfs-tools dans des racines de test (fichiers Debian + faux
`update-initramfs`/`lsinitramfs` dans le PATH, activés par `OPENTV_INSTALL_TEST_BOOTCMDS=1` hors vraie racine
seulement ; le faux `update-initramfs` imite Raspberry Pi OS : `initrd.img-<v>` renommé, puis copie EN PLACE vers
`initramfs8`, avec troncature, blocage, écrivain qui ignore SIGTERM et SIGKILL d'`install.sh`/`uninstall.sh` simulés).
Ils prouvent l'ordre (thème complet et `Theme=opentv` avant la régénération), le noyau exact, l'idempotence, les
retours arrière et la restauration à l'octet après coupure (installation, retour arrière, désinstallation), la
désinstallation exacte, et l'absence de commande annexe sous réglages TTY (unités) — pas l'affichage : l'image réelle, l'absence d'arc-en-ciel/texte et le passage
sans clignotement restent la porte terrain « Image de démarrage » (§9).
