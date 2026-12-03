"""Son du kiosque : sortie ALSA HDMI ciblée par le vrai connecteur, repli ALSA « default » inchangé sinon.

Mesure terrain (Pi salon, Chromium 156.0.8078.73, banc isolé hors compte kiosque, geste clavier réel puis démutage,
zéros numériques) : sans flag, le service audio de Chromium ouvre card0 « Headphones » (jack) ; avec
--alsa-output-device=hdmi:CARD=vc4hdmi0,DEV=0 il ouvre vc4hdmi0 (IEC958_SUBFRAME_LE, 48 kHz, 2 voies). Mais ce codec
refuse 1 voie (Pi 0.7.30 : « Channels count (1) not available », clips mono muets) : depuis 0.7.31 le périphérique est
plug:"hdmi:CARD=vc4hdmiN,DEV=0", guillemets doubles LITTÉRAUX dans UN SEUL argument (aplay Pi : mono et stéréo OK).
Ici on prouve seulement la décision du lanceur (argv exact) sur des arbres sysfs/procfs simulés ; le routage réel
reste un gate terrain.
OPT-IN : le flag n'est possible qu'avec OPENTV_KIOSK_HDMI_AUDIO=1 exactement ; sinon argv identique au lanceur d'avant
(4e4fe0c, comparé quand l'historique Git est présent).
"""
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import unittest

from tests._common import PI4, ROOT

