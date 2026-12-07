"""Real maintenance corrections must govern every student HTTP visibility gate."""

import pytest

from campus_backend.notice_decisions.persistence.models import DecisionRow
from campus_backend.notice_decisions.persistence.repository import DecisionStore
from campus_backend.notice_decisions.validation import Replacement
from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore
from campus_backend.notices.service import list_notices
from campus_backend.profile.persistence.repository import SQLAlchemyProfileStore
from test_community_api import POSTS, POST_BODY, headers
from test_notice_api import seed_notice
from test_notice_read_api import write as mark_read
from test_notice_v2_api import BASE, follow, ids, setup
from test_source_visibility import COLLEGE, MATH_COLLEGE, OTHER, SCHOOL


@pytest.fixture(autouse=True)
def pin_rules_topic_backend(monkeypatch):
    # 这些断言验证人工受众纠错与读取可见性门禁，固定 rules 口径，不依赖本地 ONNX 模型包。
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')


def group(**changes):
    return dict(school_id='csu', college_ids=[], major_ids=[], grades=[],
                admission_years=[]) | changes


def automatic_notice(app, *, content='面向中南大学全体本科生。', source_id=SCHOOL,
                     title='本科生奖学金申请通知'):
    seed_notice(app, notice_id='n', source_id=source_id, title=title,
                content=content + '请同学们认真阅读通知正文，准备个人材料，核对个人信息，'
                '按时完成申请，后续审核结果将在学院网站公布。如有申请相关问题，请联系学生工作办公室。')
    with app.state.session_factory() as db:
        row = db.get(DecisionRow, ('n', 'v1'))
        assert row.corrected is False
        assert row.decision['admission'] == 'eligible', row.decision['reason']


def correct(app, **changes):
    # Module 7 currently hands off through this service/CLI, without an HTTP route.
    # Use its validation, version check and audit write instead of fabricating rows.
    store = DecisionStore(app.state.session_factory)
    current = store.current('n', now=app.state.clock())
    replacement = {key: current[key] for key in Replacement.model_fields}
    replacement.update(reason='维护者已核对当前通知的适用对象', **changes)
    receipt = store.correct(dict(notice_id='n', content_version='v1',
        expected_version=current['version'], replacement=replacement,
        reason='核对原文后修正适用对象'), actor='test-maintainer', now=app.state.clock())
    assert receipt['version'] > current['version']
    assert store.change(receipt['change_id'])['after']['audience'] == replacement['audience']
    with app.state.session_factory() as db:
        assert db.get(DecisionRow, ('n', 'v1')).corrected is True


def assert_hidden(client, auth, *, phase, follow_version=0):
    for path in ['/v1/me/notices', '/v1/me/follows',
                 *[BASE + '?view=' + view for view in ('subscribed', 'browse', 'following')]]:
        assert ids(client.get(path)) == [], path
    for path in ['/v1/me/notices/n', BASE + '/n']:
        assert client.get(path).status_code == 404, path
    assert follow(client, auth, 'n', version=follow_version).status_code == 404
    assert mark_read(client, auth, True, 'n').status_code == 404
    response = client.post(POSTS, headers=headers(auth, 'hidden-reference-' + phase),
                           json=POST_BODY | {'notice_id': 'n'})
    assert response.status_code == 404, response.text


@pytest.mark.parametrize('content', [
    '仅限数学与统计学院本科生申请。',
    '仅限大四本科生申请。',
], ids=['other-college-body', 'other-grade-body'])
@pytest.mark.parametrize('audience', [None, [group(college_ids=[COLLEGE], grades=[2])]],
                         ids=['unknown-audience', 'matching-audience'])
def test_manual_audience_overrides_automatic_body_restrictions(app, client, content, audience):
    automatic_notice(app, content=content)
    auth = setup(app, client)
    assert_hidden(client, auth, phase='automatic')

    correct(app, audience=audience)
    response = follow(client, auth, 'n')
    assert response.status_code == 200, response.text
    assert mark_read(client, auth, True, 'n').status_code == 200
    for path in ['/v1/me/notices', '/v1/me/follows',
                 *[BASE + '?view=' + view for view in ('subscribed', 'browse', 'following')]]:
        assert ids(client.get(path)) == ['n'], path
    for path in ['/v1/me/notices/n', BASE + '/n']:
        response = client.get(path)
        assert response.status_code == 200, response.text
    assert client.get(BASE + '/n').json()['read'] is True
    response = client.post(POSTS, headers=headers(auth, 'allowed-notice-reference'),
                           json=POST_BODY | {'notice_id': 'n'})
    assert response.status_code == 201, response.text
    assert response.json()['notice_id'] == 'n'

    # Existing internal v1 callers may omit DecisionStore: the stored row must
    # carry the same correction provenance as the current subscription context.
    with app.state.session_factory() as db:
        profile = SQLAlchemyProfileStore(db).get_profile(auth['user']['id'])
    legacy = list_notices(SQLAlchemyNoticeStore(app.state.session_factory), profile,
                          now=app.state.clock())
    assert [item['notice_id'] for item in legacy['items']] == ['n']

    correct(app, audience=[group(college_ids=[MATH_COLLEGE])])
    assert_hidden(client, auth, phase='corrected-mismatch', follow_version=1)


@pytest.mark.parametrize('changes', [
    {'audience': []},
    {'audience': None, 'admission': 'review', 'category': None},
    {'audience': None, 'admission': 'excluded', 'category': None},
], ids=['empty-audience', 'review', 'excluded'])
def test_manual_correction_preserves_empty_audience_and_admission_gates(app, client, changes):
    automatic_notice(app)
    auth = setup(app, client)
    assert follow(client, auth, 'n').status_code == 200
    assert mark_read(client, auth, True, 'n').status_code == 200
    correct(app, **changes)
    assert_hidden(client, auth, phase='restricted', follow_version=1)


@pytest.mark.parametrize('source_id,title', [
    (OTHER, '本科生奖学金申请通知'),
    (SCHOOL, '校园棋艺竞赛报名通知'),
], ids=['other-college-publication', 'unlisted-school-contest'])
def test_manual_audience_does_not_bypass_publication_scope(app, client, source_id, title):
    automatic_notice(app, source_id=source_id, title=title)
    auth = setup(app, client)
    correct(app, audience=[group(college_ids=[COLLEGE])])
    assert_hidden(client, auth, phase='publication')
