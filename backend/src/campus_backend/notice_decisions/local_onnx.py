"""Offline five-label BERT inference. Both training and serving use NoticeTokenizer."""
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path

LABELS = ('excluded', 'competition', 'further_study', 'employment', 'daily')
MAX_LENGTH = 512
INPUTS = ('input_ids', 'attention_mask', 'token_type_ids')
MODEL_FILE = 'model.int8.onnx'
UNAVAILABLE = '本地分类模型不可用，待复核。'
# 收官轮模型包随环境分发，未配置环境变量时默认从这里读取。
PACKAGE = Path(__file__).resolve().parents[4] / '.runtime' / 'module3-onnx-round2' / 'final' / 'package'


def default_package():
    """返回随环境分发的模型包；未放置模型时返回 None，由调用方退回规则判定。"""
    return PACKAGE if (PACKAGE / 'manifest.json').is_file() else None


def package_dir():
    configured = os.environ.get('CAMPUS_NOTICE_ONNX_DIR')
    return Path(configured) if configured else PACKAGE


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class NoticeTokenizer:
    def __init__(self, path):
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(str(path))
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        self.cls, self.sep, pad = [self.tokenizer.token_to_id(token)
                                   for token in ('[CLS]', '[SEP]', '[PAD]')]
        if self.cls is None or self.sep is None or pad != 0:
            raise ValueError('分词器缺少 BERT 特殊标记')

    def encode(self, title, body):
        def tokens(text):
            return self.tokenizer.encode(text, add_special_tokens=False).ids
        title_ids = tokens(title)[:128]
        body_ids = tokens(body)
        available = MAX_LENGTH - len(title_ids) - 3
        if len(body_ids) > available:
            head = (available + 1) // 2
            body_ids = body_ids[:head] + body_ids[-(available - head):]
        first = [self.cls, *title_ids, self.sep]
        second = [*body_ids, self.sep]
        return dict(input_ids=first + second, attention_mask=[1] * (len(first) + len(second)),
                    token_type_ids=[0] * len(first) + [1] * len(second))


def pad_batch(samples):
    import numpy as np
    length = max(len(sample['input_ids']) for sample in samples)
    return {name: np.asarray([s[name] + [0] * (length - len(s[name])) for s in samples],
                             dtype=np.int64) for name in INPUTS}


def cpu_session(path):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path), sess_options=options, providers=['CPUExecutionProvider'])
    if session.get_providers() != ['CPUExecutionProvider']:
        raise ValueError('模型必须由 CPU 推理')
    if [i.name for i in session.get_inputs()] != list(INPUTS):
        raise ValueError('ONNX 输入与分词器不一致')
    return session


def infer_one(session, encoded):
    values = session.run(['logits'], pad_batch([encoded]))[0]
    if values.shape != (1, len(LABELS)):
        raise ValueError('ONNX 输出形状错误')
    return values[0]


def confidence(logits, temperature):
    if len(logits) != len(LABELS) or not all(map(math.isfinite, logits)):
        raise ValueError('分类输出无效')
    peak = max(logits)
    weights = [math.exp((float(x) - float(peak)) / temperature) for x in logits]
    total = sum(weights)
    order = sorted(range(len(LABELS)), key=weights.__getitem__, reverse=True)
    best, runner_up = order[:2]
    return best, weights[best] / total, (weights[best] - weights[runner_up]) / total


def topic_from_logits(logits, temperature, policy, refs):
    best, probability, margin = confidence(logits, temperature)
    if (margin == 0 or policy.get('target_met') is False or probability < policy['probability']
            or margin < policy['margin']):
        return 'review', None, '本地模型置信度不足，待复核。', refs
    if best == 0:
        return 'excluded', None, '本地模型判定为学生无关事项。', refs
    return 'eligible', LABELS[best], '本地模型按标题和可读正文判定主题。', refs


@lru_cache(maxsize=1)
def _load(directory, revisions):
    # Include all three file revisions in the key to notice a package replacement.
    manifest = json.loads((directory / 'manifest.json').read_text())
    if (manifest['schema_version'] != 1 or manifest['labels'] != list(LABELS)
            or manifest['max_length'] != MAX_LENGTH):
        raise ValueError('模型包与后端契约不一致')
    if (digest(directory / MODEL_FILE) != manifest['model_sha256']
            or digest(directory / 'tokenizer.json') != manifest['tokenizer_sha256']):
        raise ValueError('模型包校验失败')
    temperature = manifest['temperature']
    if type(temperature) not in (int, float) or not math.isfinite(temperature) or temperature <= 0:
        raise ValueError('温度标定无效')
    for name in ('accuracy', 'coverage'):
        policy = manifest['policies'][name]
        if type(policy['target_met']) is not bool or not all(
                type(policy[k]) in (int, float) and 0 <= policy[k] <= 1 for k in ('probability', 'margin')):
            raise ValueError('校准策略无效')
    return cpu_session(directory / MODEL_FILE), NoticeTokenizer(directory / 'tokenizer.json'), manifest


def readable_input(payload):
    title, body, segments = payload.get('title', ''), payload.get('content', ''), payload.get('segments', [])
    if (not isinstance(title, str) or not isinstance(body, str) or not isinstance(segments, list)
            or not all(isinstance(s, dict) and isinstance(s.get('text'), str)
                       and isinstance(s.get('location'), str) for s in segments)):
        return False
    text = body or '\n'.join(s['text'] for s in segments)
    if '\x00' in title or '\x00' in text or '\ufffd' in title or '\ufffd' in text:
        return False
    meaningful_title = title.strip() not in ('', '通知', '公告', '通知公告') and any(c.isalnum() for c in title)
    return meaningful_title or any(c.isalnum() for c in text)


def classify_batch(payloads):
    try:
        directory = package_dir().resolve(strict=True)
        paths = [directory / name for name in ('manifest.json', MODEL_FILE, 'tokenizer.json')]
        stats = [p.stat() for p in paths]
        session, tokenizer, manifest = _load(directory, tuple((s.st_ino, s.st_size, s.st_mtime_ns) for s in stats))
        # 默认 coverage：accuracy 策略在收官轮标定中没有可用候选，会整批退回待复核。
        name = os.environ.get('CAMPUS_NOTICE_ONNX_POLICY') or 'coverage'
        if name not in ('accuracy', 'coverage'):
            raise ValueError('未知的模型置信度策略')
        policy = manifest['policies'][name]
    except Exception:
        return [('review', None, UNAVAILABLE, []) for _ in payloads]
    results = []
    for payload in payloads:
        try:
            segments = payload.get('segments') or []
            body = payload.get('content') or '\n'.join(s['text'] for s in segments if s.get('text'))
            title = payload.get('title') or ''
            sample = tokenizer.encode(title, body)
            refs = ['title'] if title else []
            refs += [s['location'] for s in segments if s.get('location') and s.get('text')][:1]
            results.append(topic_from_logits(infer_one(session, sample), manifest['temperature'], policy, refs))
        except Exception:
            results.append(('review', None, UNAVAILABLE, []))
    return results
