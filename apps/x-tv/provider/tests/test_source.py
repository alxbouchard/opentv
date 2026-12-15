"""Source normalization regressions; existing in-memory transport only."""
import unittest
import urllib.parse

from tests.fake_x import FakeX, ME
from tests.test_provider import P1, make
from x_official import ProviderConfig


class PostIdentity(unittest.TestCase):
    def test_requests_references_under_either_configurable_field_name(self):
        for field in ("tweet.fields", "post.fields"):
            fake, p = make(config=ProviderConfig(fields_param=field))
            p.feed()
            req = next(r for r in fake.requests if "reverse_chronological" in r.url)
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(req.url).query))
            self.assertIn("referenced_tweets", query[field].split(","))
            self.assertNotIn("referenced_tweets.id", query["expansions"])

    def test_reposts_and_ambiguous_references_are_not_action_targets(self):
        cases = ([{"type": "retweeted", "id": "99"}], [{"type": "reposted", "id": "99"}],
                 None, {}, "bad", [None], [{"type": "quoted", "id": "99\n"}],
                 [{"type": "unknown", "id": "99"}],
                 [{"type": "quoted", "id": "99"}, {"type": "quoted", "id": "98"}])
        for refs in cases:
            with self.subTest(refs=refs):
                fake = FakeX()
                cfg = ProviderConfig(enable_bookmark_write=True, enable_like_write=True, like_write_entitled=True)
                _, p = make(fake, cfg)
                p.feed()  # must revoke an earlier safe observation too
                fake.posts[P1]["referenced_tweets"] = refs
                fake.likes[ME].append(P1)
                fake.bookmarks[ME].append(P1)
                item = p.feed()[0]
                self.assertIsNone(item["liked"])
                self.assertIsNone(item["bookmarked"])
                self.assertIsNone(item["videoUrl"])
                self.assertIsNone(item.get("likeTarget"))
                fake.requests.clear()
                for kind in ("like", "bookmark"):
                    for desired in (True, False):
                        result = p.set_action(P1, kind, desired)
                        self.assertEqual((result["status"], result["mutationSent"]), ("denied", False))
                self.assertEqual(fake.requests, [])

    def test_verified_own_post_target_never_uses_quote_or_reply_id(self):
        for refs in ([], [{"type": "quoted", "id": "99"}], [{"type": "replied_to", "id": "98"}]):
            fake = FakeX()
            fake.posts[P1]["referenced_tweets"] = refs
            _, p = make(fake, ProviderConfig(enable_bookmark_write=True))
            self.assertEqual(p.feed()[0].get("likeTarget"), P1)
            fake.requests.clear()
            self.assertEqual(p.set_action("99", "bookmark", True)["mutationSent"], False)
            self.assertEqual(fake.requests, [])
            self.assertEqual(p.set_action(P1, "bookmark", True)["status"], "confirmed")

    def test_duplicate_post_identity_and_partial_api_errors_fail_closed(self):
        from tests.fake_x import ok
        for payload in (
            {"data": [{"id": P1}, {"id": P1}]},
            {"data": [{"id": P1}], "errors": [{"detail": "references unavailable"}]},
        ):
            fake, p = make(config=ProviderConfig(enable_bookmark_write=True))
            p.feed()
            fake.fault("GET", "reverse_chronological$", ok(payload))
            items = p.feed()
            self.assertTrue(all(i.get("likeTarget") is None and i["liked"] is None
                                and i["bookmarked"] is None for i in items))
            fake.requests.clear()
            self.assertFalse(p.set_action(P1, "bookmark", True)["mutationSent"])
            self.assertEqual(fake.requests, [])

    def test_newline_id_is_not_a_decimal_target(self):
        fake = FakeX()
        fake.timeline[ME] = [P1 + "\n"]
        fake.posts[P1 + "\n"] = dict(fake.posts[P1], id=P1 + "\n")
        _, p = make(fake, ProviderConfig(enable_bookmark_write=True))
        self.assertEqual(p.feed(), [])
        self.assertEqual(p.set_action(P1 + "\n", "bookmark", True)["reason"], "invalid_request")


