import json
from datetime import datetime

import httpx
import pytest

from campus_backend.notice_decisions import cascade


NOW = datetime.fromisoformat('2026-12-08T10:00:00+08:00')
FINAL = '决赛于2026年12月23日15:30举行'


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch, tmp_path):
    monkeypatch.setattr(cascade, 'PROJECT_ENV', tmp_path / 'absent.env')
    for name in cascade.ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('CSU_LLM_BASE_URL', 'https://api.chat.csu.edu.cn/v1')
    monkeypatch.setenv('CSU_LLM_API_KEY', 'test-credential')
    monkeypatch.setenv('CSU_LLM_MODEL', 'test-model')


def article(title='2026年全国大学生数学建模竞赛赛程', content=FINAL):
    return dict(title=title, content=content, published_at='2026-12-01',
                body_status='complete', source_url='https://example.edu/notice')


def decision(contest_id='C01', **changes):
    return dict(notice_id='notice-1', admission='eligible', category='competition',
                contest_id=contest_id) | changes


def node(quote=FINAL, end='2026-12-23T15:30:00+08:00', **changes):
    return dict(stage='决赛', stage_type='final', start_at=None, end_at=end,
                precision='minute', passage_index=1, verbatim_quote=quote) | changes


def response(content):
    return httpx.Response(200, json={'choices': [dict(index=0, finish_reason='stop',
        message=dict(role='assistant', content=content))]})


def run(payload, dec, nodes=(), *, ids=(), handler=None):
    from campus_backend.schedule.extractor import extract_schedule
    handler = handler or (lambda req: response(json.dumps({'nodes': list(nodes)}, ensure_ascii=False)))
    return extract_schedule(payload, dec, official_ids=ids, now=NOW, transport=httpx.MockTransport(handler))


def forbidden(req):
    pytest.fail('ineligible notice reached external transport')


@pytest.mark.parametrize('changes', [dict(admission='excluded'), dict(admission='review'),
                                      dict(category='daily'), dict(contest_id='N05')])
def test_decision_gate(changes):
    assert run(article(), decision() | changes, handler=forbidden) == []


@pytest.mark.parametrize('title,body', [('赛程获奖名单公示', FINAL), ('全国大学生数学建模竞赛', '欢迎参赛')])
def test_trigger_keywords_and_followup_filter(title, body):
    assert run(article(title, body), decision(), ids=['C01'], handler=forbidden) == []


def test_multiple_stages_retain_independent_source_evidence():
    prelim = '初赛于十二月十五日举行'
    rows = run(article(content=prelim + '。' + FINAL), decision(), [
        node(prelim, '2026-12-15', stage='初赛', stage_type='preliminary', precision='date'), node()])
    assert len(rows) == 1
    group = rows[0]
    assert (group['contest_id'], group['track_key'], group['data_source']) == ('C01', 'default', 'live_llm')
    first, second = group['nodes']
    assert (first['stage'], first['precision'], first['evidence_quote']) == ('初赛', 'date', prelim)
    assert (second['source_notice_id'], second['source_origin'], second['priority_rank']) == ('notice-1', 'campus_official', 30)
    assert second['end_at'] == '2026-12-23T15:30:00+08:00'


@pytest.mark.parametrize('group_title,names,expected,ids', [
    ('服创大赛', ('A类', 'B类'), ('C10', 'C11'), ('C10', 'C11')),
    ('中国大学生服务外包创新创业大赛', ('企业命题类', '创业实践类'), ('C10', 'C11'), ()),
    ('全国大学生信息安全竞赛', ('作品赛', '创新实践能力赛'), ('A11', 'A12'), ()),
    ('软件创新大赛', ('中南大学校赛', '全国赛'), ('A08', 'A09'), ('A08', 'A09')),
    ('中南大学软件创新大赛与全国大学生软件创新大赛', ('校赛', '国赛'), ('A08', 'A09'), ()),
])
def test_null_decision_splits_joint_notice_by_quoted_track(group_title, names, expected, ids):
    quotes = [names[0] + '初赛于2026年12月21日举行', names[1] + '初赛于2026年12月23日举行']
    nodes = [node(q, f'2026-12-{d}', precision='date', stage='初赛', stage_type='preliminary')
             for q, d in zip(quotes, (21, 23))]
    rows = run(article('2026年' + group_title + '赛程', '；'.join(quotes)), decision(None), nodes, ids=ids)
    assert [(r['contest_id'], r['nodes'][0]['evidence_quote']) for r in rows] == list(zip(expected, quotes))
    assert all(r['nodes'][0]['priority_rank'] == (20 if ids else 30) for r in rows)


def test_shared_source_and_joint_headline_do_not_attribute_unscoped_node():
    assert run(article('服创大赛 A类、B类赛程'), decision(None), [node()], ids=['C10', 'C11']) == []


