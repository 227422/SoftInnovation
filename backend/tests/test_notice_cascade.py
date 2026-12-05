import asyncio
import json
import socket
import time

import httpx
import pytest

from campus_backend.notice_decisions import decide, decide_many, local_onnx
from notice_decision_samples import NOW, document


ENV_NAMES = ('CSU_LLM_BASE_URL', 'CSU_LLM_API_KEY', 'CSU_LLM_MODEL',
             'CSU_LLM_TIMEOUT_SECONDS', 'CSU_LLM_BATCH_TIMEOUT_SECONDS')
UNCERTAIN = ('review', None, '本地模型置信度不足，待复核。', ['title'])
REAL_CLIENT = httpx.AsyncClient


def test_cascade_backend_accepts_missing_local_model_without_rule_admission(monkeypatch):
    monkeypatch.delenv('CAMPUS_NOTICE_ONNX_DIR', raising=False)
    value = decide(document('大学生数学建模竞赛报名', '面向全校本科生。'), backend='cascade')
    assert (value['admission'], value['category']) == ('review', None)


@pytest.fixture
def api(monkeypatch, tmp_path):
    from campus_backend.notice_decisions import cascade
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cascade, 'PROJECT_ENV', tmp_path / 'project.env')
    monkeypatch.setenv('CSU_LLM_BASE_URL', 'https://api.chat.csu.edu.cn/v1')
    monkeypatch.setenv('CSU_LLM_API_KEY', 'test-only-credential')
    monkeypatch.setenv('CSU_LLM_MODEL', 'test-only-model')
    monkeypatch.setattr(local_onnx, 'classify_batch', lambda payloads: [UNCERTAIN for _ in payloads])
    requests, clients = [], []

    def no_network(*args, **kwargs):
        raise AssertionError('external network is forbidden in cascade tests')

    monkeypatch.setattr(socket.socket, 'connect', no_network)
    monkeypatch.setattr(socket, 'create_connection', no_network)

    def install(handler):
        async def record(request):
            requests.append(request)
            result = handler(request)
            return await result if hasattr(result, '__await__') else result

        def client(**kwargs):
            clients.append(kwargs)
            return REAL_CLIENT(**kwargs, transport=httpx.MockTransport(record))

        monkeypatch.setattr(cascade.httpx, 'AsyncClient', client)

    install(lambda request: answer())
    return cascade, install, requests, clients


def answer(**changes):
    item = dict(index=0, label='daily', relation='student_action', reason='本科生可办理选课。',
                passage=0, quote='本科生') | changes
    return httpx.Response(200, json=dict(choices=[dict(index=0, finish_reason='stop',
        message=dict(role='assistant', content=json.dumps({'items': [item]}, ensure_ascii=False)))]))


def notice():
    return document('本科生选课安排', '请本科生登录选课系统。')


def test_only_normal_uncertainty_calls_api_and_preserves_order(api, monkeypatch):
    _, _, requests, _ = api
    direct = ('eligible', 'employment', '本地判定。', ['title'])
    unavailable = ('review', None, local_onnx.UNAVAILABLE, [])
    excluded = ('excluded', None, '本地排除。', ['title'])
    monkeypatch.setattr(local_onnx, 'classify_batch', lambda payloads: [direct, UNCERTAIN, unavailable, excluded])
    values = decide_many([notice()] * 4, backend='cascade', now=NOW)
    assert [(x['admission'], x['category']) for x in values] == [
        ('eligible', 'employment'), ('eligible', 'daily'), ('review', None), ('excluded', None)]
    assert len(requests) == 1
    assert values[1]['reason'].startswith('本科生可办理选课。')
    assert values[2]['reason'] == local_onnx.UNAVAILABLE


def test_confident_only_batch_does_not_even_construct_api_client(api, monkeypatch):
    _, _, requests, clients = api
    monkeypatch.setattr(local_onnx, 'classify_batch',
                        lambda payloads: [('excluded', None, '排除。', ['title']) for _ in payloads])
    assert decide(notice(), backend='cascade')['admission'] == 'excluded'
    assert requests == clients == []


def test_unrecognized_local_review_reason_is_not_an_api_trigger(api, monkeypatch):
    _, _, requests, clients = api
    monkeypatch.setattr(local_onnx, 'classify_batch',
                        lambda payloads: [('review', None, '其他本地故障。', []) for _ in payloads])
    assert decide(notice(), backend='cascade')['admission'] == 'review'
    assert requests == clients == []


@pytest.mark.parametrize('status', ['failed', 'skipped'])
def test_failed_outer_status_cannot_reach_models_or_api(api, monkeypatch, status):
    _, _, requests, _ = api
    def unexpected(payloads):
        raise AssertionError('unreadable document reached local model')
    monkeypatch.setattr(local_onnx, 'classify_batch', unexpected)
    assert decide(notice() | {'status': status}, backend='cascade')['admission'] == 'review'
    assert requests == []


