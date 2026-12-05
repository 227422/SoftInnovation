"""Opt-in engineering replay using a real CPU INT8 package and a mocked HTTP boundary."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket

import httpx
import pytest

from campus_backend.core.artifacts import make_artifact
from campus_backend.notice_decisions import decide_many, local_onnx
from campus_backend.notice_decisions.bert_evaluation import DEFAULT_MANIFEST, load_rows


def _document(row, now):
    title, body = row['title'], row['body']
    segments = [dict(text=body, location='corpus:body', method='html_text', asset_id=None, page=None)] if body else []
    payload = dict(title=title, content=body, segments=segments, assets=[], source_url=row.get('url'),
                   school_id='csu' if row.get('school') == '中南大学' else None,
                   body_status='complete' if body else 'title_only')
    version = hashlib.sha256(json.dumps([title, body], ensure_ascii=False).encode()).hexdigest()
    return make_artifact('document', row['id'], version, payload, now=now)


def test_real_int8_cascade_routes_direct_and_uncertain_notices(monkeypatch, app, client):
    configured = os.environ.get('CAMPUS_TEST_ONNX_PACKAGE')
    if not configured:
        pytest.skip('Set CAMPUS_TEST_ONNX_PACKAGE to opt into real INT8 CPU replay')
    package = Path(configured).resolve(strict=True)
    monkeypatch.setenv('CAMPUS_NOTICE_ONNX_DIR', str(package))
    monkeypatch.setenv('CAMPUS_NOTICE_ONNX_POLICY', 'coverage')
    # Supply all five names so the cascade never opens the actual project .env.
    for name, value in {
        'CSU_LLM_BASE_URL': 'https://api.chat.csu.edu.cn/v1',
        'CSU_LLM_API_KEY': 'package-test-placeholder',
        'CSU_LLM_MODEL': 'package-test-model',
        'CSU_LLM_TIMEOUT_SECONDS': '30',
        'CSU_LLM_BATCH_TIMEOUT_SECONDS': '60',
    }.items():
        monkeypatch.setenv(name, value)

    def forbidden_network(*args, **kwargs):
        raise AssertionError('Only MockTransport is allowed during package integration tests')

    monkeypatch.setattr(socket.socket, 'connect', forbidden_network)
    monkeypatch.setattr(socket, 'create_connection', forbidden_network)

    now = datetime.fromisoformat('2026-12-04T00:00:00+08:00')
    selected = {}
    scanned = 0
    # This validates the existing frozen split and only returns its 101
    # calibration rows. No threshold fitting or validation/holdout inference.
    rows = load_rows(DEFAULT_MANIFEST, 'calibration')
    assert len(rows) == 101
    for row in rows:
        doc = _document(row, now)
        value = decide_many([doc], now=now, backend='local_onnx')[0]
        scanned += 1
        assert value['reason'] != local_onnx.UNAVAILABLE, 'The opted-in real package must load successfully'
        if value['admission'] == 'eligible' and 'direct' not in selected:
            selected['direct'] = row, doc, value
        elif (value['admission'] == 'review' and value['reason'] == '本地模型置信度不足，待复核。'
              and row['label'] != 'excluded' and 'uncertain' not in selected):
            selected['uncertain'] = row, doc, value
        if len(selected) == 2:
            break
    assert set(selected) == {'direct', 'uncertain'}, (
        'Coverage policy must expose a direct and an uncertain positive calibration example; '
        'do not change thresholds to make this integration test pass')

    paths = [package / name for name in ('manifest.json', local_onnx.MODEL_FILE, 'tokenizer.json')]
    stats = [path.stat() for path in paths]
    session, _, manifest = local_onnx._load(package, tuple((s.st_ino, s.st_size, s.st_mtime_ns) for s in stats))
    assert session.get_providers() == ['CPUExecutionProvider']
    assert manifest['split_manifest_sha256'] == local_onnx.digest(DEFAULT_MANIFEST)
    direct_row, direct_doc, direct_value = selected['direct']
    uncertain_row, uncertain_doc, _ = selected['uncertain']

    requests = []
    status = 200
    original_client = httpx.AsyncClient

    def response(request):
        payload = json.loads(request.content)
        article = json.loads(payload['messages'][1]['content'])[0]
        requests.append(article)
        assert article['原文'][0]['text'] in uncertain_row['title']
        if status == 403:
            return httpx.Response(403, text='mock access denied')
        for passage in article['原文']:
            match = re.search(r'[一-鿿A-Za-z0-9]{2,12}', passage['text'])
            if match:
                quote = match.group()
                break
        else:
            raise AssertionError('Selected real document must expose a continuous public quote')
        assert quote in uncertain_row['title'] or quote in uncertain_row['body']
        item = dict(index=0, label=uncertain_row['label'], relation='student_action',
                    reason=f'依据公开通知核对学生事项：{quote}。', passage=passage['passage'], quote=quote)
        return httpx.Response(200, json={'choices': [dict(index=0, finish_reason='stop', message={
            'role': 'assistant', 'content': json.dumps({'items': [item]}, ensure_ascii=False)})]})

    def mock_client(**kwargs):
        return original_client(**kwargs, transport=httpx.MockTransport(response))

    monkeypatch.setattr(httpx, 'AsyncClient', mock_client)
    assert decide_many([direct_doc], now=now, backend='cascade') == [direct_value]
    assert requests == []

    success = decide_many([direct_doc, uncertain_doc], now=now, backend='cascade')
    assert success[0] == direct_value
    assert (success[1]['admission'], success[1]['category']) == ('eligible', uncertain_row['label'])
    allowed_refs = {'title'} | {segment['location'] for segment in uncertain_doc['payload']['segments']}
    assert success[1]['evidence'] and set(success[1]['evidence']) <= allowed_refs
    assert len(requests) == 1

    status = 403
    failed = decide_many([uncertain_doc, direct_doc], now=now, backend='cascade')
    assert (failed[0]['admission'], failed[0]['category']) == ('review', None)
    assert failed[1] == direct_value and len(requests) == 2

    # Exercise the collector's publication boundary, the stored decision and the
    # actual Android endpoints. A failed reclassification must hide an existing star.
    from campus_backend.classification.collected_facts import analyze_collected_document
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from campus_backend.notices.persistence.repository import SQLAlchemyNoticeStore

    store = SQLAlchemyNoticeStore(app.state.session_factory)
    decisions = DecisionStore(app.state.session_factory)
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'cascade')
    app.state.clock = lambda: now
    status = 200
    classifier_requests = len(requests)
    requests.clear()
    from test_profile import account
    headers = {'X-CSRF-Token': account(client)['csrf_token']}
    expected = {}
    for doc, category in ((direct_doc, direct_value['category']), (uncertain_doc, success[1]['category'])):
        key = doc['notice_id']
        doc['payload'].update(school_id='csu', source_id='test-source', source_name='联调栏目')
        raw = make_artifact('raw', key, doc['content_version'], doc['payload'], now=now)
        assert store.save_raw(raw, now)
        doc['input_refs'] = [{k: raw[k] for k in ('stage', 'notice_id', 'content_version', 'run_id')}]
        analysis = analyze_collected_document(doc, now=now)
        assert store.publish(doc, analysis, now)
        snapshot = decisions.current(key, now=now)
        assert (snapshot['admission'], snapshot['category']) == ('eligible', category)
        assert client.get(f'/v1/me/notices/{key}').json()['student_category'] == category
        assert client.put(f'/v1/me/notices/{key}/follow', headers=headers,
                          json={'starred': True, 'expected_version': 0}).status_code == 200
        expected[key] = category

    def categories(path):
        response = client.get(path)
        assert response.status_code == 200
        return {item['notice_id']: item['student_category'] for item in response.json()['items']}

    assert categories('/v1/me/notices') == categories('/v1/me/follows') == expected
    assert len(requests) == 1
    status = 403
    key = uncertain_doc['notice_id']
    assert store.publish(uncertain_doc, analyze_collected_document(uncertain_doc, now=now), now)
    snapshot = decisions.current(key, now=now)
    assert (snapshot['admission'], snapshot['category']) == ('review', None)
    assert client.get(f'/v1/me/notices/{key}').status_code == 404
    assert client.put(f'/v1/me/notices/{key}/follow', headers=headers,
                      json={'starred': True, 'expected_version': 1}).status_code == 404
    del expected[key]
    assert categories('/v1/me/notices') == categories('/v1/me/follows') == expected
    assert len(requests) == 2

    report = dict(package=str(package), model_sha256=manifest['model_sha256'],
                  providers=session.get_providers(), policy='coverage', calibration_scanned=scanned,
                  cases=[dict(id=direct_row['id'], branch='local_direct', api_calls=0),
                         dict(id=uncertain_row['id'], branch='api_fallback',
                              success_category=success[1]['category'], failure_admission=failed[0]['admission'])],
                  classifier_mock_requests=classifier_requests, publication_mock_requests=len(requests), external_requests=0, threshold_fits=0)
    print('CASCADE_PACKAGE_REPORT=' + json.dumps(report, ensure_ascii=False, sort_keys=True))
