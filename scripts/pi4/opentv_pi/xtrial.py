"""« X · Essai » (OPENTV_X_TRIAL, défaut 0) : démo du NOUVEAU client X (apps/x-tv/web) depuis une tuile distincte.

Voie d'essai réversible, à côté de la tuile X réelle (inchangée) :
- tuile « X · Essai » dans la rangée Applications seulement si OPENTV_X_TV=1 ET OPENTV_X_TRIAL=1 ;
- route statique GET /x-trial/ sur le service TV existant (mêmes portes que /tv : loopback, Host, UID du kiosque),
  liste FERMÉE de fichiers livrés sous <share_dir>/x-trial/, rien d'autre (aucun chemin dérivé de la requête) ;
- données FICTIVES seulement (createDemoData, en mémoire) : aucune route /api/x/*, aucun compte, aucun fournisseur X,
  aucun appel réseau. La CSP de la route l'impose au navigateur : connect-src 'none' ; media-src 'self' (seulement
  les DEUX clips de démo livrés, s'ils le sont : aucune autre origine, ni video.twimg.com) ; le son passe par la sortie
  courante du kiosque, jamais réglée ni forcée ici ; img-src data: seulement ;
- sortie « Quitter X » (clavier) : trial.mjs détruit l'application (lecteurs déchargés) puis remplace l'adresse par /tv ;
- sortie : /tv pose le témoin « X ouvert » avant d'ouvrir l'essai (même chemin que X) ; la touche Retour Samsung
  (KEY_EXIT, jamais délivrée à la page) revient donc à /tv par le filet existant d'opentv-x-escape (relance du kiosque,
  aucun accusé de page ici). Drapeau à 0 : tuile absente et route 404.
"""
import os

PREFIX = "/x-trial/"
DIRNAME = "x-trial"
JS = "text/javascript; charset=utf-8"   # scripts de module : type MIME JavaScript strict exigé par Chromium
FILES = {"": ("index.html", "text/html; charset=utf-8"), "index.html": ("index.html", "text/html; charset=utf-8"),
         "trial.mjs": ("trial.mjs", JS), "app.mjs": ("app.mjs", JS), "data.mjs": ("data.mjs", JS),
         "media.mjs": ("media.mjs", JS), "model.mjs": ("model.mjs", JS), "nav.mjs": ("nav.mjs", JS),
         "styles.css": ("styles.css", "text/css; charset=utf-8"),
         # clips de démo (branche trial/newx-clips-1 : data.mjs les résout relativement à lui-même) ; absents = 404
         "demo-media/clip-a-aurore.webm": ("demo-media/clip-a-aurore.webm", "video/webm"),
         "demo-media/clip-b-lac.webm": ("demo-media/clip-b-lac.webm", "video/webm")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'none'; "
       "media-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
MAX_BYTES = 1024 * 1024


def enabled(app):
    return bool(app.cfg.x_tv and app.cfg.x_trial)


def handles(path):
    return path == PREFIX.rstrip("/") or path.startswith(PREFIX)


def serve(handler, app, path):
    """GET (portes TV déjà passées). -> réponse envoyée. Drapeau à 0 ou nom hors liste : 404, rien lu sur disque."""
    if not enabled(app):
        return handler.send(404, "introuvable", "text/plain; charset=utf-8")
    if path == PREFIX.rstrip("/"):
        return handler.send(308, "", "text/plain; charset=utf-8", {"Location": PREFIX})
    entry = FILES.get(path[len(PREFIX):])
    if entry is None:
        return handler.send(404, "introuvable", "text/plain; charset=utf-8")
    try:
        with open(os.path.join(app.cfg.share_dir, DIRNAME, entry[0]), "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        return handler.send(404, "introuvable", "text/plain; charset=utf-8")
    if len(data) > MAX_BYTES:
        return handler.send(500, "fichier trop gros", "text/plain; charset=utf-8")
    handler.csp = CSP   # attribut de CETTE requête seulement (instance), jamais la CSP de /tv
    return handler.send(200, data, entry[1])
