import pytest

from campus_backend.notice_decisions import decide, decide_many
from notice_decision_samples import document


def test_missing_model_keeps_even_a_rule_recognized_notice_in_review(monkeypatch, tmp_path):
    # 目录为空即代表「模型包未放置」，与机器上是否装了默认模型包无关。
    monkeypatch.setenv('CAMPUS_NOTICE_ONNX_DIR', str(tmp_path))
    value = decide(document('大学生数学建模竞赛报名', '面向全校本科生。'), backend='local_onnx')
    assert (value['admission'], value['category']) == ('review', None)


def test_corrupt_or_empty_documents_cannot_be_admitted(monkeypatch):
    from campus_backend.notice_decisions import local_onnx
    def unexpected(payloads):
        raise AssertionError('damaged document reached the model')
    monkeypatch.setattr(local_onnx, 'classify_batch', unexpected)
    docs = [document('通知', ''), document('大学生竞赛', '') | {'status': 'failed'}]
    assert [d['admission'] for d in decide_many(docs, backend='local_onnx')] == ['review'] * 2


def test_wordpiece_preserves_both_body_ends_and_title(tmp_path):
    from tokenizers import Tokenizer, models, pre_tokenizers
    from campus_backend.notice_decisions.local_onnx import NoticeTokenizer
    tokens = ['[PAD]', '[UNK]', '[CLS]', '[SEP]', 'title', 'start', 'middle', 'end']
    tokenizer = Tokenizer(models.WordPiece(dict(zip(tokens, range(8))), unk_token='[UNK]'))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    path = tmp_path / 'tokenizer.json'
    tokenizer.save(str(path))
    sample = NoticeTokenizer(path).encode('title', 'start ' + 'middle ' * 600 + 'end')
    assert len(sample['input_ids']) == 512
    assert sample['input_ids'][:4] == [2, 4, 3, 5]
    assert sample['input_ids'][-2:] == [7, 3]
    assert sample['token_type_ids'] == [0] * 3 + [1] * 509
    assert sample['attention_mask'] == [1] * 512


@pytest.mark.parametrize('logits,want', [
    ([8, 0, 0, 0, 0], ('excluded', None)),
    ([0, 8, 0, 0, 0], ('eligible', 'competition')),
    ([0, 0, 8, 0, 0], ('eligible', 'further_study')),
    ([0, 0, 0, 8, 0], ('eligible', 'employment')),
    ([0, 0, 0, 0, 8], ('eligible', 'daily')),
    ([0, 0, 0, 8, 8], ('review', None)),
])
def test_labels_and_rejection_preserve_decision_contract(logits, want):
    from campus_backend.notice_decisions.local_onnx import topic_from_logits
    result = topic_from_logits(logits, 1., {'probability': .6, 'margin': .2}, ['title'])
    assert result[:2] == want


@pytest.mark.parametrize('fields', [
    {'content': {'broken': True}, 'segments': []},
    {'title': 12, 'segments': []},
    {'segments': None},
    {'title': '通知', 'content': '\ufffd' * 40, 'segments': []},
    {'title': ' !!! ', 'content': '---', 'segments': []},
])
def test_unreadable_payload_isolated_before_confident_model_result(monkeypatch, fields):
    from campus_backend.notice_decisions import local_onnx
    monkeypatch.setattr(local_onnx, 'classify_batch',
                        lambda payloads: [('eligible', 'daily', 'model', []) for _ in payloads])
    valid = document('大学生志愿者招募', '在校生可申请。')
    broken = valid | {'payload': valid['payload'] | fields}
    results = decide_many([broken, valid], backend='local_onnx')
    assert [(d['admission'], d['category']) for d in results] == [('review', None), ('eligible', 'daily')]


@pytest.mark.parametrize('logits', [[0, 0, 0, 0, 0], [0, 8, 0, 8, 0]])
def test_tied_top_labels_abstain_at_zero_threshold(logits):
    from campus_backend.notice_decisions.local_onnx import topic_from_logits
    assert topic_from_logits(logits, 1., dict(probability=0., margin=0.), [])[:2] == ('review', None)


