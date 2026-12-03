"""Full-stack fixture: Chromium keys -> HTTP -> account gateway -> official adapter -> in-memory FakeX.
Run with PLAYWRIGHT=/path/to/playwright [CHROME=/path/to/chrome] python3 -I server/browser_check.py.
No credentials, external requests, real account verification or physical remote.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import devserver
from tests.fake_x import FakeX, TOKEN, ALL_SCOPES, ME
from x_official import Credential, ProviderConfig, XOfficialProvider


def main():
    fake = FakeX()
    for post in fake.posts.values():
        post.pop('attachments', None)  # no third-party URLs in this account-boundary test
    target = '1900000000000000001'
    provider = XOfficialProvider(fake, lambda: Credential(TOKEN, ALL_SCOPES),
                                 ProviderConfig(enable_bookmark_write=True))
    srv = devserver.build_server(provider=provider, feed_min_interval_s=0)
    thread = Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    env = {key: os.environ[key] for key in ('PATH','HOME','CHROME','PLAYWRIGHT','TMPDIR') if key in os.environ}
    env['ORIGIN'] = f'http://127.0.0.1:{srv.port}'
    try:
        subprocess.run(['node', str(HERE/'browser_check.mjs')], env=env, timeout=90, check=True)
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)
    writes = fake.mutations()
    if (len(writes) != 1 or writes[0].method != 'POST' or
            writes[0].url != f'https://api.x.com/2/users/{ME}/bookmarks' or
            json.loads(writes[0].body) != {'tweet_id':target} or target not in fake.bookmarks[ME]):
        raise AssertionError('Unexpected write at synthetic upstream')
    print('PASS: independent fixture-side write count and target verified.')


if __name__ == '__main__':
    main()