class PostMetadata(unittest.TestCase):
    def test_first_photo_and_utc_timestamp_come_from_existing_response(self):
        fake = FakeX()
        photo = "https://pbs.twimg.com/media/Abc_123?format=jpg&name=large"
        fake.media["3_1"]["url"] = photo
        fake.posts[P1]["created_at"] = "2026-12-14T10:20:30.000Z"
        fake.media["3_2"] = dict(fake.media["3_1"], media_key="3_2", url="https://pbs.twimg.com/media/second.png")
        fake.posts[P1]["attachments"]["media_keys"].append("3_2")
        item = make(fake)[1].feed()[0]
        self.assertEqual(item.get("photoUrl"), photo)
        self.assertEqual(item.get("createdAt"), "2026-12-14T10:20:30Z")
        self.assertEqual(len(fake.requests), 4)
        req = next(r for r in fake.requests if "reverse_chronological" in r.url)
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(req.url).query))
        self.assertIn("created_at", query["tweet.fields"].split(","))
        self.assertIn("url", query["media.fields"].split(","))

    def test_photo_url_validation(self):
        valid = ("https://pbs.twimg.com/media/A-b_12.jpg", "https://pbs.twimg.com/media/A?format=png&name=orig",
                 "https://pbs.twimg.com/media/A.webp?name=small")
        invalid = ("https://pbs.twimg.com/photo.jpg", "http://pbs.twimg.com/media/A.jpg",
                   "https://pbs.twimg.com.evil/media/A.jpg", "https://@pbs.twimg.com/media/A.jpg",
                   "https://pbs.twimg.com:8443/media/A.jpg", "https://pbs.twimg.com/media/../A.jpg",
                   "https://pbs.twimg.com/media/A.svg", "https://pbs.twimg.com/media/A?format=svg&name=large",
                   "https://pbs.twimg.com/media/A.jpg?name=unknown", "https://pbs.twimg.com/media/A.jpg?evil=1",
                   "https://pbs.twimg.com/media/A?format=jpg&format=png&name=large",
                   "https://pbs.twimg.com/media/A.jpg#f", "https://pbs.twimg.com/media/A.jpg\n")
        for url in valid + invalid:
            with self.subTest(url=url):
                fake = FakeX()
                fake.media["3_1"]["url"] = url
                self.assertEqual(make(fake)[1].feed()[0].get("photoUrl"), url if url in valid else None)

    def test_bad_timestamps_and_wrapper_metadata_are_not_exported(self):
        for timestamp in (None, 123, "2026-12-14", "2026-12-14T10:20:30", "2026-02-30T00:00:00Z"):
            fake = FakeX()
            fake.posts[P1]["created_at"] = timestamp
            self.assertIsNone(make(fake)[1].feed()[0].get("createdAt"))
        fake = FakeX()
        fake.posts[P1]["referenced_tweets"] = [{"type": "retweeted", "id": "99"}]
        fake.posts[P1]["created_at"] = "2026-12-14T10:20:30Z"
        fake.media["3_1"]["url"] = "https://pbs.twimg.com/media/A.jpg"
        item = make(fake)[1].feed()[0]
        self.assertIsNone(item.get("photoUrl"))
        self.assertIsNone(item.get("createdAt"))

    def test_quote_media_is_never_used_as_fallback(self):
        from tests.fake_x import ok
        fake = FakeX()
        fake.fault("GET", "reverse_chronological$", ok({
            "data": [{"id": P1, "referenced_tweets": [{"type": "quoted", "id": "99"}]}],
            "includes": {"tweets": [{"id": "99", "attachments": {"media_keys": ["photo", "video"]}}],
                         "media": [{"media_key": "photo", "type": "photo", "url": "https://pbs.twimg.com/media/A.jpg"},
                                   {"media_key": "video", "type": "video", "variants": [
                                       {"content_type": "video/mp4", "bit_rate": 1000,
                                        "url": "https://video.twimg.com/a.mp4"}]}]}}))
        item = make(fake)[1].feed()[0]
        self.assertIsNone(item["videoUrl"])
        self.assertIsNone(item.get("photoUrl"))
        self.assertEqual(item.get("likeTarget"), P1)


class VideoSelection(unittest.TestCase):
    def select(self, variants):
        fake = FakeX()
        fake.media["7_1"]["variants"] = [
            dict(content_type="video/mp4", bit_rate=rate, url=url) for rate, url in variants
        ]
        return make(fake)[1].feed()[0]["videoUrl"]

    def test_prefers_highest_rate_under_pi_ceiling_preserving_query(self):
        hd = "https://video.twimg.com/hd.mp4?tag=12&x=%2F"
        self.assertEqual(self.select([
            (832000, "https://video.twimg.com/low.mp4"), (2176000, hd),
            (3000000, "https://video.twimg.com/bounded.mp4"),
            (8320000, "https://video.twimg.com/huge.mp4"),
        ]), "https://video.twimg.com/bounded.mp4")
        self.assertEqual(self.select([(2176000, hd), (8320000, "https://video.twimg.com/huge.mp4")]), hd)

    def test_falls_back_to_lowest_rate_above_ceiling(self):
        self.assertEqual(self.select([(8320000, "https://video.twimg.com/huge.mp4"),
                                      (4000000, "https://video.twimg.com/lower.mp4")]),
                         "https://video.twimg.com/lower.mp4")

    def test_refuses_non_mp4_unsafe_authorities_and_malformed_rates(self):
        for url in ("http://video.twimg.com/a.mp4", "https://video.twimg.com.evil/a.mp4",
                    "https://user@video.twimg.com/a.mp4", "https://@video.twimg.com/a.mp4",
                    "https://video.twimg.com:8443/a.mp4", "https://video.twimg.com:bad/a.mp4",
                    "https://video.twimg.com/a.m3u8", "https://video.twimg.com/a.mp4#fragment",
                    "https://video.twimg.com/a.mp4\n", "https://video.twimg.com/a.MP4"):
            with self.subTest(url=url):
                self.assertIsNone(self.select([(1000, url)]))
        for rate in (True, -1, "2000", None):
            with self.subTest(rate=rate):
                self.assertIsNone(self.select([(rate, "https://video.twimg.com/a.mp4")]))
        self.assertEqual(self.select([(0, "https://video.twimg.com/gif.mp4")]),
                         "https://video.twimg.com/gif.mp4")
