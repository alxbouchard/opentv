"""Account boundary for one local TV session. No account discovery, fallback or retries."""
from threading import Lock


class AccountGateway:
    def __init__(self, provider=None):
        self.provider = provider
        self._visible = {}
        self._lock = Lock()

    def feed(self):
        with self._lock:
            self._visible.clear()
            if self.provider is None:
                raise PermissionError('Compte X non connecté')
            posts = self.provider.feed()
            if not isinstance(posts, list):
                raise ValueError('Fil indisponible')
            snapshot = {}
            for post in posts:
                key = post['id']
                if not isinstance(key, str) or not key or key in snapshot:
                    raise ValueError('Identité de publication ambiguë')
                snapshot[key] = {kind: post.get(field) for kind, field in
                                 [('like', 'liked'), ('bookmark', 'bookmarked')]}
            self._visible = snapshot
            return {'posts': posts}

    def action(self, body):
        with self._lock:
            if self.provider is None or not isinstance(body, dict) or set(body) != {'postId', 'kind', 'desired'}:
                return {'status': 'denied'}
            key, kind, desired = (body[k] for k in ('postId', 'kind', 'desired'))
            if (not isinstance(key, str) or kind not in ('like', 'bookmark') or
                    type(desired) is not bool or key not in self._visible):
                return {'status': 'denied'}
            state = self._visible[key]
            if state[kind] is not (not desired):
                return {'status': 'denied'}
            # An ambiguous outcome must not be repeated on stale state.
            state[kind] = None
            try:
                reply = self.provider.set_action(key, kind, desired)
            except Exception:
                return {'status': 'unknown'}
            if not isinstance(reply, dict):
                return {'status': 'unknown'}
            if reply.get('status') == 'confirmed' and reply.get('value') is desired:
                state[kind] = desired
                return {'status': 'confirmed', 'value': desired}
            if reply.get('status') in ('accepted', 'denied'):
                return {'status': reply['status']}
            return {'status': 'unknown'}
