"""(TESTS SEULEMENT, jamais installé) Service OpenTV lancé depuis l'arborescence INSTALLÉE par install.sh --root.

    python3 -I x_account_bench_host.py <root>/opt/opentv/lib <spec.json>

Importe opentv_pi, x_account, x_official et xtv_gateway depuis <lib> (vérifié et rapporté), construit la VRAIE `App`
(fabrique de production xaccountlink.build : configuration du propriétaire via OPENTV_X_ACCOUNT_CONFIG) avec pour
seule couture `x_account_transport` = le VRAI UrllibTransport installé, résolution épinglée sur le faux X loopback.
Toute connexion sortante hors boucle locale est refusée et rapportée. Journal JSON du service sur stdout (« LOG »).
Protocole : « READY <json> » puis service jusqu'à la fermeture de stdin.
"""
import importlib.util
import json
import os
import socket
import ssl
import sys
import threading

LIB, SPEC = sys.argv[1], sys.argv[2]
sys.path.insert(0, LIB)
from opentv_pi import app as appmod, config, web  # noqa: E402  (installés)
import x_account  # noqa: E402,F401
import x_official  # noqa: E402,F401
import xtv_gateway  # noqa: E402,F401

with open(SPEC, encoding="utf-8") as f:
    spec = json.load(f)
OUTBOUND = []
_connect = socket.socket.connect


def _guarded(self, addr):
    if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1"):
        OUTBOUND.append(str(addr[0]))
        raise OSError("hors boucle locale refusé au banc")
    return _connect(self, addr)


socket.socket.connect = _guarded

# banc du compte (test) chargé APRÈS les modules installés : il réutilise x_official déjà importé depuis <lib>
_s = importlib.util.spec_from_file_location("xtv_account_loopback", spec["loopback_py"])
lb = importlib.util.module_from_spec(_s)
_s.loader.exec_module(lb)
transport = lb.real_transport({"api.x.com": spec["fakex_port"]}, ssl.create_default_context(cafile=spec["ca"]))

lock = threading.Lock()


def log(event, **fields):
    rec = {"event": event}
    rec.update(fields)
    with lock:
        sys.stdout.write("LOG " + json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
        sys.stdout.flush()


class Net:
    def __call__(self, argv, timeout):
        if argv[:2] == ["nmcli", "-t"]:
            return 0, "eth0:ethernet:connected:Wired connection 1\nwlan0:wifi:disconnected:\n"
        if argv[:2] == ["ip", "-4"]:
            return 0, "2: eth0    inet 192.168.2.40/24 brd 192.168.2.255 scope global eth0\n"
        return 1, ""


cfg = config.Config(spec["env"])
cfg.ensure_dirs()
a = appmod.App(cfg, runner=Net(), log=log, proc_root=spec["proc_root"], x_account_transport=transport)
config.save_device(cfg, {"name": "Salon"})
a.reload_device()
srv = web.WebServers(a)
srv.start_tv()
a.tick()
srv.sync_lan()
real_lib = os.path.realpath(LIB) + os.sep
mods = {m: os.path.realpath(getattr(sys.modules[m], "__file__", "") or "") for m in list(sys.modules)
        if m.split(".")[0] in ("opentv_pi", "x_account", "x_official", "xtv_gateway")}
with lock:
    sys.stdout.write("READY " + json.dumps({
        "tv_port": srv.tv_port(), "reason": a.x_account_reason, "modules": sorted(mods),
        "outside_lib": sorted(m for m, p in mods.items() if not p.startswith(real_lib))}) + "\n")
    sys.stdout.flush()
stop = threading.Event()
threading.Thread(target=lambda: (sys.stdin.read(), stop.set()), daemon=True).start()
while not stop.wait(0.5):
    a.tick()
    srv.sync_lan()
if a.x_account_adapter is not None:
    a.x_account_adapter.close()
srv.stop()
with lock:
    sys.stdout.write("BYE " + json.dumps({"outbound": OUTBOUND}) + "\n")
    sys.stdout.flush()
