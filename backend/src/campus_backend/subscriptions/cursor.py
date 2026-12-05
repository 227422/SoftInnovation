"""Authenticated keyset cursors; the development fallback lives only in this process."""
import base64
import hashlib
import hmac
import json
import math
import os
import secrets

from campus_backend.core.errors import AppError

_PROCESS_KEY = secrets.token_bytes(32)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def fingerprint(value):
    return hashlib.sha256(_json(value)).hexdigest()


def _encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b'=').decode('ascii')


def _decode(value):
    decoded = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
    if _encode(decoded) != value:
        raise ValueError('noncanonical cursor')
    return decoded


class CursorCodec:
    def __init__(self, key=None):
        configured = os.environ.get('CAMPUS_NOTICE_CURSOR_KEY')
        self.key = key if key is not None else (configured.encode() if configured else _PROCESS_KEY)
        if not isinstance(self.key, bytes) or not self.key:
            raise ValueError('cursor key must be nonempty bytes')

    def encode(self, *, query, boundary, last, snapshot):
        body = _encode(_json(dict(v=1, query=query, boundary=boundary, last=last, snapshot=snapshot)))
        signature = _encode(hmac.digest(self.key, body.encode('ascii'), 'sha256'))
        return body + '.' + signature

    def decode(self, cursor, *, query):
        try:
            if not isinstance(cursor, str) or len(cursor) > 131072:
                raise ValueError('invalid cursor')
            body, signature = cursor.split('.')
            expected = hmac.digest(self.key, body.encode('ascii'), 'sha256')
            if not hmac.compare_digest(expected, _decode(signature)):
                raise ValueError('signature mismatch')
            value = json.loads(_decode(body))
            if (not isinstance(value, dict) or set(value) != {'v','query','boundary','last','snapshot'}
                    or type(value['v']) is not int or value['v'] != 1
                    or not isinstance(value['query'], str) or len(value['query']) != 64
                    or type(value['boundary']) not in (int,float) or not math.isfinite(value['boundary'])):
                raise ValueError('invalid shape')
            snapshot = value['snapshot']
            if not isinstance(snapshot, list):
                raise ValueError('invalid snapshot')
            previous = 0
            for interval in snapshot:
                if (not isinstance(interval, list) or len(interval) != 2
                        or any(type(v) is not int for v in interval)
                        or not previous < interval[0] <= interval[1]):
                    raise ValueError('invalid version interval')
                previous = interval[1]
            last = value['last']
            if (not isinstance(last, list) or len(last) != 3 or type(last[0]) is not int
                    or last[0] not in (0,1) or type(last[1]) not in (int,float)
                    or not math.isfinite(last[1]) or not isinstance(last[2], str) or not last[2]
                    or (last[0] == 1 and last[1] != 0)):
                raise ValueError('invalid sort key')
        except (ValueError, TypeError, UnicodeError, KeyError, RecursionError):
            raise AppError(422, 'invalid_cursor', '分页标识无效，请重新读取首屏') from None
        if value['query'] != query:
            raise AppError(409, 'list_changed', '订阅或筛选条件已变化，请重新读取首屏')
        return value