@pytest.mark.parametrize('contest,title,markers', [
    ('C15', '全国大学生智能汽车竞赛', ('室内', '室外')),
    ('AS07', '中国高校计算机大赛', ('移动应用', '网络技术')),
    ('N09', '物联网设计竞赛', ('校内物联网创意赛', '全国物联网设计竞赛')),
    ('A16', 'CCF-CSP认证', ('第39次', '第四十次')),
])
def test_distinct_tracks_and_csp_sessions_survive_one_notice(contest, title, markers):
    quotes = [marker + FINAL for marker in markers]
    rows = run(article('2026年' + title + '赛程', '。'.join(quotes)), decision(contest),
               [node(q) for q in quotes], ids=[contest])
    assert len({r['track_key'] for r in rows}) == 2
    if contest == 'A16':
        assert {r['edition_key'] for r in rows} == {'第39次', '第40次'}


@pytest.mark.parametrize('change', [
    {'verbatim_quote': '决赛定于2026年12月23日15:30举行'}, {'passage_index': True},
    {'end_at': '2026-12-30T15:30:00+08:00'}, {'end_at': '2027-12-23T15:30:00+08:00'},
    {'end_at': '2026-12-23T15:31:00+08:00'}, {'end_at': '2026-02-30T15:30:00+08:00'},
    {'end_at': '2026-12-23T15:30:59+08:00'}, {'precision': 'date'}, {'stage_type': 'registration'},
    {'stage': '决赛\x01'}, {'stage': 'test-credential'}, {'stage_type': 'unknown'},
    {'stage': '航模决赛'}, {'start_at': '2026-12-23T15:32:00+08:00'},
])
def test_model_cannot_invent_dates_clocks_labels_or_evidence(change):
    assert run(article(), decision(), [node() | change]) == []


@pytest.mark.parametrize('body', ['另行公布决赛时间', '决赛在2029年12月23日15:30举行',
                                  '上届' + FINAL, '决赛于12月23日举行'])
def test_ungrounded_out_of_range_and_historical_dates(body):
    assert run(article(content=body), decision(), [node(body, end='2029-12-23T15:30:00+08:00' if '2029' in body else '2026-12-23T15:30:00+08:00')]) == []


def test_reversed_interval_rejected_even_when_both_endpoints_appear():
    quote = '决赛于2026年12月21日15:30至2026年12月23日15:30举行'
    assert run(article(content=quote), decision(), [node(quote, '2026-12-21T15:30:00+08:00',
               start_at='2026-12-23T15:30:00+08:00')]) == []


@pytest.mark.parametrize('failure', ['missing-config', 'wrong-host', 'timeout', 'non-200',
                                     'duplicate-key', 'tool-call', 'too-large', 'compressed'])
def test_service_failures_use_single_regex_deadline(failure, monkeypatch):
    if failure == 'missing-config':
        monkeypatch.delenv('CSU_LLM_API_KEY')
    if failure == 'wrong-host':
        monkeypatch.setenv('CSU_LLM_BASE_URL', 'https://example.org/v1')
    quote = '学生报名截止2026年12月15日17:00'
    def handler(req):
        if failure in ('wrong-host', 'missing-config'):
            forbidden(req)
        if failure == 'timeout':
            raise httpx.ReadTimeout('timeout')
        if failure == 'non-200':
            return httpx.Response(503)
        if failure == 'duplicate-key':
            return response('{"nodes":[], "nodes":' + json.dumps([node()]) + '}')
        if failure == 'too-large':
            return httpx.Response(200, content=b' ' * 65537)
        if failure == 'compressed':
            return httpx.Response(200, headers={'content-encoding': 'br'}, stream=httpx.ByteStream(b'abc'))
        return httpx.Response(200, json={'choices': [dict(index=0, finish_reason='stop',
            message=dict(role='assistant', content=json.dumps({'nodes': [node()]}), tool_calls=[{}]))]})
    rows = run(article(content=FINAL + '。' + quote), decision(), handler=handler)
    assert len(rows) == 1 and rows[0]['data_source'] == 'live_regex'
    (only,) = rows[0]['nodes']
    assert (only['end_at'], only['priority_rank'], only['evidence_quote']) == ('2026-12-15T17:00:00+08:00', 10, quote)


@pytest.mark.parametrize('title,body', [
    ('往届全国大学生数学建模竞赛赛程', FINAL),
    ('2026年全国大学生数学建模竞赛赛程', '美国大学生数学建模竞赛' + FINAL),
    ('2026年CCPC中国大学生程序设计竞赛赛程', FINAL),
])
def test_bound_source_cannot_supply_another_contests_or_archives_dates(title, body):
    assert run(article(title, body), decision(None), [node()], ids=['C01']) == []


