# Banc HORS COMPTE : la politique d'URL du kiosque OpenTV bloque-t-elle les VIDÉOS du CDN de X dans une page locale ?
# Chromium Debian (trixie), aucun réseau sortant utile : tout est servi en boucle locale dans le conteneur.
FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      chromium python3 ca-certificates fonts-dejavu-core openssl \
    && rm -rf /var/lib/apt/lists/*