def test_title_only_discards_stale_body_for_api_and_assembly(api):
    _, _, requests, _ = api
    doc = document('本科生选课安排', '面向全校本科生，现长期接受报名。') | {'status': 'title_only'}
    value = decide(doc, backend='cascade', now=NOW)
    assert (value['category'], value['audience'], value['open_state']) == ('daily', None, 'unknown')
    assert '现长期接受报名' not in requests[0].content.decode()
    generic = doc | {'payload': doc['payload'] | {'title': '公告'}}
    assert decide(generic, backend='cascade')['admission'] == 'review'
    assert len(requests) == 1


@pytest.mark.parametrize('fields', [
    {'title': 12}, {'segments': None}, {'content': {}},
    {'title': '通知', 'content': '\ufffd', 'segments': []},
])
def test_unreadable_payload_never_reaches_fallback(api, fields):
    _, _, requests, _ = api
    doc = notice()
    value = decide(doc | {'payload': doc['payload'] | fields}, backend='cascade')
    assert value['admission'] == 'review'
    assert requests == []


@pytest.mark.parametrize('name,value', [
    ('CSU_LLM_API_KEY', ''), ('CSU_LLM_MODEL', ''), ('CSU_LLM_BASE_URL', ''),
    ('CSU_LLM_TIMEOUT_SECONDS', 'nan'), ('CSU_LLM_TIMEOUT_SECONDS', 'inf'),
    ('CSU_LLM_TIMEOUT_SECONDS', '0'), ('CSU_LLM_TIMEOUT_SECONDS', '-1'),
    ('CSU_LLM_TIMEOUT_SECONDS', '301'), ('CSU_LLM_BATCH_TIMEOUT_SECONDS', '601'),
    ('CSU_LLM_BATCH_TIMEOUT_SECONDS', 'invalid'), ('CSU_LLM_BATCH_TIMEOUT_SECONDS', '0'),
    ('CSU_LLM_BASE_URL', 'https://name:password@example.test/v1'),
    ('CSU_LLM_BASE_URL', 'https://example.test/v1?key=secret'),
    ('CSU_LLM_BASE_URL', 'file:///tmp/server'), ('CSU_LLM_API_KEY', 'key\nInjected: header'),
])
def test_invalid_or_missing_configuration_fails_closed(api, monkeypatch, name, value):
    _, _, requests, _ = api
    monkeypatch.setenv(name, value)
    result = decide(notice(), backend='cascade')
    assert (result['admission'], result['category']) == ('review', None)
    assert requests == []


@pytest.mark.parametrize('status', [301, 403, 429, 500])
def test_http_error_has_no_retry_redirect_or_secret_output(api, status, caplog, capsys):
    _, install, requests, _ = api
    install(lambda request: httpx.Response(status, headers={'location': 'https://elsewhere.test'},
        text='test-only-credential secret raw response'))
    value = decide(notice(), backend='cascade')
    assert value['admission'] == 'review' and len(requests) == 1
    output = json.dumps(value) + caplog.text + str(capsys.readouterr())
    assert 'test-only-credential' not in output and 'secret raw response' not in output


@pytest.mark.parametrize('error', [httpx.ConnectError, httpx.ReadTimeout, ValueError])
def test_transport_and_request_errors_are_sanitized(api, error, caplog, capsys):
    _, install, requests, _ = api
    def fail(request):
        raise error('test-only-credential secret exception')
    install(fail)
    value = decide(notice(), backend='cascade')
    assert value['admission'] == 'review' and len(requests) == 1
    output = json.dumps(value) + caplog.text + str(capsys.readouterr())
    assert 'test-only-credential' not in output and 'secret exception' not in output


@pytest.mark.parametrize('changes', [
    {'label': 'research'}, {'label': []}, {'relation': 'weak_or_staff'}, {'passage': True},
    {'index': True}, {'index': 1}, {'passage': 99}, {'quote': '虚构引文'}, {'quote': '本'},
    {'quote': '本科生选课安排之外的更多虚构文本'}, {'quote': None}, {'reason': ''},
    {'reason': ['wrong type']}, {'reason': 'test-only-credential'}, {'extra': 'field'},
])
def test_bad_semantics_or_ungrounded_evidence_keeps_review(api, changes):
    _, install, _, _ = api
    install(lambda request: answer(**changes))
    value = decide(notice(), backend='cascade')
    assert (value['admission'], value['category']) == ('review', None)


@pytest.mark.parametrize('body', [
    b'not json', b'[]', b'{"choices": []}', b'{"choices": [null]}',
    b'{"choices": [], "choices": []}', b'{"choices": NaN}',
])
def test_invalid_outer_json_keeps_review(api, body):
    _, install, _, _ = api
    install(lambda request: httpx.Response(200, content=body))
    assert decide(notice(), backend='cascade')['admission'] == 'review'


