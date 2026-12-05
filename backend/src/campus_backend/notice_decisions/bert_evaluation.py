"""Frozen cohort membership, calibration and replay through production decisions."""
import hashlib
import json
import stat
from pathlib import Path

from .local_onnx import LABELS, MODEL_FILE, digest

PACKAGE_LIMIT = 400_000_000
ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MANIFEST = ROOT / 'docs/verification/module3/onnx-int8/split-manifest.json'
CORPUS_HASH = 'a8a51c092fa38ffe7bfd20e96f72c55f297324a54e2d1c171f882f454952dd9d'
FAMILY_HASH = '41d3270f65534bcb9e27bb9626923ce0f572c1deddb6c96ad2ee9f29133153dc'
COUNTS = dict(train=1612, calibration=101, validation=450, review_diagnostic=1, family_excluded=10)


def load_rows(path, split):
    manifest = json.loads(path.read_text())
    groups = manifest['splits']
    if manifest['schema_version'] != 1 or {k: len(v) for k, v in groups.items()} != COUNTS:
        raise ValueError('数据清单版本或数量错误')
    all_ids = [i for group in groups.values() for i in group]
    if len(set(all_ids)) != len(all_ids):
        raise ValueError('不同划分重叠或 ID 重复')
    corpus = ROOT / manifest['corpus_path']
    if manifest['corpus_sha256'] != CORPUS_HASH or digest(corpus) != CORPUS_HASH:
        raise ValueError('语料文件指纹错误')
    with corpus.open(encoding='utf-8') as stream:
        rows = {row['id']: row for row in map(json.loads, stream)}
    if set(all_ids) != rows.keys():
        raise ValueError('语料与清单 ID 不一致')
    family = groups['family_excluded']
    if hashlib.sha256('\n'.join(sorted(family)).encode()).hexdigest() != FAMILY_HASH:
        raise ValueError('同模板排除清单发生改变')
    for name, ids in groups.items():
        for i in ids:
            row = rows[i]
            if i in family:
                continue
            expected_group = {'historical_selection': 'calibration', 'development': 'validation',
                              'train': 'train', 'historical_test': 'train'}[row['split']]
            if row['label'] == 'review':
                expected_group = 'review_diagnostic'
            elif row['label'] not in LABELS:
                raise ValueError('不支持的分类')
            if name != expected_group:
                raise ValueError(f'禁止跨集合使用样本 {i}')
    if split == 'family_excluded':
        raise ValueError('同模板样本已排除')
    return [rows[i] for i in groups[split]]


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()


def write_json(path, value):
    from campus_backend.core.artifacts import _atomic_write
    _atomic_write(path, json_bytes(value))


def package_files(directory):
    files = {}
    for path in directory.iterdir():
        facts = path.lstat()
        if (path.name not in ('fp32.onnx', MODEL_FILE, 'tokenizer.json', 'manifest.json')
                or not stat.S_ISREG(facts.st_mode) or facts.st_nlink != 1):
            raise ValueError(f'暂存目录包含非本次导出的文件或链接：{path.name}')
        files[path.name] = facts.st_size
    return files


def check_package_size(directory, *, manifest_bytes, remove_fp32=False):
    files = package_files(directory)
    files.pop('manifest.json', None)  # Atomically replaced with the new manifest.
    if remove_fp32:
        files.pop('fp32.onnx', None)
    if sum(files.values()) + manifest_bytes > PACKAGE_LIMIT:
        raise ValueError('部署目录超过体积预算')


def write_package_manifest(directory, manifest):
    from campus_backend.core.artifacts import _atomic_write
    encoded = json_bytes(manifest)
    check_package_size(directory, manifest_bytes=len(encoded))
    _atomic_write(directory / 'manifest.json', encoded)


def select_policies(probabilities, margins, correct):
    import numpy as np

    p, m, correct = np.asarray(probabilities), np.asarray(margins), np.asarray(correct, dtype=bool)
    if p.ndim != 1 or p.shape != m.shape or p.shape != correct.shape or len(p) == 0:
        raise ValueError('校准预测数量错误')
    candidates = {}
    # Only observed values (plus zero) can change which calibration samples pass.
    for min_p in sorted({0., *p}):
        passed = (p >= min_p) & (m > 0)
        for min_m in sorted({0., *m}):
            direct_mask = passed & (m >= min_m)
            direct = int(direct_mask.sum())
            hits = int(np.sum(correct & direct_mask))
            if not direct:
                continue
            for name, met, rank in (
                ('accuracy', hits * 100 >= direct * 97, (direct, hits)),
                ('coverage', direct * 100 >= len(p) * 70, (hits / direct, direct)),
            ):
                if met and (name not in candidates or rank > candidates[name][0]):
                    candidates[name] = (rank, dict(probability=float(min_p), margin=float(min_m),
                                        direct=direct, correct=hits, target_met=True))
    return {name: candidates[name][1] if name in candidates else
            dict(probability=1., margin=1., direct=0, correct=0, target_met=False)
            for name in ('accuracy', 'coverage')}


