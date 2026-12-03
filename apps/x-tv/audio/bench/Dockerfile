# Banc audio isolé (VM colima dédiée « opentv-audio-bench », carte ALSA snd-dummy à UNE sous-voie = exclusive comme
# vc4hdmi). Chromium Debian (ALSA direct, aucun serveur Pulse/PipeWire), alsa-utils pour le « lecteur » simulé.
FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      chromium alsa-utils python3 nodejs ca-certificates fonts-dejavu-core procps \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -G audio bench
USER bench
WORKDIR /home/bench
