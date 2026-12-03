#!/usr/bin/env bash
# Banc audio isolé, lancé depuis le Mac. N'utilise QUE la VM colima dédiée « opentv-audio-bench » (jamais le profil
# « default », jamais la Pi, le salon, un compte ni un volume) : carte ALSA snd-dummy à UNE sous-voie de lecture
# (exclusive comme vc4hdmi), conteneur sans réseau, sources montées en lecture seule.
# Préparation unique de la VM (déjà faite pour le banc du 2026-12-02) :
#   colima start opentv-audio-bench --cpu 2 --memory 3 --disk 15 --runtime docker
#   colima ssh -p opentv-audio-bench -- sudo apt-get install -y linux-modules-extra-$(uname -r)
#   DOCKER_HOST=unix://$HOME/.colima/opentv-audio-bench/docker.sock docker build -t opentv-audio-bench:1 apps/x-tv/audio/bench
# Usage : apps/x-tv/audio/bench/run.sh <fichier-résultat.json>
set -euo pipefail
PROFILE=opentv-audio-bench
HERE="$(cd "$(dirname "$0")" && pwd)"
XTV="$(cd "$HERE/../.." && pwd)"
PW="${BENCH_PLAYWRIGHT_CORE:-$HOME/openclaw/node_modules/playwright-core}"   # paquet playwright-core autonome
grep -q '"name": "playwright-core"' "$PW/package.json"
OUT="${1:?fichier résultat}"
export DOCKER_HOST="unix://$HOME/.colima/$PROFILE/docker.sock"

colima ssh -p "$PROFILE" -- sh -euc '
  lsmod | grep -q "^snd_dummy" || sudo modprobe snd-dummy pcm_devs=1 pcm_substreams=1 id=Dummy
  [ "$(cat /proc/asound/Dummy/id)" = Dummy ]
  [ "$(ls -d /proc/asound/Dummy/pcm0p/sub* | wc -l)" = 1 ]          # une seule sous-voie : exclusive
  sudo chgrp audio /dev/snd/pcmC0D0p /dev/snd/controlC0 && sudo chmod 660 /dev/snd/pcmC0D0p /dev/snd/controlC0
  [ "$(cat /proc/asound/Dummy/pcm0p/sub0/status)" = closed ]'

# --no-sandbox : le bac à sable de Chromium n'a pas d'espace de noms utilisateur dans ce conteneur ; banc hors ligne
# sur une page locale synthétique seulement (jamais pour le kiosque).
docker run --rm --network none --shm-size=512m --device /dev/snd --group-add audio \
  --security-opt systempaths=unconfined \
  -v "$XTV:/x-tv:ro" -v "$PW:/pw/node_modules/playwright-core:ro" -e BENCH_REPEAT="${BENCH_REPEAT:-3}" \
  opentv-audio-bench:1 node /x-tv/audio/bench/run_bench.mjs > "$OUT"
colima ssh -p "$PROFILE" -- cat /proc/asound/Dummy/pcm0p/sub0/status
