"""Exact community normalization, ordering and authenticated snapshots."""
import pytest
from pydantic import ValidationError

from campus_backend.community.schemas import PublicProfileUpdate, PostCreate, CommentCreate, ReportCreate
from campus_backend.community.cursor import CommunityCursor
from campus_backend.core.errors import AppError


def test_unicode_profile_boundaries():
    assert PublicProfileUpdate(nickname='\u2000😀\u3000').nickname == '😀'
    assert PublicProfileUpdate(nickname='\u0085\u00a0').nickname is None
    assert PublicProfileUpdate(nickname='\x1c').nickname == '\x1c'
    assert PublicProfileUpdate(nickname='😀' * 24).nickname == '😀' * 24
    for payload in ({'nickname': '😀' * 25}, {'nickname': 1}, {'avatar_key': 'campus_13'}, {'avatar_key': 1}):
        with pytest.raises(ValidationError):
            PublicProfileUpdate(**payload)


def test_body_tags_and_reason_normalization():
    assert PostCreate(body='  内容  ', topic_tags=['competition', 'competition']).topic_tags == ['competition']
    assert CommentCreate(body='  😀  ').body == '😀'
    assert ReportCreate(target_type='post', target_id='p', reason='  内容涉嫌违规  ').reason == '内容涉嫌违规'
    for data in ({'body': ' ', 'topic_tags': ['competition']},
                 {'body': 'x', 'topic_tags': []}, {'body': 'x', 'topic_tags': ['unknown']},
                 {'body': 'x' * 2001, 'topic_tags': ['competition']}):
        with pytest.raises(ValidationError):
            PostCreate(**data)


def test_cursor_authentication_shape_and_binding():
    codec = CommunityCursor(b'test-secret')
    token = codec.encode('a' * 64, 3, (1, 'p'), as_of=123)
    decoded = codec.decode(token, 'a' * 64)
    assert set(decoded) == {'v', 'query', 'as_of', 'boundary', 'last'}
    assert decoded['as_of'] == 123
    assert decoded['last'] == [1, 'p']
    with pytest.raises(AppError) as error:
        codec.decode(token, 'b' * 64)
    assert (error.value.status_code,error.value.code) == (409,'list_changed')
    for broken in ('invalid', token + '=', token[:-5] + 'xxxxx'):
        with pytest.raises(AppError) as error:
            codec.decode(broken, 'a' * 64)
        assert (error.value.status_code,error.value.code) == (422,'invalid_cursor')
