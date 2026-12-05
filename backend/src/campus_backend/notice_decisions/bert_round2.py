"""Fixed three-fold OOF and one final fit; all scoring uses production CPU inference."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from difflib import SequenceMatcher
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
from types import SimpleNamespace
import unicodedata

from .bert_evaluation import (
    DEFAULT_MANIFEST, json_bytes, load_rows, wilson95, write_json,
    write_package_manifest,
)
from .bert_training import ROUND2_RECIPE, SEED
from .local_onnx import LABELS, MODEL_FILE, confidence, digest

MARGINS = (0., .50, .55, .60, .65, .70, .75, .80, .85, .90, .95)
RUNTIME_LIMIT = 2_000_000_000
CHECKPOINT_FILES = {'config.json', 'model.safetensors', 'tokenizer.json', 'training.json'}
PACKAGE_FILES = {MODEL_FILE, 'tokenizer.json', 'manifest.json'}
FAMILY_METHOD = dict(
    title='NFKC+lower+isalnum; len>=12; length ratio>=0.75; trigram overlap/min>=0.45; '
          'max bidirectional SequenceMatcher ratio>=0.90',
    body='first 1800 normalized chars, >=100 chars; 5gram Jaccard>=0.80 or containment>=0.90 '
         'with set size ratio>=0.66',
    limitation='Conservative template-family audit; no guarantee for paraphrase, attachments or body tails.')


def fingerprint(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def row_fingerprints(rows):
    return {row['id']: fingerprint([row['label'], row['title'], row['body']]) for row in rows}


def template_groups(rows):
    """Precompute normalized shingles once; candidate intersections use inverted indexes."""
    rows = sorted(rows, key=lambda row: row['id'])
    if len({row['id'] for row in rows}) != len(rows):
        raise ValueError('样本 ID 重复')
    parent = list(range(len(rows)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def normalize(value):
        return ''.join(c for c in unicodedata.normalize('NFKC', value).lower() if c.isalnum())

    for field, width, minimum in (('title', 3, 12), ('body', 5, 100)):
        texts = [normalize(row[field]) for row in rows]
        if field == 'body':
            texts = [text[:1800] for text in texts]
        grams = [{text[i:i + width] for i in range(len(text) - width + 1)}
                 if len(text) >= minimum else set() for text in texts]
        index = defaultdict(list)
        for i, current in enumerate(grams):
            matches = Counter(j for gram in current for j in index[gram])
            for j, shared in matches.items():
                if root(i) == root(j):
                    continue
                small, large = sorted((len(current), len(grams[j])))
                if field == 'title':
                    if (min(len(texts[i]), len(texts[j])) < .75 * max(len(texts[i]), len(texts[j]))
                            or shared < .45 * small):
                        continue
                    match = max(SequenceMatcher(None, texts[i], texts[j]).ratio(),
                                SequenceMatcher(None, texts[j], texts[i]).ratio()) >= .90
                else:
                    match = (shared >= .80 * (small + large - shared)
                             or (small >= .66 * large and shared >= .90 * small))
                if match:
                    parent[root(i)] = root(j)
            for gram in current:
                index[gram].append(i)
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[root(i)].append(row['id'])
    return sorted(sorted(group) for group in groups.values())


def assert_split_isolation(splits):
    owners = {}
    for split, rows in splits.items():
        for row in rows:
            if row['id'] in owners:
                raise ValueError('数据划分 ID 重叠')
            owners[row['id']] = split
    groups = template_groups([row for rows in splits.values() for row in rows])
    for group in groups:
        if len({owners[i] for i in group}) > 1:
            raise ValueError('不同划分发现模板重叠：' + ','.join(group))
    return dict(cross_split_matches=0, groups=len(groups), method=FAMILY_METHOD)


def build_folds(rows):
    if {row['label'] for row in rows} != set(LABELS):
        raise ValueError('训练集必须包含五类')
    by_id = {row['id']: row for row in rows}
    families = template_groups(rows)
    totals = Counter(row['label'] for row in rows)
    counts = [Counter() for _ in range(3)]
    held = [[] for _ in range(3)]
    ordered = sorted(families, key=lambda ids: (-len(ids), fingerprint([SEED, ids])))
    for family in ordered:
        labels = Counter(by_id[i]['label'] for i in family)
        chosen = min(range(3), key=lambda f: (sum(labels[label] * counts[f][label] / totals[label]
                                                 for label in labels), len(held[f]), f))
        held[chosen].extend(family)
        counts[chosen].update(labels)
    fingerprints = row_fingerprints(rows)
    all_ids = set(by_id)
    folds = []
    for f in range(3):
        holdout = sorted(held[f])
        training = sorted(all_ids - set(holdout))
        if {by_id[i]['label'] for i in training} != set(LABELS) or not holdout:
            raise ValueError('模板关系无法产生三个有效训练折')
        folds.append(dict(fold=f, holdout_ids=holdout, train_ids=training,
                          holdout_sha256=fingerprint([[i, fingerprints[i]] for i in holdout]),
                          train_sha256=fingerprint([[i, fingerprints[i]] for i in training]),
                          holdout_label_counts=dict(counts[f])))
    return dict(schema_version=1, seed=SEED, recipe=ROUND2_RECIPE, folds=folds,
                families=families, row_fingerprints=fingerprints,
                train_sha256=fingerprint(sorted(fingerprints.items())), method=FAMILY_METHOD)


def validate_folds(manifest, rows):
    # Reuse the immutable family assignments, but verify every membership/content fingerprint.
    fingerprints = row_fingerprints(rows)
    if (manifest['schema_version'] != 1 or manifest['recipe'] != ROUND2_RECIPE
            or manifest['seed'] != SEED or manifest['method'] != FAMILY_METHOD
            or manifest['row_fingerprints'] != fingerprints
            or manifest['train_sha256'] != fingerprint(sorted(fingerprints.items()))):
        raise ValueError('折清单配方或样本指纹已改变')
    all_ids = set(fingerprints)
    folds = manifest['folds']
    held = [i for fold in folds for i in fold['holdout_ids']]
    if (len(folds) != 3 or [fold['fold'] for fold in folds] != [0, 1, 2]
            or len(held) != len(set(held)) or set(held) != all_ids):
        raise ValueError('三折划分重叠或成员不完整')
    owner = {i: fold['fold'] for fold in folds for i in fold['holdout_ids']}
    families = [i for family in manifest['families'] for i in family]
    if len(families) != len(set(families)) or set(families) != all_ids:
        raise ValueError('模板家族划分错误')
    if any(len({owner[i] for i in family}) != 1 for family in manifest['families']):
        raise ValueError('模板家族跨折重叠')
    for fold in folds:
        if set(fold['train_ids']) != all_ids - set(fold['holdout_ids']):
            raise ValueError('训练折划分错误')
        for prefix in ('train', 'holdout'):
            ids = fold[f'{prefix}_ids']
            if (ids != sorted(set(ids)) or fold[f'{prefix}_sha256'] !=
                    fingerprint([[i, fingerprints[i]] for i in ids])):
                raise ValueError('训练折成员指纹错误')


class RuntimeBudget:
    """Conservative live cap for the isolated round directory, including preexisting files."""
    def __init__(self, directory, *, limit=RUNTIME_LIMIT):
        self.directory, self.limit, self.peak = directory, limit, 0

    def check(self, *, reserve=0):
        if self.directory.is_symlink():
            raise ValueError('运行目录不得为链接')
        total = 0
        for home, dirs, files in os.walk(self.directory, followlinks=False):
            for name in dirs + files:
                path = Path(home) / name
                facts = path.lstat()
                if stat.S_ISLNK(facts.st_mode):
                    raise ValueError('运行目录包含链接')
                if stat.S_ISREG(facts.st_mode):
                    total += facts.st_size
        self.peak = max(self.peak, total)
        if reserve < 0 or total + reserve > self.limit:
            raise ValueError('本轮新增文件超过运行预算；停止写入')
        if shutil.disk_usage(self.directory).free < reserve:
            raise ValueError('磁盘剩余空间不足运行预算')
        return total


def policy_metrics(records, margin, *, enabled=True):
    selected = [r for r in records if enabled and r['margin'] > 0 and r['margin'] >= margin]
    hits = sum(r['predicted'] == r['expected'] for r in selected)
    released = [r for r in selected if r['predicted'] != 'excluded']
    admission_hits = sum(r['expected'] != 'excluded' for r in released)
    return dict(probability=0., margin=margin, total=len(records), direct=len(selected), correct=hits,
                coverage=len(selected) / len(records) if records else 0.,
                direct_accuracy=hits / len(selected) if selected else None,
                direct_accuracy_wilson95=wilson95(hits, len(selected)),
                released=len(released), released_admission_correct=admission_hits,
                released_admission_wilson95=wilson95(admission_hits, len(released)))


def risk_target(name, metrics):
    if name == 'coverage':
        return bool(metrics['total'] and metrics['direct'] * 100 >= metrics['total'] * 70)
    return bool(metrics['direct_accuracy_wilson95'] and metrics['released_admission_wilson95']
                and metrics['direct_accuracy_wilson95'][0] >= .97
                and metrics['released_admission_wilson95'][0] >= .97)


def select_oof_policies(records):
    if not records or any(r['expected'] not in LABELS or r['predicted'] not in LABELS
                          or not math.isfinite(r['margin']) or not 0 <= r['margin'] <= 1
                          for r in records):
        raise ValueError('OOF 记录无效')
    candidates = [policy_metrics(records, margin) for margin in MARGINS]
    policies = {}
    for name in ('accuracy', 'coverage'):
        eligible = [c for c in candidates if risk_target(name, c)]
        if eligible:
            key = ((lambda c: (c['direct'], c['direct_accuracy_wilson95'][0])) if name == 'accuracy'
                   else (lambda c: (c['direct_accuracy_wilson95'][0], c['direct'])))
            policies[name] = max(eligible, key=key) | dict(target_met=True)
        else:
            # A named disabled policy survives packaging and final 450-row replay.
            policies[name] = policy_metrics(records, 1., enabled=False) | dict(target_met=False,
                reason='fixed_grid_has_no_candidate', candidate_grid=list(MARGINS))
    return policies


def recheck_policies(policies, records):
    results = {}
    for name, policy in policies.items():
        metrics = policy_metrics(records, policy['margin'], enabled=policy['target_met'])
        accuracy_met = bool(metrics['direct'] and metrics['correct'] * 100 >= metrics['direct'] * 97)
        coverage_met = bool(metrics['total'] and metrics['direct'] * 100 >= metrics['total'] * 70)
        results[name] = metrics | dict(accuracy_target_met=accuracy_met, coverage_target_met=coverage_met,
                                      joint_target_met=accuracy_met and coverage_met,
                                      oof_target_met=policy['target_met'])
    return results


def fit_temperature(logits, targets):
    if not logits or len(logits) != len(targets):
        raise ValueError('温度校准记录为空或长度不匹配')
    for row, target in zip(logits, targets, strict=True):
        confidence(row, 1.)  # Shared shape/finiteness checks.
        if target not in range(len(LABELS)):
            raise ValueError('校准标签无效')

    def nll(temperature):
        total = 0.
        for row, target in zip(logits, targets, strict=True):
            peak = max(row)
            total += (peak - row[target]) / temperature + math.log(sum(
                math.exp((value - peak) / temperature) for value in row))
        return total / len(targets)
    temperature = min((2. ** (i / 12) for i in range(-24, 37)), key=nll)
    return temperature, dict(count=len(targets), nll_before=nll(1.), nll_after=nll(temperature),
                             grid='2**(i/12), i=-24..36', source='101_calibration_only')


def prediction_records(rows, logits, temperature):
    records = []
    for row, output in zip(rows, logits, strict=True):
        best, probability, margin = confidence(output, temperature)
        records.append(dict(id=row['id'], expected=row['label'], predicted=LABELS[best],
                            logits=list(map(float, output)), probability=probability, margin=margin,
                            row_sha256=row_fingerprints([row])[row['id']]))
    return records


def infer_rows(package, rows, *, phase):
    from .local_onnx import NoticeTokenizer, cpu_session, infer_one

    session = cpu_session(package / MODEL_FILE)
    tokenizer = NoticeTokenizer(package / 'tokenizer.json')
    logits = []
    for index, row in enumerate(rows):
        logits.append(infer_one(session, tokenizer.encode(row['title'], row['body'])).tolist())
        if (index + 1) % 50 == 0 or index + 1 == len(rows):
            print(f'{phase}: {index + 1}/{len(rows)} CPUExecutionProvider', flush=True)
    return logits


def fold_name(fold):
    if type(fold) is int and fold in range(3):
        return f'fold-{fold}'
    if fold == 'final':
        return 'final'
    raise ValueError('只允许三折 0/1/2 或 final')


def scratch_inventory(run_dir, fold):
    if type(fold) is not int or fold not in range(3):
        raise ValueError('只有临时 OOF 折可清理')
    home = run_dir / fold_name(fold)
    if run_dir.is_symlink() or home.is_symlink():
        raise ValueError('清理目录不得为链接')
    inventory = {}
    for part, allowed in (('checkpoint', CHECKPOINT_FILES), ('package', PACKAGE_FILES)):
        directory = home / part
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError('缺少已记录的临时目录')
        entries = list(directory.iterdir())
        if {path.name for path in entries} != allowed:
            raise ValueError('临时目录包含未知文件或缺件')
        for path in entries:
            facts = path.lstat()
            if not stat.S_ISREG(facts.st_mode) or facts.st_nlink != 1:
                raise ValueError('临时文件不得为链接或目录')
            inventory[f'{part}/{path.name}'] = dict(bytes=facts.st_size, sha256=digest(path))
    return inventory


def cleanup_fold(run_dir, fold):
    if type(fold) is not int or fold not in range(3):
        raise ValueError('最终模型不能作为临时折清理')
    path = run_dir / f'fold-{fold}-oof.json'
    if path.is_symlink():
        raise ValueError('OOF 记录不得为链接')
    record = json.loads(path.read_text())
    if record['fold'] != fold or record['status'] != 'recorded':
        raise ValueError('缺少成功完成的 OOF 记录')
    actual = scratch_inventory(run_dir, fold)
    if record['scratch'] != actual:
        raise ValueError('临时文件与已保存指纹不同；拒绝清理')
    home = run_dir / fold_name(fold)
    # Validate both directories in full before deleting any file; never use recursive removal.
    for name in sorted(actual):
        (home / name).unlink()
    for name in ('checkpoint', 'package'):
        (home / name).rmdir()
    record['cleanup'] = dict(completed=True, removed_bytes=sum(item['bytes'] for item in actual.values()))
    write_json(path, record)
    print(f'fold-{fold}: recorded hashes verified; checkpoint/package cleaned', flush=True)


@contextmanager
def run_lock(directory):
    import fcntl
    if directory.is_symlink():
        raise ValueError('运行目录不得为链接')
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def initialize(args):
    destination = args.run_dir / 'fold-manifest.json'
    if destination.exists():
        raise ValueError('折清单已存在，禁止重新划分')
    splits = {name: load_rows(args.manifest, name) for name in ('train', 'calibration', 'validation')}
    audit = assert_split_isolation(splits)
    manifest = build_folds(splits['train'])
    manifest.update(split_manifest_sha256=digest(args.manifest), isolation_audit=audit)
    RuntimeBudget(args.run_dir).check(reserve=len(json_bytes(manifest)))
    write_json(destination, manifest)
    print(json.dumps(dict(folds=[dict(fold=f['fold'], train=len(f['train_ids']), holdout=len(f['holdout_ids']),
                                     label_counts=f['holdout_label_counts']) for f in manifest['folds']],
                          isolation_audit=audit), ensure_ascii=False), flush=True)


def context(args):
    rows = load_rows(args.manifest, 'train')
    path = args.run_dir / 'fold-manifest.json'
    manifest = json.loads(path.read_text())
    if manifest['split_manifest_sha256'] != digest(args.manifest):
        raise ValueError('首轮数据划分指纹发生变化')
    validate_folds(manifest, rows)
    return manifest, {row['id']: row for row in rows}


def read_package(args, package, fold):
    manifest = json.loads((package / 'manifest.json').read_text())
    training = manifest['training']
    folds = json.loads((args.run_dir / 'fold-manifest.json').read_text())
    ids = sorted(folds['row_fingerprints']) if fold == 'final' else folds['folds'][fold]['train_ids']
    if (manifest['split_manifest_sha256'] != digest(args.manifest)
            or manifest['model_sha256'] != digest(package / MODEL_FILE)
            or manifest['tokenizer_sha256'] != digest(package / 'tokenizer.json')
            or training.get('recipe') != ROUND2_RECIPE or training.get('fold') != fold
            or training.get('fold_manifest_sha256') != digest(args.run_dir / 'fold-manifest.json')
            or training.get('initialization') != 'verified_original_base'
            or training.get('train_ids') != ids or training.get('train_size') != len(ids)
            or training.get('train_membership_sha256') != fingerprint(
                [[i, folds['row_fingerprints'][i]] for i in ids])
            or manifest['export_checks'].get('provider') != 'CPUExecutionProvider'
            or manifest['export_checks'].get('per_channel') is not True):
        raise ValueError('训练/量化包与已冻结本轮清单不一致')
    return manifest


def train_fold(args):
    from .bert_training import train, verify_base
    manifest, by_id = context(args)
    verify_base(args.base)
    name = fold_name(args.fold)
    # One durable marker per approved fit. Failures cannot silently trigger an extra training attempt.
    for fold in range(3):
        if args.fold == 'final' or fold < args.fold:
            record_path = args.run_dir / f'fold-{fold}-oof.json'
            record = json.loads(record_path.read_text())
            if not record.get('cleanup', {}).get('completed'):
                raise ValueError('前一折尚未成功记录并清理')
    ids = (sorted(by_id) if args.fold == 'final' else manifest['folds'][args.fold]['train_ids'])
    guard = RuntimeBudget(args.run_dir)
    guard.check(reserve=500_000_000)
    marker = args.run_dir / f'{name}-training-started.json'
    with marker.open('x', encoding='utf-8') as stream:
        json.dump(dict(fold=args.fold, recipe=ROUND2_RECIPE, train_ids=ids,
                       fold_manifest_sha256=digest(args.run_dir / 'fold-manifest.json')), stream)
    checkpoint = args.run_dir / name / 'checkpoint'
    train(SimpleNamespace(base=args.base, checkpoint=checkpoint, manifest=args.manifest),
          rows=[by_id[i] for i in ids], recipe='round2-final', budget=guard,
          metadata=dict(fold=args.fold, train_ids=ids,
                        train_membership_sha256=fingerprint([[i, manifest['row_fingerprints'][i]] for i in ids]),
                        fold_manifest_sha256=digest(args.run_dir / 'fold-manifest.json')))
    print(json.dumps(dict(fold=args.fold, training_complete=True, observed_runtime_peak=guard.peak)), flush=True)


def export_fold(args):
    from .bert_training import export, export_workspace
    context(args)
    home = args.run_dir / fold_name(args.fold)
    training = json.loads((home / 'checkpoint' / 'training.json').read_text())
    if (training.get('recipe') != ROUND2_RECIPE or training.get('fold') != args.fold
            or training.get('fold_manifest_sha256') != digest(args.run_dir / 'fold-manifest.json')):
        raise ValueError('待导出训练产物与本折不一致')
    guard = RuntimeBudget(args.run_dir)
    guard.check(reserve=800_000_000)
    with export_workspace(home / 'package', resume=args.resume):
        export(SimpleNamespace(manifest=args.manifest, checkpoint=home / 'checkpoint', package=home / 'package'),
               budget=guard)
    guard.check()


def collect_fold(args):
    if type(args.fold) is not int:
        raise ValueError('collect-fold 只用于三折 OOF')
    path = args.run_dir / f'fold-{args.fold}-oof.json'
    if path.exists():
        raise ValueError('该折 OOF 结果已存在，禁止覆盖')
    folds, by_id = context(args)
    package = args.run_dir / fold_name(args.fold) / 'package'
    manifest = read_package(args, package, args.fold)
    calibration = load_rows(args.manifest, 'calibration')
    calibration_logits = infer_rows(package, calibration, phase='calibration')
    temperature, temperature_metrics = fit_temperature(calibration_logits, [LABELS.index(r['label']) for r in calibration])
    held = [by_id[i] for i in folds['folds'][args.fold]['holdout_ids']]
    logits = infer_rows(package, held, phase=f'fold-{args.fold}-holdout')
    calibration_records = prediction_records(calibration, calibration_logits, temperature)
    record = dict(status='recorded', fold=args.fold, split_manifest_sha256=digest(args.manifest),
                  fold_manifest_sha256=digest(args.run_dir / 'fold-manifest.json'),
                  model_sha256=manifest['model_sha256'], tokenizer_sha256=manifest['tokenizer_sha256'],
                  package_manifest=manifest, temperature=temperature,
                  calibration=temperature_metrics, calibration_records=calibration_records,
                  calibration_sha256=fingerprint(calibration_records),
                  records=prediction_records(held, logits, temperature), provider='CPUExecutionProvider',
                  scratch=scratch_inventory(args.run_dir, args.fold))
    RuntimeBudget(args.run_dir).check(reserve=len(json_bytes(record)))
    write_json(path, record)
    # Re-read durable JSON before any cleanup; cleanup itself verifies every recorded file hash.
    saved = json.loads(path.read_text())
    if saved != record:
        raise ValueError('OOF 持久化记录校验失败')
    if not args.keep_scratch:
        cleanup_fold(args.run_dir, args.fold)
    print(json.dumps(dict(fold=args.fold, records=len(held), temperature=temperature,
                          model_sha256=manifest['model_sha256'])), flush=True)


def load_oof(args, folds, by_id):
    records, reports = [], []
    for fold in range(3):
        path = args.run_dir / f'fold-{fold}-oof.json'
        report = json.loads(path.read_text())
        if (report['status'] != 'recorded' or report['fold'] != fold
                or report['fold_manifest_sha256'] != digest(args.run_dir / 'fold-manifest.json')
                or report['split_manifest_sha256'] != digest(args.manifest)
                or report['provider'] != 'CPUExecutionProvider'
                or report['calibration_sha256'] != fingerprint(report['calibration_records'])
                or [r['id'] for r in report['records']] != folds['folds'][fold]['holdout_ids']):
            raise ValueError('OOF 来源或留出折成员错误')
        for r in report['records']:
            expected = prediction_records([by_id[r['id']]], [r['logits']], report['temperature'])[0]
            if r != expected:
                raise ValueError('OOF 指纹、标签或分数不匹配')
        records.extend(report['records'])
        reports.append(dict(fold=fold, report_sha256=digest(path), model_sha256=report['model_sha256'],
                            calibration_sha256=report['calibration_sha256']))
    return records, reports


def validate_frozen(args, manifest, folds, by_id, frozen):
    """Validate a durable publication journal without inference, fitting or threshold selection."""
    records, reports = load_oof(args, folds, by_id)
    payload = {key: value for key, value in frozen.items() if key != 'payload_sha256'}
    if (frozen.get('payload_sha256') != fingerprint(payload)
            or frozen['model_sha256'] != manifest['model_sha256']
            or frozen['tokenizer_sha256'] != manifest['tokenizer_sha256']
            or frozen['split_manifest_sha256'] != digest(args.manifest)
            or frozen['fold_manifest_sha256'] != digest(args.run_dir / 'fold-manifest.json')
            or frozen['oof_count'] != len(records) or frozen['oof_records_sha256'] != fingerprint(records)
            or frozen['fold_reports'] != reports
            or frozen['calibration_sha256'] != fingerprint(frozen['calibration_records'])):
        raise ValueError('冻结记录与模型、数据或 OOF 指纹不一致')
    calibration = load_rows(args.manifest, 'calibration')
    saved = frozen['calibration_records']
    if (frozen['temperature'] not in [2. ** (i / 12) for i in range(-24, 37)]
            or [row['id'] for row in saved] != [row['id'] for row in calibration]
            or prediction_records(calibration, [row['logits'] for row in saved], frozen['temperature']) != saved
            or frozen['calibration_recheck'] != recheck_policies(frozen['policies'], saved)):
        raise ValueError('冻结校准记录指纹或分数错误')


def publish_frozen(args, manifest, frozen):
    """Publish both outputs from one durable record; leave the journal on any write failure."""
    path = args.run_dir / 'final-policies.json'
    pending = args.run_dir / 'final-policies.prepared.json'
    package = args.run_dir / 'final' / 'package'
    desired = manifest | dict(temperature=frozen['temperature'], policies=frozen['policies'],
        calibration=frozen['calibration'], round2=dict(freeze_sha256=fingerprint(frozen),
        oof_count=frozen['oof_count'], calibration_recheck=frozen['calibration_recheck'],
        thresholds_source='OOF_only', calibration_used_for_threshold_selection=False))
    if manifest == desired and path.exists() and not pending.exists():
        raise ValueError('最终策略已冻结，禁止重复标定或选阈值')
    if (manifest['policies'] or manifest['temperature'] is not None) and manifest != desired:
        raise ValueError('已发布模型与冻结记录不一致，禁止覆盖')
    guard = RuntimeBudget(args.run_dir)
    guard.check(reserve=len(json_bytes(frozen)) + len(json_bytes(desired)))
    if path.exists():
        if json.loads(path.read_text()) != frozen:
            raise ValueError('冻结输出与待发布记录不一致')
    else:
        write_json(path, frozen)
    if manifest != desired:
        write_package_manifest(package, desired)
    if json.loads(path.read_text()) != frozen or json.loads((package / 'manifest.json').read_text()) != desired:
        raise ValueError('冻结文件发布后读取校验失败')
    if pending.exists():
        pending.unlink()


def finalize_policies(args):
    folds, by_id = context(args)
    path = args.run_dir / 'final-policies.json'
    pending = args.run_dir / 'final-policies.prepared.json'
    package = args.run_dir / 'final' / 'package'
    manifest = read_package(args, package, 'final')
    if path.exists() or pending.exists():
        frozen = json.loads((path if path.exists() else pending).read_text())
        if pending.exists() and json.loads(pending.read_text()) != frozen:
            raise ValueError('冻结输出与待发布记录指纹不一致')
        validate_frozen(args, manifest, folds, by_id, frozen)
        publish_frozen(args, manifest, frozen)
        print('Recovered frozen policy publication; no inference, temperature fitting or threshold selection', flush=True)
        return
    if manifest['policies'] or manifest['temperature'] is not None:
        raise ValueError('最终模型已校准且缺少冻结记录，禁止重复拟合')
    records, reports = load_oof(args, folds, by_id)
    policies = select_oof_policies(records)  # The only threshold selection; no final 101 scores available yet.
    calibration = load_rows(args.manifest, 'calibration')
    logits = infer_rows(package, calibration, phase='final-calibration')
    temperature, calibration_metrics = fit_temperature(logits, [LABELS.index(r['label']) for r in calibration])
    calibration_records = prediction_records(calibration, logits, temperature)
    recheck = recheck_policies(policies, calibration_records)
    frozen = dict(schema_version=1, source='OOF_only', policies=policies, temperature=temperature,
                  oof_count=len(records), oof_records_sha256=fingerprint(records), fold_reports=reports,
                  margin_grid=list(MARGINS), oof_candidates=[policy_metrics(records, margin) for margin in MARGINS],
                  calibration=calibration_metrics,
                  calibration_recheck=recheck, calibration_records=calibration_records,
                  calibration_sha256=fingerprint(calibration_records),
                  model_sha256=manifest['model_sha256'],
                  tokenizer_sha256=manifest['tokenizer_sha256'],
                  split_manifest_sha256=digest(args.manifest),
                  fold_manifest_sha256=digest(args.run_dir / 'fold-manifest.json'))
    frozen['payload_sha256'] = fingerprint(frozen)
    RuntimeBudget(args.run_dir).check(reserve=2 * len(json_bytes(frozen)) + len(json_bytes(manifest)) + 100_000)
    # The complete journal exists before either final output is published, so a failure of
    # either write cannot force another temperature fit or another OOF threshold selection.
    write_json(pending, frozen)
    publish_frozen(args, manifest, frozen)
    print(json.dumps(dict(temperature=temperature, policies=policies, calibration_recheck=recheck),
                     ensure_ascii=False, indent=2), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('init', 'train', 'export', 'collect-fold', 'cleanup-fold', 'finalize-policies'):
        sub = commands.add_parser(name)
        sub.add_argument('--manifest', type=Path, default=DEFAULT_MANIFEST)
        sub.add_argument('--run-dir', type=Path, required=True)
        if name in ('train', 'export', 'collect-fold', 'cleanup-fold'):
            sub.add_argument('--fold', choices=('0', '1', '2', 'final'), required=True)
        if name == 'train':
            sub.add_argument('--base', type=Path, required=True)
        if name == 'export':
            sub.add_argument('--resume', action='store_true')
        if name == 'collect-fold':
            sub.add_argument('--keep-scratch', action='store_true')
    args = parser.parse_args(argv)
    if hasattr(args, 'fold') and args.fold != 'final':
        args.fold = int(args.fold)
    with run_lock(args.run_dir):
        RuntimeBudget(args.run_dir).check()
        actions = {'init': initialize, 'train': train_fold, 'export': export_fold,
                   'collect-fold': collect_fold, 'finalize-policies': finalize_policies,
                   'cleanup-fold': lambda value: cleanup_fold(value.run_dir, value.fold)}
        actions[args.command](args)


if __name__ == '__main__':
    main()
