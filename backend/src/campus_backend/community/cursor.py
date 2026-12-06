"""Bounded signed keyset cursors with a first-page sequence boundary.

Query conditions, scoring time, visible first-page boundary and last sort key
are signed. Live scoring inputs are not a historical snapshot.
"""
import base64
import hashlib
import hmac
import json
import math
import os
import secrets

from campus_backend.core.errors import AppError

_PROCESS_KEY = secrets.token_bytes(32)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def encode64(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=').decode('ascii')


def decode64(value):
    raw = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
    if encode64(raw) != value:
        raise ValueError('noncanonical base64')
    return raw


class CommunityCursor:
    def __init__(self, key=None):
        configured = os.environ.get('CAMPUS_COMMUNITY_CURSOR_KEY')
        self.key = key if key is not None else configured.encode() if configured else _PROCESS_KEY

    def encode(self, query, boundary, last, *, as_of):
        body = encode64(canonical(dict(v=4, query=query, as_of=as_of, boundary=boundary, last=last)))
        signature = encode64(hmac.digest(self.key, body.encode(), 'sha256'))
        return f'{body}.{signature}'

    def decode(self, token, query):
        try:
            if not isinstance(token, str) or len(token) > 2048:
                raise ValueError('cursor too large')
            body, signature = token.split('.')
            if not hmac.compare_digest(hmac.digest(self.key, body.encode('ascii'), 'sha256'), decode64(signature)):
                raise ValueError('invalid signature')
            value = json.loads(decode64(body))
            if (not isinstance(value, dict) or set(value) != {'v', 'query', 'as_of', 'boundary', 'last'}
                    or type(value['v']) is not int or value['v'] != 4
                    or not isinstance(value['query'], str) or len(value['query']) != 64
                    or type(value['as_of']) is not int or not 0 <= value['as_of'] <= 253402300799
                    or type(value['boundary']) is not int or value['boundary'] < 0
                    or not isinstance(value['last'], list) or not 1 <= len(value['last']) <= 4
                    or any(not ((type(item) in (int, float) and math.isfinite(item))
                               or (isinstance(item, str) and 0 < len(item) <= 128)) for item in value['last'])):
                raise ValueError('invalid shape')
        except (ValueError, TypeError, UnicodeError, RecursionError):
            raise AppError(422, 'invalid_cursor', '分页标识无效，请重新读取首屏') from None
        if value['query'] != query:
            raise AppError(409, 'list_changed', '账号、排序偏好或筛选条件已变化，请重新读取首屏')
        return value

    def page(self, rows, query, limit, cursor=None, *, as_of, key=None):
        key = key or (lambda row: (row['sequence'],))
        previous = self.decode(cursor, query) if cursor is not None else None
        as_of = previous['as_of'] if previous else as_of
        boundary = previous['boundary'] if previous else max((row['sequence'] for row in rows), default=0)
        last = tuple(previous['last']) if previous else None
        ordered = sorted((row for row in rows if row['sequence'] <= boundary
                          and (last is None or key(row) > last)), key=key)
        items = ordered[:limit]
        next_cursor = (self.encode(query, boundary, key(items[-1]), as_of=as_of)
                       if len(ordered) > limit else None)
        return items, next_cursor
