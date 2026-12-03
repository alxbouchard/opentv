"""Faux serveur X API v2 EN MÉMOIRE (aucun réseau) : état par compte persistant entre « clients ».

Reproduit les points documentés utiles au contrat (docs.x.com, OpenAPI 2.175) : /2/users/me, fil antichronologique
avec includes users/media, liked_tweets (max_results 5..100) et bookmarks (1..100) paginés, POST/DELETE likes et
bookmarks avec `{"data":{"liked"|"bookmarked": bool}}`, Problem JSON en erreur, 429 + retry-after, et le retrait des
écritures J'aime en self-serve (403 client-forbidden). Les pannes sont injectées explicitement par les tests.
"""
import copy
import json
import re
import urllib.parse

from x_official.transport import HttpRequest, HttpResponse, TransportError

ME = "1000000000000000001"
OTHER = "1000000000000000002"
TOKEN = "tok-FAKE-alex-0123456789abcdef"
TOKEN_OTHER = "tok-FAKE-other-fedcba9876543210"
ALL_SCOPES = frozenset({"tweet.read", "users.read", "like.read", "like.write", "bookmark.read", "bookmark.write",
                        "offline.access"})


def problem(status, ptype, title="err"):
    body = {"type": "https://api.x.com/2/problems/" + ptype if ptype else "about:blank", "title": title,
            "status": status, "detail": "fake"}
    return HttpResponse(status, {"content-type": "application/problem+json"}, json.dumps(body).encode())


def ok(obj, status=200, headers=None):
    return HttpResponse(status, dict(headers or {}, **{"content-type": "application/json"}), json.dumps(obj).encode())