KIOSK = os.path.join(PI4, "bin", "opentv-kiosk-browser")
DIRECT = "/usr/lib/chromium/chromium"
FLAG = "--alsa-output-device="
DEV0 = 'plug:"hdmi:CARD=vc4hdmi0,DEV=0"'      # guillemets internes littéraux, un seul argument
DEV1 = 'plug:"hdmi:CARD=vc4hdmi1,DEV=0"'


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def code_only(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


# état mesuré sur le salon : HDMI-A-1 connected/enabled, HDMI-A-2 disconnected/disabled, vc4hdmi0 -> card1
SALON = {"drm": {"card1-HDMI-A-1": ("connected", "enabled"), "card1-HDMI-A-2": ("disconnected", "disabled")},
         "alsa": {"card0": "Headphones", "card1": "vc4hdmi0", "card2": "vc4hdmi1"},
         "links": {"Headphones": "card0", "vc4hdmi0": "card1", "vc4hdmi1": "card2"}}


class TestKioskAudioRoute(unittest.TestCase):

    def run_kiosk(self, drm, alsa, links, env=None, pcm=True, text=None):
        d = tempfile.mkdtemp(prefix="otvka", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        out = os.path.join(d, "argv")
        path = d + DIRECT
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:     # souche « directe » (sans #!) : écrit son argv, séparé par NUL (octets exacts)
            f.write('printf "%%s\\0" "$0" "$@" > "%s"\n' % out)
        os.chmod(path, 0o755)
        for name, (st, en) in drm.items():
            c = os.path.join(d, "sys/class/drm", name)
            os.makedirs(c)
            for k, v in (("status", st), ("enabled", en)):
                if v is not None:
                    with open(os.path.join(c, k), "w") as f:
                        f.write(v + "\n")
        asound = os.path.join(d, "proc/asound")
        os.makedirs(asound)
        for card, cid in alsa.items():
            os.makedirs(os.path.join(asound, card))
            with open(os.path.join(asound, card, "id"), "w") as f:
                f.write(cid + "\n")
            if pcm:
                os.makedirs(os.path.join(asound, card, "pcm0p"))
        for name, tgt in links.items():
            os.symlink(tgt, os.path.join(asound, name))
        text_given, text = text, (read(KIOSK) if text is None else text)
        for p in ("/sys/class/drm", "/proc/asound"):
            self.assertIn(code_only(text).count('"%s"' % p), (1,) if text_given is None else (0, 1), p)
            text = text.replace('"%s"' % p, '"%s%s"' % (d, p))
        text = re.sub(r"(?<![\w/.])/usr/(lib|bin)/chromium", lambda m: d + m.group(0), text)
        text = text.replace("/opt/opentv/", d + "/opt/opentv/")
        script = os.path.join(d, "kiosk")
        with open(script, "w") as f:
            f.write(text)
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        self.addCleanup(srv.close)
        port = srv.getsockname()[1]
        e = {"PATH": "/usr/bin:/bin", "OPENTV_TV_PORT": str(port), "OPENTV_KIOSK_PROFILE": d + "/profile",
             "OPENTV_KIOSK_HDMI_AUDIO": "1"}   # opt-in par défaut ici ; None = variable absente
        e.update(env or {})
        e = {k: v for k, v in e.items() if v is not None}
        p = subprocess.run(["bash", script], capture_output=True, env=e, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])
        raw = read(out)
        self.assertTrue(raw.endswith("\0"))
        argv = [a.replace(d, "") for a in raw[:-1].split("\0")]
        logs = [json.loads(l) for l in p.stderr.decode().replace(d, "").splitlines() if l.startswith("{")]
        return argv, logs

    def audio(self, argv):
        return [a for a in argv if "alsa" in a.lower() or "audio" in a.lower()]

    def assert_fallback(self, argv, logs, reason):
        self.assertEqual(self.audio(argv), [])
        self.assertEqual([l for l in logs if l["event"].startswith("kiosk_audio")],
                         [{"event": "kiosk_audio_default", "detail": reason}])

    def test_salon_state_targets_hdmi0_by_stable_name(self):
        argv, logs = self.run_kiosk(SALON["drm"], SALON["alsa"], SALON["links"])
        self.assertEqual(self.audio(argv), [FLAG + DEV0])
        self.assertIn({"event": "kiosk_audio", "detail": DEV0}, logs)   # journal JSON valide, guillemets échappés
        # placé avant le profil et l'URL ; rien d'autre ne change par rapport au repli
        self.assertLess(argv.index(FLAG + DEV0),
                        [i for i, a in enumerate(argv) if a.startswith("--user-data-dir=")][0])
        base, _ = self.run_kiosk(SALON["drm"], SALON["alsa"], SALON["links"], env={"OPENTV_KIOSK_HDMI_AUDIO": "0"})
        self.assertEqual([a for a in argv if not a.startswith(FLAG)][:-1], base[:-1])   # URL : port différent

    def test_card_order_does_not_matter(self):
        argv, _ = self.run_kiosk(SALON["drm"], {"card0": "vc4hdmi0", "card1": "Headphones", "card2": "vc4hdmi1"},
                                 {"vc4hdmi0": "card0", "Headphones": "card1", "vc4hdmi1": "card2"})
        self.assertEqual(self.audio(argv), [FLAG + DEV0])

    def test_second_port_when_configured_and_only_one_enabled(self):
        drm = {"card1-HDMI-A-1": ("disconnected", "disabled"), "card1-HDMI-A-2": ("connected", "enabled")}
        argv, _ = self.run_kiosk(drm, SALON["alsa"], SALON["links"], env={"OPENTV_HDMI_OUTPUT": "HDMI-A-2"})
        self.assertEqual(self.audio(argv), [FLAG + DEV1])

    def test_connector_name_is_matched_exactly(self):
        # un nom qui commence pareil (HDMI-A-11) n'est ni le connecteur visé ni un doublon ; s'il est activé : ambigu
        drm = dict(SALON["drm"], **{"card1-HDMI-A-11": ("disconnected", "disabled")})
        argv, _ = self.run_kiosk(drm, SALON["alsa"], SALON["links"])
        self.assertEqual(self.audio(argv), [FLAG + DEV0])
        drm = dict(SALON["drm"], **{"card1-HDMI-A-11": ("connected", "enabled")})
        argv, logs = self.run_kiosk(drm, SALON["alsa"], SALON["links"])
        self.assert_fallback(argv, logs, "hdmi_ambiguous")

    def test_default_output_is_hdmi_a_1_not_another_enabled_port(self):
        drm = {"card1-HDMI-A-1": ("disconnected", "disabled"), "card1-HDMI-A-2": ("connected", "enabled")}
        argv, logs = self.run_kiosk(drm, SALON["alsa"], SALON["links"])
        self.assert_fallback(argv, logs, "connector_disconnected_disabled")

    def test_fallbacks_keep_alsa_default(self):
        S = SALON
        cases = [
            ({"OPENTV_KIOSK_HDMI_AUDIO": "0"}, S["drm"], S["alsa"], S["links"], True, "disabled"),
            ({"OPENTV_HDMI_OUTPUT": "HDMI-A-3"}, S["drm"], S["alsa"], S["links"], True, "output_invalid"),
            ({"OPENTV_HDMI_OUTPUT": "DSI-1"}, S["drm"], S["alsa"], S["links"], True, "output_invalid"),
            ({"OPENTV_HDMI_OUTPUT": "HDMI-A-1 "}, S["drm"], S["alsa"], S["links"], True, "output_invalid"),
            ({}, {}, S["alsa"], S["links"], True, "connector_count_0"),
            ({}, {"card1-HDMI-A-1": ("connected", "enabled"), "card2-HDMI-A-1": ("connected", "enabled")},
             S["alsa"], S["links"], True, "connector_count_2"),
            ({}, {"card1-HDMI-A-1": ("disconnected", "disabled")}, S["alsa"], S["links"], True,
             "connector_disconnected_disabled"),
            ({}, {"card1-HDMI-A-1": ("connected", "disabled")}, S["alsa"], S["links"], True,
             "connector_connected_disabled"),
            ({}, {"card1-HDMI-A-1": ("disconnected", "enabled")}, S["alsa"], S["links"], True,
             "connector_disconnected_enabled"),
            ({}, {"card1-HDMI-A-1": ("unknown", "enabled")}, S["alsa"], S["links"], True,
             "connector_unknown_enabled"),
            ({}, {"card1-HDMI-A-1": (None, None)}, S["alsa"], S["links"], True, "connector__"),
            ({}, {"card1-HDMI-A-1": ("connected", "enabled"), "card1-HDMI-A-2": ("connected", "enabled")},
             S["alsa"], S["links"], True, "hdmi_ambiguous"),
            ({}, {"card1-HDMI-A-1": ("connected", "enabled"), "card1-HDMI-A-2": ("disconnected", "enabled")},
             S["alsa"], S["links"], True, "hdmi_ambiguous"),
            ({}, S["drm"], {"card0": "Headphones"}, {"Headphones": "card0"}, True, "alsa_card_missing"),
            ({}, S["drm"], S["alsa"], {"vc4hdmi0": "../card1"}, True, "alsa_card_missing"),
            ({}, S["drm"], S["alsa"], {"vc4hdmi0": "card0"}, True, "alsa_id_mismatch"),
            ({}, S["drm"], S["alsa"], S["links"], False, "alsa_pcm_missing"),
        ]
        for env, drm, alsa, links, pcm, reason in cases:
            with self.subTest(reason=reason, env=env, drm=drm):
                argv, logs = self.run_kiosk(drm, alsa, links, env=env, pcm=pcm)
                self.assert_fallback(argv, logs, reason)

    def test_alsa_card_directory_must_be_a_symlink(self):
        argv, logs = self.run_kiosk(SALON["drm"], {"card0": "Headphones", "vc4hdmi0": "vc4hdmi0"},
                                    {"Headphones": "card0"})
        self.assert_fallback(argv, logs, "alsa_card_missing")

    def test_opt_in_switch_is_exactly_1_otherwise_previous_behaviour(self):
        S = SALON
        on, _ = self.run_kiosk(S["drm"], S["alsa"], S["links"], env={"OPENTV_KIOSK_HDMI_AUDIO": "1"})
        self.assertEqual(self.audio(on), [FLAG + DEV0])
        base = None
        for v in (None, "", "0", "true", "yes", "on", " 1", "1 ", "01", "2", "1\n"):
            with self.subTest(value=v):
                argv, logs = self.run_kiosk(S["drm"], S["alsa"], S["links"], env={"OPENTV_KIOSK_HDMI_AUDIO": v})
                self.assert_fallback(argv, logs, "disabled")
                base = base or argv
                self.assertEqual(argv[:-1], base[:-1])
        self.assertEqual([a for a in on if not a.startswith(FLAG)][:-1], base[:-1])

    def test_without_opt_in_argv_is_identical_to_the_installed_launcher(self):
        # 4e4fe0c = lanceur actuellement installé (avant le routage) : même argv sans opt-in, sur le même état salon
        try:
            old = subprocess.run(["git", "-C", ROOT, "show", "4e4fe0c:scripts/pi4/bin/opentv-kiosk-browser"],
                                 capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            old = None
        if old is None or old.returncode != 0:
            self.skipTest("historique Git 4e4fe0c absent (archive sans .git) : comparaison non faite")
        S = SALON
        prev, _ = self.run_kiosk(S["drm"], S["alsa"], S["links"], text=old.stdout.decode("utf-8"),
                                 env={"OPENTV_KIOSK_HDMI_AUDIO": None})
        for env in ({"OPENTV_KIOSK_HDMI_AUDIO": None}, {"OPENTV_KIOSK_HDMI_AUDIO": "0"}):
            now, _ = self.run_kiosk(S["drm"], S["alsa"], S["links"], env=env)
            self.assertEqual(now[:-1], prev[:-1], env)
        on, _ = self.run_kiosk(S["drm"], S["alsa"], S["links"], env={"OPENTV_KIOSK_HDMI_AUDIO": "1"})
        self.assertEqual([a for a in on if not a.startswith(FLAG)][:-1], prev[:-1])
        self.assertNotEqual(on[:-1], prev[:-1])

    def test_hdmi_device_is_one_argv_element_with_literal_inner_quotes(self):
        # octets exacts reçus par Chromium : un seul élément, guillemets doubles intacts, ni échappement ni découpage
        argv, logs = self.run_kiosk(SALON["drm"], SALON["alsa"], SALON["links"])
        dev = [a for a in argv if a.startswith(FLAG)]
        self.assertEqual(dev, ['--alsa-output-device=plug:"hdmi:CARD=vc4hdmi0,DEV=0"'])
        self.assertEqual(dev[0].encode(), b'--alsa-output-device=plug:\x22hdmi:CARD=vc4hdmi0,DEV=0\x22')
        self.assertEqual(sum(1 for a in argv if "hdmi" in a.lower() or "plug" in a.lower()), 1)
        self.assertFalse([a for a in argv if "\\" in a or "'" in a])
        self.assertEqual([l["detail"] for l in logs if l["event"] == "kiosk_audio"], [DEV0])

    def test_source_never_touches_volume_mixer_or_sound_server(self):
        code = code_only(read(KIOSK))
        self.assertEqual(code.count(FLAG), 1)
        self.assertEqual(re.findall(r'"plug:.*hdmi:CARD=.*', code), ['"plug:\\"hdmi:CARD=$card,DEV=0\\""'])
        self.assertEqual(code.count("hdmi:CARD="), 1)
        self.assertNotRegex(code, r"\bALSA_CARD\b")          # aucune variable d'environnement ALSA exportée
        for bad in ("amixer", "alsactl", "pulse", "pipewire", "volume", "aplay", "--autoplay-policy",
                    "--no-user-gesture", "plughw", "asound.conf", "asoundrc"):
            self.assertNotIn(bad, code.lower(), bad)


if __name__ == "__main__":
    unittest.main()
