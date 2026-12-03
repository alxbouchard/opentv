# X pour OpenTV — client autonome en développement

Cette nouvelle application se lance indépendamment du kiosque ; elle ne remplace pas la tuile du salon. Le dépôt garde l’extension historique intacte. Le serveur de développement n’ouvre aucune session X et ne dépense aucun crédit.

```sh
# À la racine du dépôt
python3 -I apps/x-tv/server/devserver.py
```

Ouvrir **http://127.0.0.1:8790/?mode=demo** sur la machine qui exécute le serveur : flèches pour parcourir le fil et choisir une action, OK pour agir, Retour pour retrouver le post. Les publications de la démo sont fictives et les actions sont réinitialisées à la réouverture. Sans `?mode=demo`, le serveur par défaut répond « compte non connecté », sans substitution. Voir [le clavier logique de la télécommande](web/README.md).

### Ce que le banc vérifie

- [Test de la chaîne complète](server/browser_check.py) : Chromium → interface → HTTP local → passerelle → adaptateur X officiel → service X **simulé**. Appui sur J’aime non autorisé : zéro requête d’action. OK maintenu sur un signet autorisé : exactement une mutation sur le bon post, puis relecture du signet après réouverture. Aucun accès au compte du téléspectateur.
- [Test vidéo du client assemblé](web/test/e2e.mjs) : sur deux pistes synthétiques déjà en lecture, ↑↓ transfère le son entre les lecteurs sans nouvel OK ni démarrage forcé. Ce test mesure le signal dans Chromium, pas le niveau sonore de la télé. La démo textuelle par défaut ne contient pas ces clips de test.
- [Banc de passage à Regarder](audio/README.md) : après décharge des vidéos, Chromium peut tenir la carte pendant plusieurs secondes. Le contrôle borné de disponibilité a été éprouvé sur une carte Linux simulée, pas intégré au lecteur du salon.

### Ce qui empêche d’en faire une version pour le salon

1. Le [connecteur officiel](provider/RAPPORT.md) vise les abonnements chronologiques, pas « Pour toi ». Il manque une connexion OAuth avec consentement et budget approuvés ; aucune lecture ou écriture réelle ni persistance inter-clients n’est attestée. La capacité d’écrire un J’aime n’est pas offerte en libre-service. Le bouton reste fermé sans droit ; l’état lu ne donne pas ce droit. Ne pas remplacer par une automatisation du site.
2. Le nouvel hôte n’est pas encore relié à la tuile, au Retour physique Samsung (`KEY_EXIT` 174), à la sortie de secours, ni au lancement de Regarder. La démo en navigateur ne valide pas ces chemins.
3. Le routage HDMI, la restitution de la carte au lecteur suivant et le son audible sur la télé restent à valider ensemble. Ni le kiosque ni les réglages du salon n’ont été modifiés par cette application.
