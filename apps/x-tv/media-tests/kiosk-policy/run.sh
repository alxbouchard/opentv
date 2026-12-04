#!/bin/bash
# Lancé DANS le conteneur : /bench = ce dossier (lecture seule), /policy.json = scripts/pi4/system/chromium-policy-opentv-kiosk.json
# et /clip.webm = un clip court quelconque. Rien d'autre que 127.0.0.1 n'est contacté (video.twimg.com est épinglé sur
# 127.0.0.1 par --host-resolver-rules et servi par un faux serveur TLS local, certificat de test).
set -u
mkdir -p /etc/chromium/policies/managed /tmp/www
# Listes d'URL du kiosque, À L'IDENTIQUE pour http/https (URLAllowlist + « * ») ; les entrées chrome://, devtools://,
# chrome-untrusted:// et les autres règles (DeveloperToolsAvailability…) empêchent le mode headless de démarrer et ne
# concernent pas les requêtes http(s) : elles sont retirées ici (et seulement ici).
python3 - <<'EOF'
import json
p = json.load(open("/policy.json"))
assert "*" in p["URLBlocklist"] and "http://127.0.0.1" in p["URLAllowlist"]
json.dump({"URLAllowlist": p["URLAllowlist"], "URLBlocklist": ["*"]},
          open("/etc/chromium/policies/managed/opentv-kiosk-urls.json", "w"))
print("politique :", json.dumps({"URLAllowlist": p["URLAllowlist"], "URLBlocklist": ["*"]}))
EOF
cp /clip.webm /tmp/www/clip.webm
page() { cat > "/tmp/www/$1" <<EOF
<!doctype html><meta charset=utf-8><p id=r>pending</p><video id=v preload=auto muted src="$2"></video>
<script>const r=document.getElementById('r'),v=document.getElementById('v');
v.addEventListener('loadeddata',()=>{r.textContent='LOADED readyState='+v.readyState});
v.addEventListener('error',()=>{r.textContent='ERROR code='+(v.error&&v.error.code)});</script>
EOF
}
page same.html /clip.webm
page twimg.html https://video.twimg.com/clip.webm
page other.html http://localhost:8002/clip.webm
echo '<!doctype html><p id=r>iframe</p><iframe src="http://localhost:8002/same.html"></iframe>' > /tmp/www/iframe.html
cd /tmp && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -keyout k.pem -out c.pem -days 1 \
  -subj /CN=video.twimg.com -addext subjectAltName=DNS:video.twimg.com >/dev/null 2>&1
cat > /tmp/srv.py <<'EOF'
import functools, http.server, ssl, sys, threading
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *a):
        sys.stderr.write("SERVI[%s] %s %s\n" % (self.server.name, self.command, self.path)); sys.stderr.flush()
def run(name, port, tls=False):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(H, directory="/tmp/www"))
    s.name = name
    if tls:
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain("/tmp/c.pem", "/tmp/k.pem")
        s.socket = c.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
run("127.0.0.1:8001", 8001); run("localhost:8002", 8002); run("video.twimg.com:443", 443, True)
threading.Event().wait()
EOF
python3 /tmp/srv.py 2> /tmp/srv.log &
sleep 1
chromium --version
for u in http://127.0.0.1:8001/same.html http://127.0.0.1:8001/twimg.html http://127.0.0.1:8001/other.html \
         http://127.0.0.1:8001/iframe.html https://video.twimg.com/same.html http://localhost:8002/same.html; do
  echo "=== $u"; : > /tmp/srv.log
  timeout 40 chromium --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --ignore-certificate-errors \
    "--host-resolver-rules=MAP video.twimg.com 127.0.0.1" --dump-dom "$u" 2>/dev/null | tr -d '\000' \
    | grep -oE '<p id="r">[^<]*</p>' || echo "(aucune page : navigation bloquée)"
  sleep 0.3; grep -av favicon /tmp/srv.log | grep -a SERVI | sort -u
done