def test_publication_cannot_launder_a_different_year_or_stage_in_same_sentence():
    quote = '初赛于2026年12月20日举行、决赛于2026年12月23日举行'
    assert run(article(content=quote), decision(), [node(quote, '2026-12-20', precision='date')]) == []


def test_cannot_shorten_quote_to_hide_explicit_year():
    quote = '决赛时间为12月23日15:30'
    # The displayed day number also appears as the tail of a fully dated source.
    content = '决赛时间为2027年12月23日15:30'
    assert run(article(content=content), decision(), [node(quote)]) == []


@pytest.mark.parametrize('title,ids,expected', [
    ('第39次 CCF-CSP认证报名', ('A16',), 'A16'),
    ('全国大学生信息安全竞赛创新实践能力赛报名', ('A11', 'A12'), 'A12'),
    ('全国大学生软件创新大赛报名', ('A09',), 'A09'),
    ('服创大赛B类校赛选拔报名', ('C10', 'C11'), 'C11'),
])
def test_source_bound_regex_identity_matches_specific_headline(title, ids, expected, monkeypatch):
    monkeypatch.delenv('CSU_LLM_API_KEY')
    quote = '学生报名截止2026年12月15日17:00'
    (row,) = run(article(title, quote), decision(None), ids=ids, handler=forbidden)
    assert (row['contest_id'], row['nodes'][0]['evidence_quote']) == (expected, quote)


def test_single_notice_request_omits_contact_and_validates_output_size():
    requests = []
    def handler(request):
        requests.append(request)
        return response(json.dumps({'nodes': [node()]}))
    rows = run(article(content='联系师生 test@example.com。' + FINAL), decision(), handler=handler)
    assert rows and len(requests) == 1
    request = requests[0]
    assert request.method == 'POST' and request.url.host == 'api.chat.csu.edu.cn'
    assert b'test@example.com' not in request.content and b'test-credential' not in request.content


def test_official_binding_with_no_event_in_text_is_only_a_candidate():
    assert run(article('其他活动报名时间安排'), decision(None), [node()], ids=['C01']) == []


def test_adjacent_printed_track_headings_disambiguate_separate_deadlines():
    first = '初赛于2026年12月10日举行'
    second = '初赛于2026年12月11日举行'
    body = 'A类赛道：\n' + first + '\nB类赛道：\n' + second
    rows = run(article('服创大赛赛程', body), decision(None), [
        node(first, '2026-12-10', stage='初赛', stage_type='preliminary', precision='date'),
        node(second, '2026-12-11', stage='初赛', stage_type='preliminary', precision='date')],
        ids=['C10', 'C11'])
    assert [(r['contest_id'], r['nodes'][0]['end_at'][:10]) for r in rows] == [
        ('C10', '2026-12-10'), ('C11', '2026-12-11')]


def test_printed_deadline_action_wins_over_competition_phase_name():
    quote = '决赛报名截止2026年12月23日15:30'
    (row,) = run(article(content=quote), decision(), [node(quote)])
    assert row['nodes'][0]['stage_type'] == 'registration'


@pytest.mark.parametrize('extra', ['test-credential', '\x00'])
def test_outer_response_metadata_with_secret_or_control_chars_is_rejected(extra):
    def handler(req):
        obj = response(json.dumps({'nodes': [node()]})).json()
        return httpx.Response(200, json=obj | {'id': extra})
    assert run(article(), decision(), handler=handler) == []


JOINT_TITLE = '关于举办第十六届中南大学大学生软件创新大赛暨第二十届全国大学生软件创新大赛选拔赛的通知'


def test_joint_software_contest_editions_follow_the_named_subject():
    proofs = ('校赛初赛于2026年12月20日举行', '国赛初赛于2026年12月23日举行')
    rows = run(article(JOINT_TITLE, '。'.join(proofs)), decision(None),
               [node(quote, f'2026-12-{day}', stage='初赛', stage_type='preliminary', precision='date')
                for quote, day in zip(proofs, (20, 23))])
    assert [(r['contest_id'], r['edition_key']) for r in rows] == [('A08', '第16届'), ('A09', '第20届')]


@pytest.mark.parametrize('title,cid', [(JOINT_TITLE, None), ('中南大学第十六届软件创新大赛报名通知', 'A08')])
def test_regex_campus_deadline_uses_its_own_printed_edition(title, cid):
    (group,) = run(article(title, '校赛学生报名截止2026年12月23日17:00' if cid is None else
                           '学生报名截止2026年12月23日17:00'), decision(cid))
    assert (group['contest_id'], group['edition_key'], group['data_source']) == ('A08', '第16届', 'live_regex')


