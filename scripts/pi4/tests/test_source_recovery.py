"""Récupération Cinéma : vrai moteur, sites synthétiques sans réseau ni navigateur."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from tests._common import NANOPI
from tests.test_playback import (ANCHOR, CAT, HTML, ITEM, OK_ENV, SECRETS, FakeClient, Site,
                                 site_routes, wait_state, write_cat, write_env)
from opentv_pi import playback, source


PAIRS = [("101", "500"), ("102", "501"), ("103", "502")]
MOVED = [("101", "9876"), ("102", "4001"), ("103", "7712")]


def notice(*hosts):
    return (200, HTML, "".join(f'<a href="https://{h}/">{h}</a>' for h in hosts).encode())


def moved(host="nouvo.org", prefix="pfxcc3", token="nouvo", pairs=MOVED):
    routes = site_routes(host, prefix, token, pairs)
    routes[ANCHOR] = notice(host)
    return routes


def modern(routes, pairs=MOVED, prefix="pfxcc3", token="nouvo"):
    listing = next(k for k in routes if "/home/" in k)
    page = []
    for sid, link in pairs:
        href = f"/{prefix}/b/{token}/{link}"
        page.append(f'<div class="tp"><a class="aff" href="{href}"></a><button data-film="{sid}"></button>'
                    f'<a href="{href}" class="c__titre">Film {sid}</a></div>')
    routes[listing] = (200, HTML, "".join(page).encode())
    return routes


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.engine = source.load_engine(NANOPI)
        self.cfg = source.SourceConfig.load(write_env(tmp.name, OK_ENV), uid_ok=(os.geteuid(),),
                                            valid_host=self.engine.valid_public_host)
        self.now = 50000.
        self.logs = []
        self.site = Site(site_routes("ancra.net", "pfxaa1", "ancra", PAIRS))
        self.catalogue = write_cat(tmp.name, CAT)
        self.src = self.make(self.site)

    def make(self, fetch):
        return source.Source(self.cfg, NANOPI, str(self.path / "state"), self.catalogue, fetch=fetch,
                             log=lambda e, **f: self.logs.append((e, f)), clock=lambda: self.now, engine=self.engine)

    def lookup(self, s=None):
        return (s or self.src).detail_url(ITEM, time.monotonic() + 5)[0]

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.path.rglob("*.json")}

    def test_failed_check_never_opens_stale_and_next_ok_retries(self):
        self.lookup()
        good = self.snapshot()
        self.now += 8 * 3600
        self.site.routes = {ANCHOR: (502, HTML, b"")}
        for _ in range(2):
            with self.assertRaisesRegex(source.SourceError, "discovery_failed"):
                self.lookup()
            self.assertEqual(self.snapshot(), good)
        self.site.routes = moved()
        self.assertEqual(self.lookup(), "https://nouvo.org/pfxcc3/b/nouvo/9876")
        self.site.log.clear()
        self.lookup()
        self.assertEqual(self.site.log, [])
        for secret in SECRETS:
            self.assertNotIn(secret, json.dumps(self.logs))

    def test_dead_migrated_host_cannot_starve_slow_anchor_and_second_move(self):
        self.site.routes = moved()
        self.lookup()
        self.now += 400
        dst = Site(moved("terzo.net", "other3", "terzo"))
        catalogue = Path(self.catalogue).read_bytes()
        tick, calls = [0.], []

        def network(url, timeout):
            calls.append(url)
            delay = 90 if "nouvo.org" in url else (11.5 if url == ANCHOR else 0.25)
            tick[0] += min(delay, timeout)
            if delay > timeout:
                raise self.engine.FetchError("TimeoutError")
            return dst(url, timeout)

        s = self.make(network)
        budget = playback.Playback(s, FakeClient()).open_budget_s
        with mock.patch.object(time, "monotonic", side_effect=lambda: tick[0]):
            url, _ = s.detail_url(ITEM, budget)
        self.assertEqual(url, "https://terzo.net/other3/b/terzo/9876")
        self.assertIn(ANCHOR, calls)
        self.assertLess(tick[0], budget)
        self.assertEqual(Path(self.catalogue).read_bytes(), catalogue)

    def test_modern_cards_survive_move_even_when_route_api_is_down(self):
        self.site.routes = modern(moved())
        self.assertEqual(self.lookup(), "https://nouvo.org/pfxcc3/b/nouvo/9876")
        self.assertFalse(any("api_films" in u for u in self.site.log))
        self.assertEqual(sum("/home/" in u for u in self.site.log), 1)

    def test_revalidation_picks_new_opaque_id_even_at_same_origin(self):
        self.lookup()
        self.now += 400
        self.site.routes = modern(site_routes("ancra.net", "pfxbb2", "ancra", MOVED), prefix="pfxbb2", token="ancra")
        self.assertEqual(self.lookup(), "https://ancra.net/pfxbb2/b/ancra/9876")

    def test_conflicting_cards_do_not_use_old_direct_path(self):
        self.lookup()
        self.now += 400
        self.site.routes = modern(site_routes("ancra.net", "pfxbb2", "ancra", MOVED), MOVED + [("101", "22")],
                                  prefix="pfxbb2", token="ancra")
        with self.assertRaises(source.SourceError):
            self.lookup()

    def test_reject_ambiguous_notice_and_untrusted_redirect(self):
        for entry in (notice("nouvo.org", "terzo.net"), (302, {"location": "https://nouvo.org/"}, b""),
                      notice("127.0.0.1"), notice("films.local")):
            self.site.routes = moved()
            self.site.routes[ANCHOR] = entry
            self.site.log.clear()
            with self.assertRaises(source.SourceError):
                self.lookup()
            self.assertEqual(self.site.log, [ANCHOR])

    def test_foreign_never_replays_but_next_ok_revalidates_immediately(self):
        self.lookup()
        self.site.routes = moved()
        cl = FakeClient(outcome="foreign")
        p = playback.Playback(self.src, cl, poll_s=.01, gate=lambda: "owner")
        for _ in range(2):
            self.assertTrue(p.start("films/101", ITEM)[0])
            v = wait_state(p, ("unavailable",))
            self.assertEqual(v["reason"], "foreign")
            self.assertTrue(p.ack(v["seq"]))
        self.assertEqual([r["url"] for r in cl.reqs if r["op"] == "open"],
                         ["https://ancra.net/pfxaa1/b/ancra/500", "https://nouvo.org/pfxcc3/b/nouvo/9876"])

    def test_expired_budget_means_zero_requests(self):
        with self.assertRaises(source.SourceError):
            self.src.detail_url(ITEM, time.monotonic() - 1)
        self.assertFalse(self.site.log)

    def test_back_while_fetch_is_blocked_cannot_launch_late(self):
        started, release, done = threading.Event(), threading.Event(), threading.Event()
        cl = FakeClient()

        def blocked(url, timeout):
            started.set()
            release.wait(3)
            return self.site(url, timeout)

        s = self.make(blocked)
        real = s.detail_url

        def lookup(*args, **kwargs):
            try:
                return real(*args, **kwargs)
            finally:
                done.set()

        s.detail_url = lookup
        p = playback.Playback(s, cl, poll_s=.01, gate=lambda: "owner")
        self.assertTrue(p.start("films/101", ITEM)[0])
        try:
            self.assertTrue(started.wait(1))
            p.close("back")
            self.assertEqual(wait_state(p, ("closed",), timeout=.6)["state"], "closed")
        finally:
            release.set()
            done.wait(1)
        self.assertFalse(cl.reqs)
        self.assertTrue(done.is_set())
        self.assertEqual(self.site.log, [ANCHOR])
        self.assertIsNone(s.resolver.cache)

    def test_newer_catalogue_epoch_visible_to_running_service(self):
        self.lookup()
        self.now += 10
        self.site.routes = moved()
        refresh = self.make(self.site)
        refresh.resolver.refresh(budget=3)
        self.assertEqual(self.lookup(), "https://nouvo.org/pfxcc3/b/nouvo/9876")

    def test_default_fetch_refuses_local_addresses_before_http(self):
        with mock.patch("opentv_pi.playerd.resolve_host", return_value=["127.0.0.1"]), \
                mock.patch.object(self.engine, "http_fetch", side_effect=self.site):
            with self.assertRaises(source.SourceError):
                self.lookup(self.make(None))
        self.assertFalse(self.site.log)

    def test_old_prefix_with_reassigned_path_never_plays_another_item(self):
        self.lookup()
        self.now += 301
        self.site.routes = site_routes("ancra.net", "pfxbb2", "ancra", [("102", "500"), ("103", "702")])
        with self.assertRaisesRegex(source.SourceError, "unmapped"):
            self.lookup()

    def test_different_prefix_requires_exact_hit_after_restart(self):
        self.lookup()
        self.now += 301
        self.site.routes = site_routes("ancra.net", "pfxbb2", "ancra", [("102", "555"), ("103", "702")])
        with self.assertRaisesRegex(source.SourceError, "unmapped"):
            self.lookup()
        with self.assertRaisesRegex(source.SourceError, "unmapped"):
            self.lookup(self.make(self.site))

    def test_recheck_same_origin_route_missing_cannot_repeat_failed_url(self):
        self.lookup()
        self.src.invalidate(ITEM)
        self.site.routes = site_routes("ancra.net", "pfxaa1", "ancra", [("103", "702")])
        with self.assertRaisesRegex(source.SourceError, "unmapped"):
            self.lookup()
        with self.assertRaisesRegex(source.SourceError, "unmapped"):
            self.lookup()

    def test_unavailable_during_discovery_never_opens_player(self):
        self.lookup()
        self.now += 301
        self.site.routes = {ANCHOR: (502, HTML, b"")}
        cl = FakeClient()
        p = playback.Playback(self.src, cl, poll_s=.01, gate=lambda: "owner")
        self.assertTrue(p.start("films/101", ITEM)[0])
        v = wait_state(p, ("unavailable", "playing"))
        self.assertEqual(v["reason"], "source_discovery_failed")
        self.assertEqual(cl.reqs, [])
        self.assertTrue(p.ack(v["seq"]))
        self.site.routes = moved()
        self.assertTrue(p.start("films/101", ITEM)[0])
        self.assertEqual(wait_state(p, ("playing",))["state"], "playing")
        cl.press("back")
        self.assertEqual(wait_state(p, ("closed",))["reason"], "back")
        self.assertEqual([r["url"] for r in cl.reqs if r["op"] == "open"],
                         ["https://nouvo.org/pfxcc3/b/nouvo/9876"])

    def test_reject_wrong_token_before_commit(self):
        self.lookup()
        good = self.snapshot()
        self.now += 400
        self.site.routes = moved(token="invalid")
        with self.assertRaises(source.SourceError):
            self.lookup()
        self.assertEqual(self.snapshot(), good)

    def test_deadline_and_back_do_not_start_parallel_fetches(self):
        release, done = threading.Event(), threading.Event()
        calls = []

        def slow(url, timeout):
            calls.append(url)
            release.wait(3)
            done.set()
            return self.site(url, timeout)

        s, cl = self.make(slow), FakeClient()
        p = playback.Playback(s, cl, poll_s=.01, gate=lambda: "owner", open_budget_s=.15)
        self.assertTrue(p.start("films/101", ITEM)[0])
        try:
            v = wait_state(p, ("unavailable",), timeout=1)
            self.assertEqual(v["reason"], "source_timeout")
            with self.assertRaisesRegex(source.SourceError, "busy"):
                self.lookup(s)
        finally:
            release.set()
            self.assertTrue(done.wait(1))
        self.assertFalse(cl.reqs)
        self.assertEqual(calls, [ANCHOR])

    def test_strict_https_rejects_same_host_downgrade(self):
        self.site.routes[ANCHOR] = 302, {"location": "http://ancra.net/pfxaa1/"}, b""
        with self.assertRaises(source.SourceError):
            self.lookup()
        self.assertEqual(self.site.log, [ANCHOR])

    def test_confirmed_new_disk_epoch_beats_still_responding_old_one(self):
        self.site.routes = moved()
        self.lookup()
        self.now += 20
        self.site.routes = moved("terzo.net", "other3", "terzo")
        self.make(self.site).resolver.refresh(budget=3)
        self.site.routes.update(site_routes("nouvo.org", "pfxcc3", "nouvo", MOVED))
        self.assertEqual(self.lookup(), "https://terzo.net/other3/b/terzo/9876")

    def test_migrated_host_recovers_while_anchor_is_still_down(self):
        self.site.routes = moved()
        self.lookup()
        self.now += 400
        self.site.routes = {}
        with self.assertRaises(source.SourceError):
            self.lookup()
        self.site.routes = site_routes("nouvo.org", "pfxcc3", "nouvo", MOVED)
        self.assertEqual(self.lookup(), "https://nouvo.org/pfxcc3/b/nouvo/9876")

    def test_dead_root_with_leftover_pages_does_not_hide_a_new_notice(self):
        self.site.routes = moved()
        self.lookup()
        self.now += 400
        self.site.routes.update(moved("terzo.net", "other3", "terzo"))
        self.site.routes["https://nouvo.org/"] = 502, HTML, b""
        self.assertEqual(self.lookup(), "https://terzo.net/other3/b/terzo/9876")

    def test_refused_root_redirect_is_not_a_reason_to_use_cached_prefix(self):
        self.lookup()
        good = self.snapshot()
        self.now += 400
        self.site.routes[ANCHOR] = 302, {"location": "https://nouvo.org/"}, b""
        with self.assertRaises(source.SourceError):
            self.lookup()
        self.assertEqual(self.snapshot(), good)