class FakeX:
    def __init__(self):
        self.tokens = {TOKEN: {"uid": ME, "scopes": set(ALL_SCOPES)},
                       TOKEN_OTHER: {"uid": OTHER, "scopes": set(ALL_SCOPES)}}
        self.users = {ME: {"id": ME, "username": "alex_tv", "name": "Alex"},
                      OTHER: {"id": OTHER, "username": "autre", "name": "Autre"},
                      "2000000000000000001": {"id": "2000000000000000001", "username": "nasa", "name": "NASA"},
                      "2000000000000000002": {"id": "2000000000000000002", "username": "cbc", "name": "CBC"}}
        self.media = {
            "7_1": {"media_key": "7_1", "type": "video", "preview_image_url": "https://pbs.twimg.com/p.jpg",
                    "variants": [
                        {"content_type": "application/x-mpegURL", "url": "https://video.twimg.com/a.m3u8"},
                        {"content_type": "video/mp4", "bit_rate": 632000, "url": "https://video.twimg.com/low.mp4"},
                        {"content_type": "video/mp4", "bit_rate": 2176000, "url": "https://video.twimg.com/hi.mp4"},
                        {"content_type": "video/mp4", "bit_rate": 9000000, "url": "http://video.twimg.com/plain.mp4"},
                        {"content_type": "video/mp4", "bit_rate": 9900000, "url": "https://evil.example/x.mp4"},
                    ]},
            "3_1": {"media_key": "3_1", "type": "photo", "url": "https://pbs.twimg.com/photo.jpg"},
            "16_1": {"media_key": "16_1", "type": "animated_gif",
                     "variants": [{"content_type": "video/mp4", "bit_rate": 0, "url": "https://video.twimg.com/g.mp4"}]},
        }
        self.posts = {
            "1900000000000000001": {"id": "1900000000000000001", "author_id": "2000000000000000001",
                                    "text": "Lancement", "attachments": {"media_keys": ["3_1", "7_1"]}},
            "1900000000000000002": {"id": "1900000000000000002", "author_id": "2000000000000000002",
                                    "text": "Photo seule", "attachments": {"media_keys": ["3_1"]}},
            "1900000000000000003": {"id": "1900000000000000003", "author_id": "2000000000000000001",
                                    "text": "GIF", "attachments": {"media_keys": ["16_1"]}},
            "1900000000000000004": {"id": "1900000000000000004", "author_id": "9999999999999999999",
                                    "text": "auteur non étendu"},
        }
        self.timeline = {ME: list(self.posts), OTHER: ["1900000000000000002"]}
        self.likes = {ME: ["1900000000000000003"], OTHER: []}       # plus récent d'abord
        self.bookmarks = {ME: ["1900000000000000002"], OTHER: []}
        self.like_write_allowed = False  # self-serve depuis le 20 avril 2026
        self.accepted_fields_params = {"tweet.fields", "post.fields"}
        self.requests = []
        self.faults = []        # liste de (prédicat(req) -> bool, action) consommés une fois
        self.stale = None       # instantané servi aux lectures d'état (cohérence à terme simulée)

    # -------------------------------------------------- outils de test
    def fault(self, method, path_re, action):
        self.faults.append((method, re.compile(path_re), action))

    def mutations(self):
        return [r for r in self.requests if r.method in ("POST", "DELETE")]

    def paths(self):
        return [(r.method, urllib.parse.urlsplit(r.url).path) for r in self.requests]

    def freeze_reads(self):
        self.stale = {"likes": copy.deepcopy(self.likes), "bookmarks": copy.deepcopy(self.bookmarks)}

    # -------------------------------------------------- transport
    def __call__(self, req):
        assert isinstance(req, HttpRequest)
        self.requests.append(req)
        u = urllib.parse.urlsplit(req.url)
        assert u.scheme == "https" and u.hostname == "api.x.com", req.url
        action = None
        for i, (m, rx, act) in enumerate(self.faults):
            if m == req.method and rx.search(u.path):
                action = act
                del self.faults[i]
                break
        if action == "timeout_before":
            raise TransportError("timeout")
        if isinstance(action, HttpResponse):
            return action
        resp = self._route(req, u)
        if action == "timeout_after":
            raise TransportError("timeout")   # appliqué côté serveur, réponse perdue
        return resp

    def _route(self, req, u):
        auth = req.header("Authorization") or ""
        if not auth.startswith("Bearer ") or auth[7:] not in self.tokens:
            return problem(401, None, "Unauthorized")
        acct = self.tokens[auth[7:]]
        uid, scopes = acct["uid"], acct["scopes"]
        q = dict(urllib.parse.parse_qsl(u.query))
        path = u.path

        def need(*s):
            return None if set(s) <= scopes else problem(403, "client-forbidden", "Forbidden")

        if req.method == "GET" and path == "/2/users/me":
            return need("tweet.read", "users.read") or ok({"data": dict(self.users[uid])})
        m = re.fullmatch(r"/2/users/([0-9]+)/(timelines/reverse_chronological|liked_tweets|bookmarks)", path)
        if req.method == "GET" and m:
            if m.group(1) != uid:
                return problem(403, "not-authorized-for-resource")
            kind = m.group(2)
            if kind.startswith("timelines"):
                if need("tweet.read", "users.read"):
                    return need("tweet.read", "users.read")
                if not (set(q) - {"max_results", "expansions", "user.fields", "media.fields"}) <= self.accepted_fields_params:
                    return problem(400, "invalid-request")
                ids = self.timeline[uid][: int(q.get("max_results", 10))]
                return ok(self._expand(ids, q)) if ids else ok({"meta": {"result_count": 0}})
            lst_name = "likes" if kind == "liked_tweets" else "bookmarks"
            if need("like.read" if lst_name == "likes" else "bookmark.read", "tweet.read", "users.read"):
                return problem(403, "client-forbidden")
            n = int(q.get("max_results", 10))
            lo = 5 if lst_name == "likes" else 1
            if not (lo <= n <= 100):
                return problem(400, "invalid-request")
            src = (self.stale or {"likes": self.likes, "bookmarks": self.bookmarks})[lst_name][uid]
            off = int(q.get("pagination_token", "0"))
            page = src[off: off + n]
            meta = {"result_count": len(page)}
            if off + n < len(src):
                meta["next_token"] = str(off + n)
            return ok({"data": [{"id": i, "text": self.posts.get(i, {}).get("text", "")} for i in page],
                       "meta": meta} if page else {"meta": meta})
        m = re.fullmatch(r"/2/users/([0-9]+)/(likes|bookmarks)(?:/([0-9]+))?", path)
        if m and req.method in ("POST", "DELETE"):
            if m.group(1) != uid:
                return problem(403, "not-authorized-for-resource")
            kind = m.group(2)
            if kind == "likes" and not self.like_write_allowed:
                return problem(403, "client-forbidden")
            if need("like.write" if kind == "likes" else "bookmark.write", "tweet.read", "users.read"):
                return problem(403, "client-forbidden")
            if req.method == "POST":
                if m.group(3) or req.header("Content-Type") != "application/json":
                    return problem(400, "invalid-request")
                body = json.loads(req.body.decode())
                if set(body) != {"tweet_id"}:
                    return problem(400, "invalid-request")
                pid = body["tweet_id"]
            else:
                if req.body or not m.group(3):
                    return problem(400, "invalid-request")
                pid = m.group(3)
            if pid not in self.posts:
                return problem(404, "resource-not-found")
            lst = (self.likes if kind == "likes" else self.bookmarks)[uid]
            if pid in lst:
                lst.remove(pid)
            if req.method == "POST":
                lst.insert(0, pid)
            field = "liked" if kind == "likes" else "bookmarked"
            return ok({"data": {field: req.method == "POST"}})
        return problem(404, "resource-not-found")

    def _expand(self, ids, q):
        exp = set((q.get("expansions") or "").split(","))
        data, users, media = [], {}, {}
        for i in ids:
            p = dict(self.posts[i])
            data.append(p)
            if "author_id" in exp and p.get("author_id") in self.users:
                users[p["author_id"]] = self.users[p["author_id"]]
            if "attachments.media_keys" in exp:
                for k in p.get("attachments", {}).get("media_keys", []):
                    media[k] = self.media[k]
        inc = {}
        if users:
            inc["users"] = list(users.values())
        if media:
            inc["media"] = list(media.values())
        return {"data": data, "includes": inc,
                "meta": {"result_count": len(data), "newest_id": ids[0], "oldest_id": ids[-1]}}