@pytest.mark.parametrize('content', [
    'not json', '[]', '{}', '{"items": []}', '{"items": [null]}',
    '{"items": [], "items": []}', '{"items": NaN}',
])
def test_invalid_inner_json_keeps_review(api, content):
    _, install, _, _ = api
    install(lambda request: httpx.Response(200, json={'choices': [dict(index=0, finish_reason='stop',
        message=dict(role='assistant', content=content))]}))
    assert decide(notice(), backend='cascade')['admission'] == 'review'


@pytest.mark.parametrize('changes', [
    {'index': True}, {'index': 1}, {'finish_reason': 'length'}, {'finish_reason': 'tool_calls'},
    {'message': {'role': 'tool', 'content': '{}'}},
    {'message': {'role': 'assistant', 'content': {}, 'refusal': None}},
    {'message': {'role': 'assistant', 'content': '{}', 'refusal': 'refused'}},
])
def test_incomplete_or_nonassistant_choice_keeps_review(api, changes):
    _, install, requests, _ = api
    outer = answer().json()
    outer['choices'][0].update(changes)
    install(lambda request: httpx.Response(200, json=outer))
    assert decide(notice(), backend='cascade')['admission'] == 'review'
    assert len(requests) == 1


@pytest.mark.parametrize('label,relation,want', [
    ('competition', 'student_result', ('eligible', 'competition')),
    ('further_study', 'student_guidance', ('eligible', 'further_study')),
    ('employment', 'student_action', ('eligible', 'employment')),
    ('daily', 'student_obligation', ('eligible', 'daily')),
    ('excluded', 'weak_or_staff', ('excluded', None)),
    ('review', 'insufficient', ('review', None)),
])
def test_all_supported_labels_preserve_admission_contract(api, label, relation, want):
    _, install, _, _ = api
    install(lambda request: answer(label=label, relation=relation))
    value = decide(notice(), backend='cascade')
    assert (value['admission'], value['category']) == want


def test_quote_must_be_contiguous_in_the_supplied_passage(api):
    _, install, _, _ = api
    install(lambda request: answer(quote='本科生'))
    doc = document('本 科 生选课安排', '')
    assert decide(doc, backend='cascade')['admission'] == 'review'


def test_body_without_traceable_location_cannot_supply_evidence(api):
    _, install, _, _ = api
    install(lambda request: answer(passage=1))
    doc = document('通知', '本科生可申请。', segments=[])
    assert decide(doc, backend='cascade')['admission'] == 'review'


def test_masked_contacts_cannot_supply_evidence(api):
    _, install, _, _ = api
    install(lambda request: answer(quote='已隐去', passage=1))
    doc = document('本科生选课安排', '请联系private@example.test。')
    assert decide(doc, backend='cascade')['admission'] == 'review'


def test_input_contains_only_bounded_masked_public_excerpts(api):
    _, _, requests, clients = api
    doc = document('本科生选课安排', '请联系 private@example.test 或 13812345678。' + '公开正文' * 4000,
                   source_url='https://public.example.test/?private_token=not-for-model',
                   user_profile={'name': 'PRIVATE_PROFILE'}, cookie='PRIVATE_COOKIE',
                   assets=[{'url': 'PRIVATE_ASSET'}], labels=['PRIVATE_LABEL'])
    assert decide(doc, backend='cascade')['category'] == 'daily'
    request = requests[0]
    text = request.content.decode()
    for private in ('private@example.test', '13812345678', 'not-for-model', 'PRIVATE_PROFILE',
                    'PRIVATE_COOKIE', 'PRIVATE_ASSET', 'PRIVATE_LABEL', 'test-only-credential'):
        assert private not in text
    assert len(request.content) < 65536
    assert str(request.url) == 'https://api.chat.csu.edu.cn/v1/chat/completions'
    assert request.headers['authorization'] == 'Bearer test-only-credential'
    assert clients[0]['follow_redirects'] is False and clients[0]['trust_env'] is False
    assert request.extensions['timeout']['connect'] <= 2
    assert 8 < request.extensions['timeout']['read'] <= 30


def test_request_uses_basic_chat_completions_with_explicit_json_contract(api):
    _, _, requests, _ = api
    assert decide(notice(), backend='cascade')['category'] == 'daily'
    payload = json.loads(requests[0].content)
    assert set(payload) == {'model', 'messages', 'max_tokens', 'stream'}
    assert payload['stream'] is False
    instruction = payload['messages'][0]
    assert instruction['role'] == 'system' and 'JSON' in instruction['content']
    assert all(field in instruction['content'] for field in ('label', 'relation', 'passage', 'quote'))