@pytest.mark.parametrize('choice,temperature', [('legacy', 1.), ('accuracy', True)])
def test_invalid_package_configuration_fails_closed(tmp_path, monkeypatch, choice, temperature):
    import base64
    import json
    from tokenizers import Tokenizer, models
    from campus_backend.notice_decisions.local_onnx import LABELS, MODEL_FILE, digest
    # A standalone ONNX Constant node returns logits [0, 0, 0, 0, 8]. Its
    # three int64 inputs match the serving contract. No exporter is required.
    (tmp_path / MODEL_FILE).write_bytes(base64.b64decode(
        'CAg6yQEKQxIGbG9naXRzIghDb25zdGFudCovCgV2YWx1ZSojCAEIBRABIhQAAAAAAAAAAAAAAAAAAAAAAAAA'
        'QUIFdmFsdWWgAQQSBHRlc3RaHAoJaW5wdXRfaWRzEg8KDQgHEgkKAggBCgMSAW5aIQoOYXR0ZW50aW9u'
        'X21hc2sSDwoNCAcSCQoCCAEKAxIBblohCg50b2tlbl90eXBlX2lkcxIPCg0IBxIJCgIIAQoDEgFuYhgK'
        'BmxvZ2l0cxIOCgwIARIICgIIAQoCCAVCBAoAEBE='))
    tokens = ['[PAD]', '[UNK]', '[CLS]', '[SEP]']
    Tokenizer(models.WordPiece(dict(zip(tokens, range(4))), unk_token='[UNK]')).save(str(tmp_path / 'tokenizer.json'))
    policy = dict(probability=0., margin=0., target_met=True)
    path = tmp_path / 'manifest.json'
    manifest = dict(schema_version=1, labels=list(LABELS), max_length=512, temperature=1.,
                    policies=dict(accuracy=policy, coverage=policy, legacy=policy),
                    model_sha256=digest(tmp_path / MODEL_FILE), tokenizer_sha256=digest(tmp_path / 'tokenizer.json'))
    path.write_text(json.dumps(manifest))
    monkeypatch.setenv('CAMPUS_NOTICE_ONNX_DIR', str(tmp_path))
    monkeypatch.setenv('CAMPUS_NOTICE_ONNX_POLICY', 'accuracy')
    doc = document('本科生志愿者招募', '')
    assert decide(doc, backend='local_onnx')['category'] == 'daily'
    path.write_text(json.dumps(manifest | {'temperature': temperature}))
    monkeypatch.setenv('CAMPUS_NOTICE_ONNX_POLICY', choice)
    result = decide(doc, backend='local_onnx')
    assert (result['admission'], result['category']) == ('review', None)


@pytest.mark.parametrize('body_status', [None, 'complete'])
def test_title_only_document_never_uses_stale_body_for_topic_or_assembly(monkeypatch, body_status):
    from campus_backend.notice_decisions import local_onnx
    monkeypatch.setattr(local_onnx, 'classify_batch',
                        lambda payloads: [('eligible', 'daily', 'model', ['title']) for _ in payloads])
    doc = document('公告', '面向全校本科生，现长期接受报名。') | {'status': 'title_only'}
    if body_status is None:
        doc['payload'].pop('body_status')
    generic = decide(doc, backend='local_onnx')
    assert generic['admission'] == 'review'
    doc['payload']['title'] = '本科生课程安排'
    specific = decide(doc, backend='local_onnx')
    assert (specific['category'], specific['audience'], specific['open_state']) == ('daily', None, 'unknown')
    assert specific['evidence'] == ['title']


def test_stored_local_title_only_snapshot_preserves_unavailable_window(app, monkeypatch):
    from campus_backend.notice_decisions import local_onnx
    from campus_backend.notice_decisions.persistence.repository import DecisionStore
    from notice_decision_samples import publish
    from notice_decision_samples import NOW
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'local_onnx')
    monkeypatch.setattr(local_onnx, 'classify_batch',
                        lambda payloads: [('eligible', 'daily', 'model', ['title']) for _ in payloads])
    doc = document('本科生课程安排', '面向全校本科生，现长期接受报名。') | {'status': 'title_only'}
    publish(app, doc)
    monkeypatch.setenv('CAMPUS_NOTICE_TOPICS', 'rules')
    decision = DecisionStore(app.state.session_factory).current('n1', now=NOW)
    assert (decision['category'], decision['audience'], decision['open_state']) == ('daily', None, 'unknown')
