# Fil salon — prototype autonome

Ouvrir `index.html` avec ses deux médias dans un navigateur. Aucun serveur ni compte. Publications fictives, choix locaux en mémoire (effacés au rechargement). Jamais livré par l’installateur du Pi. La vidéo originale de six secondes, sans son, peut être régénérée par `make-scene.py`.

↑ ↓ changent de publication. → parcourt les actions ; Entrée garde son activation native sur le bouton choisi, sans répétition sur maintien. Entrée sur la carte ouvre son détail. Échap/← quitte les actions puis le détail, sans perdre la publication. Un clavier de banc n’est pas une mesure de la télécommande physique.

## Référence Android / limites

Lecture hors ligne des seules ressources de présentation du paquet Google Play `com.twitter.android`, version `12.48.1-prod.01`, base SHA-256 `86f803d5ce3eb0f686cc476fd17c32472b9df68d6ef324ae3d2d0976e7a257e1` (`aapt2 dump resources`). Exemples : `sports_play_like_post_action`, `sports_play_remove_bookmark_post_action`, `notification_like_confirmation`. Ces noms documentent des commandes et états distincts dans les ressources, pas la disposition du fil, la réception d’un OK ou la persistance. L’accès authentifié dans l’émulateur n’a pas abouti. Aucun code, dessin, APK ni jeton de X repris dans ce prototype.

## Passage au vrai fil

Ne jamais brancher l’état en mémoire de la démo au compte. Le candidat de production doit conserver les contrôles natifs du site, leur focus, le permalien du post et le type d’action jusque pendant l’activation. Pas d’API privée, de clic fabriqué, d’essai automatique ou de succès déduit du focus. Porte de décision : un seul OK humain sur le post choisi, vérification séparée après réouverture sur le compte, sans deuxième pression. Si cette porte échoue, l’aspect de cette maquette n’y remédie pas.

## Vérifier

`PLAYWRIGHT=/chemin/playwright CHROME=/chemin/chromium node verify.cjs` lance le test hors réseau. Le chemin d’un export HTML autonome peut aussi être passé en argument. `SHOT=/chemin/apercu.png` conserve la vue initiale. Générer l’export avec `python3 export.py /destination/OpenTV-Fil-salon.html`.