def test_dotenv_fills_only_missing_whitelisted_names_without_executing(api, monkeypatch, tmp_path):
    cascade, _, requests, _ = api
    marker = tmp_path / 'must-not-exist'
    cascade.PROJECT_ENV.write_text('\n'.join([
        'CSU_LLM_BASE_URL="https://ignored.example.test/v1"',
        'export CSU_LLM_MODEL=\'literal $(touch ' + str(marker) + ') model\'',
        'CSU_LLM_API_KEY=from-file-placeholder', 'UNRELATED_SECRET=must-not-read-or-export',
        'CSU_LLM_TIMEOUT_SECONDS="45" # comment',
    ]))
    monkeypatch.delenv('CSU_LLM_MODEL')
    monkeypatch.chdir(tmp_path)
    (tmp_path / '.env').write_text('CSU_LLM_MODEL=wrong-cwd-model')
    assert decide(notice(), backend='cascade')['category'] == 'daily'
    request = requests[0]
    assert json.loads(request.content)['model'] == f'literal $(touch {marker}) model'
    assert request.headers['authorization'] == 'Bearer test-only-credential'
    assert request.extensions['timeout']['read'] > 30
    assert 'ignored' not in str(request.url) and not marker.exists()
    import os
    assert 'UNRELATED_SECRET' not in os.environ and 'CSU_LLM_MODEL' not in os.environ


def test_one_failed_item_does_not_discard_other_api_successes(api):
    _, install, requests, _ = api
    def response(request):
        if len(requests) == 2:
            return httpx.Response(403)
        return answer()
    install(response)
    results = decide_many([notice()] * 3, backend='cascade')
    assert [d['admission'] for d in results] == ['eligible', 'review', 'eligible']


def test_batch_deadline_includes_queue_and_retains_completed_items(api, monkeypatch):
    _, install, requests, _ = api
    monkeypatch.setenv('CSU_LLM_TIMEOUT_SECONDS', '2')
    monkeypatch.setenv('CSU_LLM_BATCH_TIMEOUT_SECONDS', '.08')
    active = peak = cancelled = 0
    async def response(request):
        nonlocal active, peak, cancelled
        active += 1
        peak = max(peak, active)
        try:
            if len(requests) == 1:
                return answer()
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled += 1
            raise
        finally:
            active -= 1
    install(response)
    started = time.monotonic()
    values = decide_many([notice()] * 9, backend='cascade')
    assert time.monotonic() - started < .6
    assert [v['admission'] for v in values] == ['eligible'] + ['review'] * 8
    assert peak <= 4 and active == 0 and cancelled == 4
    assert len(requests) == 5


def test_streamed_body_is_bounded_by_elapsed_item_deadline(api, monkeypatch):
    _, install, _, _ = api
    monkeypatch.setenv('CSU_LLM_TIMEOUT_SECONDS', '.04')
    monkeypatch.setenv('CSU_LLM_BATCH_TIMEOUT_SECONDS', '1')
    closed = []
    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{'
            await asyncio.sleep(10)
            yield b'}'
        async def aclose(self):
            closed.append(True)
    install(lambda request: httpx.Response(200, stream=SlowBody()))
    start = time.monotonic()
    assert decide(notice(), backend='cascade')['admission'] == 'review'
    assert time.monotonic() - start < .5 and closed == [True]


def test_oversized_response_stops_reading_early(api):
    _, install, _, _ = api
    chunks = []
    class LargeBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            for number in range(200):
                chunks.append(number)
                yield b'x' * 4096
    install(lambda request: httpx.Response(200, stream=LargeBody()))
    assert decide(notice(), backend='cascade')['admission'] == 'review'
    assert len(chunks) < 20


def test_sync_entry_also_works_inside_an_existing_event_loop(api):
    async def call():
        return decide(notice(), backend='cascade')
    assert asyncio.run(call())['category'] == 'daily'


def test_cascade_cli_emits_unchanged_decision_contract(api, tmp_path, capsys):
    from campus_backend.notice_decisions.__main__ import main
    path = tmp_path / 'document.json'
    path.write_text(json.dumps(notice()))
    main(['classify', str(path), '--backend', 'cascade', '--at', NOW.isoformat()])
    value = json.loads(capsys.readouterr().out)
    assert (value['admission'], value['category'], value['version']) == ('eligible', 'daily', 1)


def test_persisted_cascade_title_only_snapshot_does_not_reinfer_on_read(api, app, monkeypatch):
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from notice_decision_samples import publish
    _, _, requests, _ = api
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'cascade')
    doc = document('本科生选课安排', '面向全校本科生，现长期接受报名。') | {'status': 'title_only'}
    publish(app, doc)
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')
    value = DecisionStore(app.state.session_factory).current('n1', now=NOW)
    assert (value['category'], value['audience'], value['open_state']) == ('daily', None, 'unknown')
    assert len(requests) == 1