def calibrate(args):
    import math
    from .local_onnx import MODEL_FILE, NoticeTokenizer, confidence, cpu_session, infer_one

    rows = load_rows(args.manifest, 'calibration')
    path = args.package / 'manifest.json'
    manifest = json.loads(path.read_text())
    if (manifest['split_manifest_sha256'] != digest(args.manifest)
            or manifest['model_sha256'] != digest(args.package / MODEL_FILE)
            or manifest['tokenizer_sha256'] != digest(args.package / 'tokenizer.json')):
        raise ValueError('校准输入与已核验产物不一致')
    session = cpu_session(args.package / MODEL_FILE)
    tokenizer = NoticeTokenizer(args.package / 'tokenizer.json')
    logits = [infer_one(session, tokenizer.encode(r['title'], r['body'])).tolist() for r in rows]
    targets = [LABELS.index(row['label']) for row in rows]
    def nll(temperature):
        total = 0.
        for row, target in zip(logits, targets, strict=True):
            high = max(row)
            total += (high - row[target]) / temperature + math.log(sum(math.exp((x-high)/temperature) for x in row))
        return total / len(targets)
    temperatures = [2. ** (i/12) for i in range(-24, 37)]
    temperature = min(temperatures, key=nll)
    scores = [confidence(row, temperature) for row in logits]
    correct = [best == expected for (best, _, _), expected in zip(scores, targets, strict=True)]
    policies = select_policies([p for _, p, _ in scores], [m for _, _, m in scores], correct)
    manifest.update(temperature=temperature, policies=policies, calibration=dict(
        count=len(rows), nll_before=nll(1.), nll_after=nll(temperature)))
    write_package_manifest(args.package, manifest)
    print(json.dumps(dict(temperature=temperature, policies=policies), indent=2), flush=True)


def wilson95(hits, total):
    """Wilson score interval, two-sided 95%, without continuity correction."""
    if not total:
        return None
    proportion = hits / total
    z = 1.959963984540054
    denominator = 1 + z ** 2 / total
    center = proportion + z ** 2 / (2 * total)
    half = z * ((proportion * (1 - proportion) + z ** 2 / (4 * total)) / total) ** .5
    return [max(0., (center - half) / denominator), min(1., (center + half) / denominator)]


def score(items):
    def metrics(group):
        direct = sum(item['predicted'] != 'review' for item in group)
        hits = sum(item['predicted'] == item['expected'] != 'review' for item in group)
        return dict(total=len(group), direct=direct, correct=hits, reviews=len(group) - direct,
                    coverage=direct / len(group) if group else None,
                    direct_accuracy=hits / direct if direct else None,
                    direct_accuracy_wilson95=wilson95(hits, direct), coverage_wilson95=wilson95(direct, len(group)))
    result = metrics(items)
    result['per_class'] = {label: metrics([row for row in items if row['expected'] == label])
                           for label in LABELS}
    return result


def evaluate(args):
    from datetime import datetime
    import os
    import time
    from unittest.mock import patch

    from campus_backend.core.artifacts import _atomic_write, make_artifact
    from . import decide_many
    from .local_onnx import UNAVAILABLE

    validation = load_rows(args.manifest, 'validation')
    diagnostic = load_rows(args.manifest, 'review_diagnostic')
    manifest = json.loads((args.package / 'manifest.json').read_text())
    if digest(args.manifest) != manifest['split_manifest_sha256']:
        raise ValueError('验收划分与定版模型不一致')
    now = datetime.fromisoformat('2026-12-04T00:00:00+08:00')

    def document(row):
        title, body = row['title'], row['body']
        segments = [dict(text=body, location='corpus:body', method='html_text', asset_id=None, page=None)] if body else []
        payload = dict(title=title, content=body, segments=segments, assets=[], source_url=row.get('url'),
                       school_id='csu' if row.get('school') == '中南大学' else None,
                       body_status='complete' if body else 'title_only')
        version = hashlib.sha256(json.dumps([title, body], ensure_ascii=False).encode()).hexdigest()
        return make_artifact('document', row['id'], version, payload, now=now)

    rows = validation + diagnostic
    documents = [document(r) for r in rows]
    args.output.mkdir(parents=True, exist_ok=True)
    metrics = dict(model_sha256=manifest['model_sha256'], split_manifest_sha256=digest(args.manifest),
                   package_bytes=sum(p.stat().st_size for p in args.package.rglob('*') if p.is_file()),
                   provider='CPUExecutionProvider', backend='local_onnx', api_calls=0,
                   rule_topic_decisions=0, policies={})
    def jsonl(path, items):
        _atomic_write(path, ''.join(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n'
                                    for row in items).encode())
    for name in ('accuracy', 'coverage'):
        with patch.dict(os.environ, CAMPUS_NOTICE_ONNX_DIR=str(args.package.resolve()), CAMPUS_NOTICE_ONNX_POLICY=name):
            started = time.monotonic()
            decisions = decide_many(documents[:len(validation)], now=now, backend='local_onnx')
            seconds = time.monotonic() - started
            decisions.extend(decide_many(documents[len(validation):], now=now, backend='local_onnx'))
        items = []
        for row, result in zip(rows, decisions, strict=True):
            if result['reason'] == UNAVAILABLE:
                raise RuntimeError('验收中模型加载或推理失败，请检查模型包及 CPU 环境')
            if row['id'] != result['notice_id']:
                raise ValueError('验收输出与样本标识错位')
            items.append(dict(id=row['id'], title=row['title'], school=row.get('school'),
                              expected=row['label'], predicted=result['category'] or result['admission'],
                              admission=result['admission'], category=result['category'], reason=result['reason']))
        validation_items = items[:len(validation)]
        stats = score(validation_items)
        stats['seconds'] = seconds
        stats['thresholds'] = manifest['policies'][name]
        stats['accuracy_target_met'] = stats['direct'] > 0 and stats['correct'] * 100 >= stats['direct'] * 97
        stats['coverage_target_met'] = stats['direct'] * 100 >= len(validation_items) * 70
        metrics['policies'][name] = stats
        jsonl(args.output / f'{name}-predictions.jsonl', validation_items)
        jsonl(args.output / f'{name}-direct-errors.jsonl',
              [r for r in validation_items if r['predicted'] not in (r['expected'], 'review')])
        jsonl(args.output / f'{name}-diagnostic.jsonl', items[len(validation):])
    write_json(args.output / 'metrics.json', metrics)
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)