def test_class_letter_is_not_a_contest_identity_on_shared_sites():
    quote = 'A类初赛于2026年12月23日举行'
    assert run(article('关于志愿者服务能力评比的赛程', quote), decision(None),
               [node(quote, '2026-12-23', precision='date', stage='初赛', stage_type='preliminary')],
               ids=['C10', 'C11']) == []


def test_stage_interval_must_connect_its_own_dates():
    first = '初赛于2026年12月20日举行'
    final = '决赛于2026年12月23日举行'
    both = first + '、' + final
    rows = run(article(content=both), decision(), [
        node(both, '2026-12-23', start_at='2026-12-20', precision='date'),
        node(first, '2026-12-20', stage='初赛', stage_type='preliminary', precision='date'),
        node(final, '2026-12-23', precision='date')])
    assert [(n['stage_type'], n['start_at'], n['end_at'][:10]) for n in rows[0]['nodes']] == [
        ('preliminary', None, '2026-12-20'), ('final', None, '2026-12-23')]


def test_department_reporting_deadline_is_not_a_student_action():
    dept = '各学院汇总提交截止2026年12月23日17:00'
    student = '参赛学生报名截止2026年12月20日17:00'
    rows = run(article(content=dept + '。' + student), decision(), [
        node(dept, '2026-12-23T17:00', stage='提交', stage_type='registration'),
        node(student, '2026-12-20T17:00', stage='报名', stage_type='registration')])
    assert [(n['stage'], n['evidence_quote']) for n in rows[0]['nodes']] == [('报名', student)]


def test_csp_fixture_preserves_exam_and_registration_ranges():
    from pathlib import Path
    from bs4 import BeautifulSoup
    doc = BeautifulSoup((Path(__file__).parent / 'fixtures/contest_official/csp-notice.html')
                        .read_text(encoding='utf-8'), 'html.parser')
    paragraphs = [p.get_text(strip=True) for p in doc.select('.fulong_news_content p')]
    exam = next(p for p in paragraphs if p.startswith('考试时间'))
    registration = next(p for p in paragraphs if p.startswith('报名时间'))
    payload = article(doc.h1.get_text(strip=True), '\n'.join(paragraphs))
    payload['published_at'] = doc.time.get_text(strip=True)
    (group,) = run(payload, decision('A16'), [
        node(exam, '2026-12-13T17:30', start_at='2026-12-13T13:30', stage='考试', stage_type='exam'),
        node(registration, '2026-12-06T23:59', start_at='2026-11-16T09:00', stage='报名', stage_type='registration')
    ], ids=['A16'])
    assert group['edition_key'] == '第44次'
    assert [(n['stage_type'], n['start_at'], n['end_at']) for n in group['nodes']] == [
        ('exam', '2026-12-13T13:30:00+08:00', '2026-12-13T17:30:00+08:00'),
        ('registration', '2026-11-16T09:00:00+08:00', '2026-12-06T23:59:00+08:00')]


def test_regex_date_only_deadline_keeps_printed_precision(monkeypatch):
    monkeypatch.delenv('CSU_LLM_API_KEY')
    quote = '学生报名截止2026年12月15日'
    (group,) = run(article(content=quote), decision(), handler=forbidden)
    (row,) = group['nodes']
    assert (group['data_source'], row['precision'], row['end_at'], row['evidence_quote']) == (
        'live_regex', 'date', '2026-12-15T23:59:59+08:00', quote)


@pytest.mark.parametrize('conflict', ['报名已取消', '报名截止时间另行通知', '学生报名截止2026年12月16日'])
def test_regex_date_only_defers_if_superseded_or_ambiguous(conflict):
    assert run(article(content='学生报名截止2026年12月15日。' + conflict), decision()) == []


def test_two_dates_without_range_delimiter_stay_separate():
    quote = '初赛于2026年12月20日举行并于2026年12月23日进行决赛'
    assert run(article(content=quote), decision(),
               [node(quote, '2026-12-23', start_at='2026-12-20', precision='date')]) == []


def test_unambiguous_final_interval_accepts_printed_date_range():
    quote = '决赛时间为2026年12月20日至2026年12月23日'
    (group,) = run(article(content=quote), decision(),
                   [node(quote, '2026-12-23', start_at='2026-12-20', precision='date')])
    assert [(n['start_at'], n['end_at']) for n in group['nodes']] == [
        ('2026-12-20T00:00:00+08:00', '2026-12-23T23:59:59+08:00')]


def test_node_with_conflicting_edition_numbers_is_not_rescued_by_headline():
    quote = '第16届与第17届决赛于2026年12月23日举行'
    assert run(article('第16届全国大学生数学建模竞赛赛程', quote), decision(),
               [node(quote, '2026-12-23', precision='date')]) == []
