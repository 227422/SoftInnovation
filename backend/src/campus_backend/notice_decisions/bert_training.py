"""Train, export, calibrate and evaluate the offline module 3 classifier."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
import shutil
import time

from .bert_evaluation import (
    DEFAULT_MANIFEST, ROOT, check_package_size, load_rows, package_files, write_json, write_package_manifest,
)
from .local_onnx import INPUTS, LABELS, MAX_LENGTH, MODEL_FILE, NoticeTokenizer, digest, pad_batch

SEED = 20261204
ROUND2_RECIPE = dict(name='round2-final', seed=SEED, epochs=3, batch_size=2,
                     accumulation=8, gradient_clip=1., frozen_encoder_layers=4,
                     learning_rates={'layers_4_7': 1e-5, 'layers_8_11': 2e-5, 'pooler_head': 3e-5},
                     admission_loss_weight=.5, class_weight='inverse_sqrt_arithmetic_mean_clip_.75_1.5')


def round2_class_weights(counts):
    if len(counts) != len(LABELS) or any(type(n) is not int or n <= 0 for n in counts):
        raise ValueError('每个训练折必须包含五类样本')
    raw = [n ** -.5 for n in counts]
    mean = sum(raw) / len(raw)
    return [min(1.5, max(.75, value / mean)) for value in raw]


def round2_loss(logits, target, weights):
    import torch
    from torch.nn.functional import cross_entropy

    admission_logits = torch.stack((logits[:, 0], torch.logsumexp(logits[:, 1:], dim=1)), dim=1)
    return cross_entropy(logits, target, weight=weights) + .5 * cross_entropy(
        admission_logits, (target != 0).long())


def round2_parameter_groups(model):
    model.bert.embeddings.requires_grad_(False)
    for layer in model.bert.encoder.layer[:4]:
        layer.requires_grad_(False)
    groups = []
    for first, last, rate in ((4, 8, 1e-5), (8, 12, 2e-5)):
        groups.append(dict(params=[p for layer in model.bert.encoder.layer[first:last]
                                  for p in layer.parameters()], lr=rate))
    groups.append(dict(params=list(model.bert.pooler.parameters()) + list(model.classifier.parameters()), lr=3e-5))
    return groups


def verify_base(directory):
    source_path = ROOT / 'docs/quality/training/base-model-2026-11-18.source.json'
    source = json.loads(source_path.read_text())
    hashes = {}
    for entry in source['files']:
        path = directory / entry['name']
        if (not path.is_file() or path.stat().st_size != entry['bytes']
                or digest(path) != entry['sha256']):
            raise ValueError(f'本地底座文件与批准来源不符：{path.name}')
        hashes[path.name] = entry['sha256']
    if (directory / 'adapter_config.json').exists():
        raise ValueError('本地底座包含未批准的 adapter 配置')
    return dict(source=source['source'], revision=source['revision'], sha256=hashes)


def train(args, *, rows=None, recipe='round1', metadata=None, budget=None):
    if recipe not in ('round1', 'round2-final'):
        raise ValueError('未知训练配方')
    base_provenance = verify_base(args.base)
    import torch
    from transformers import BertForSequenceClassification

    rows = load_rows(args.manifest, 'train') if rows is None else rows
    if not args.base.is_dir() or args.checkpoint.exists():
        raise ValueError('需要本地底座和未使用的 checkpoint 目录')
    random.seed(SEED)
    torch.manual_seed(SEED)
    device = torch.device('mps' if torch.backends.mps.is_available() else 'cpu')
    tokenizer = NoticeTokenizer(args.base / 'tokenizer.json')
    samples = [tokenizer.encode(row['title'], row['body']) for row in rows]
    labels = [LABELS.index(row['label']) for row in rows]
    model = BertForSequenceClassification.from_pretrained(
        args.base, local_files_only=True, num_labels=len(LABELS), ignore_mismatched_sizes=True,
        id2label=dict(enumerate(LABELS)), label2id={label: i for i, label in enumerate(LABELS)},
        attn_implementation='eager')
    if len(model.bert.encoder.layer) != 12 or sum(p.numel() for p in model.parameters()) > 150_000_000:
        raise ValueError('底座须为批准的十二层轻量中文 BERT')
    # Move parameters before collecting optimizer references (device transfers may replace them).
    model.train().to(device)
    is_round2 = recipe == 'round2-final'
    counts = [labels.count(i) for i in range(len(LABELS))]
    weights = round2_class_weights(counts) if is_round2 else None
    if is_round2:
        parameters = round2_parameter_groups(model)
    else:
        model.bert.embeddings.requires_grad_(False)
        for layer in model.bert.encoder.layer[:8]:
            layer.requires_grad_(False)
        parameters = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(parameters, lr=2e-5)
    weight_tensor = torch.tensor(weights, device=device) if is_round2 else None
    batch_size, accumulation = (2, 8) if is_round2 else (4, 4)
    started = time.monotonic()
    history = []
    print(json.dumps(dict(device=str(device), samples=len(rows), trainable_parameters=sum(
        p.numel() for p in model.parameters() if p.requires_grad)), ensure_ascii=False), flush=True)
    # Shuffle within length buckets and shuffle the batches. Short titles avoid 512-token padding.
    for epoch in range(3):
        order = sorted(range(len(rows)), key=lambda i: len(samples[i]['input_ids']))
        batches = []
        for start in range(0, len(order), 64):
            bucket = order[start:start + 64]
            random.shuffle(bucket)
            batches.extend(bucket[i:i + batch_size] for i in range(0, len(bucket), batch_size))
        random.shuffle(batches)
        total_loss = 0.
        for start in range(0, len(batches), accumulation):
            if budget is not None:
                budget.check()
            optimizer.zero_grad(set_to_none=True)
            group = batches[start:start + accumulation]
            count = sum(map(len, group))
            for ids in group:
                feed = {k: torch.from_numpy(v).to(device) for k, v in pad_batch([samples[i] for i in ids]).items()}
                target = torch.tensor([labels[i] for i in ids], device=device)
                loss = (round2_loss(model(**feed).logits, target, weight_tensor) if is_round2
                        else model(**feed, labels=target).loss)
                (loss * (len(ids) / count)).backward()
                total_loss += loss.detach().item() * len(ids)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.)
            optimizer.step()
            if start % 80 == 0:
                print(f'epoch {epoch + 1}/3, batches {start + len(group)}/{len(batches)}, '
                      f'{time.monotonic() - started:.1f}s', flush=True)
        history.append(total_loss / len(rows))
        print(f'epoch {epoch + 1} loss={history[-1]:.6f}', flush=True)
    if budget is not None:
        budget.check(reserve=sum(p.numel() * p.element_size() for p in model.state_dict().values())
                     + (args.base / 'tokenizer.json').stat().st_size + 1_000_000)
    args.checkpoint.mkdir(parents=True, exist_ok=False)
    model.cpu().save_pretrained(args.checkpoint, safe_serialization=True)
    shutil.copyfile(args.base / 'tokenizer.json', args.checkpoint / 'tokenizer.json')
    training = dict(seed=SEED, epochs=3, learning_rate=2e-5,
               batch_size=4, accumulation=4, frozen_encoder_layers=8, device=str(device),
               train_size=len(rows), mean_loss=history, seconds=time.monotonic() - started,
               split_manifest_sha256=digest(args.manifest), base=base_provenance)
    if is_round2:
        training.pop('learning_rate')
        training.update(ROUND2_RECIPE, recipe=ROUND2_RECIPE, class_counts=counts, class_weights=weights,
                        initialization='verified_original_base', **(metadata or {}))
    write_json(args.checkpoint / 'training.json', training)
    if budget is not None:
        budget.check()



def finish_export(fp32, torch_logits, fp32_logits, int8_logits):
    """Preserve the intermediate graph for diagnosis if either conversion gate fails."""
    import numpy as np

    ref, fp, quant = (np.asarray(x, dtype=np.float64) for x in (torch_logits, fp32_logits, int8_logits))
    if (ref.ndim != 2 or ref.shape[0] == 0 or ref.shape[1] != len(LABELS)
            or fp.shape != ref.shape or quant.shape != ref.shape
            or not all(np.isfinite(x).all() for x in (ref, fp, quant))):
        raise ValueError('导出校验样本的 logits 无效')
    error = np.abs(quant - fp)
    metrics = dict(samples=len(ref), fp32_max_abs_logit_error=float(np.max(np.abs(ref - fp))),
                   fp32_allclose_atol=1e-4, fp32_allclose_rtol=1e-4,
                   int8_top1_agreement=float(np.mean(quant.argmax(axis=1) == fp.argmax(axis=1))),
                   int8_max_abs_logit_error=float(error.max()), int8_mean_abs_logit_error=float(error.mean()),
                   required_int8_agreement=.90, allowed_int8_mean_error=.20, allowed_int8_max_error=1.)
    if not np.allclose(ref, fp, rtol=1e-4, atol=1e-4):
        raise ValueError('FP32 ONNX 与 PyTorch 校验未通过 ' + json.dumps(metrics))
    if (metrics['int8_top1_agreement'] < .90 or metrics['int8_mean_abs_logit_error'] > .20
            or metrics['int8_max_abs_logit_error'] > 1.):
        raise ValueError('INT8 数值校验未通过 ' + json.dumps(metrics))
    # The exporter below uses a single file in an exclusively created directory.
    fp32.unlink()
    return metrics


@contextmanager
def export_workspace(directory, *, resume):
    """Serialize exporters and only permit replacing unpublished intermediate files."""
    import fcntl

    if not resume:
        directory.mkdir(parents=True, exist_ok=False)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.lexists(directory / 'manifest.json'):
            raise ValueError('已有 manifest.json 的模型包禁止覆盖')
        files = package_files(directory)
        if resume and not files.keys() & {'fp32.onnx', MODEL_FILE}:
            raise ValueError('恢复目录缺少上次导出的中间图')
        yield
    finally:
        os.close(fd)


def export(args, *, budget=None):
    if budget is not None:
        # FP32 graph plus INT8 graph coexist until the existing numerical gates pass.
        budget.check(reserve=800_000_000)
    import onnx
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import BertForSequenceClassification
    from .local_onnx import cpu_session, infer_one

    rows = load_rows(args.manifest, 'calibration')[:32]
    training = json.loads((args.checkpoint / 'training.json').read_text())
    if training['split_manifest_sha256'] != digest(args.manifest):
        raise ValueError('导出使用的划分与训练不一致')
    model = BertForSequenceClassification.from_pretrained(args.checkpoint, local_files_only=True,
                                                          attn_implementation='eager').cpu().eval()
    if [model.config.id2label[i] for i in range(len(LABELS))] != list(LABELS):
        raise ValueError('训练权重输出标签顺序错误')

    class Logits(torch.nn.Module):
        def __init__(self, classifier):
            super().__init__()
            self.classifier = classifier

        def forward(self, input_ids, attention_mask, token_type_ids):
            return self.classifier(input_ids=input_ids, attention_mask=attention_mask,
                                   token_type_ids=token_type_ids, return_dict=False)[0]

    wrapper = Logits(model).eval()
    torch.set_num_threads(4)
    tokenizer = NoticeTokenizer(args.checkpoint / 'tokenizer.json')
    samples = [tokenizer.encode(r['title'], r['body']) for r in rows]
    intermediate = args.package / 'fp32.onnx'
    quantized = args.package / MODEL_FILE
    with torch.no_grad():
        feed = pad_batch(samples[:1])
        example = tuple(torch.from_numpy(feed[name]) for name in INPUTS)
        # Opset 17 supports BERT's eager attention. Legacy tracing emits MatMul
        # initializers that ORT can quantize and uses a single file below 2 GB.
        axes = {name: {0: 'batch', 1: 'sequence'} for name in INPUTS}
        torch.onnx.export(wrapper, example, str(intermediate), input_names=list(INPUTS),
                          output_names=['logits'], opset_version=17, dynamo=False,
                          external_data=False, dynamic_axes=axes | {'logits': {0: 'batch'}})
        reference = []
        for sample in samples:
            feed = pad_batch([sample])
            reference.append(wrapper(*(torch.from_numpy(feed[k]) for k in INPUTS))[0].tolist())
    del model, wrapper
    quantize_dynamic(str(intermediate), str(quantized), weight_type=QuantType.QInt8,
                     op_types_to_quantize=['MatMul', 'Gemm'], per_channel=True,
                     extra_options={'MatMulConstBOnly': True})
    graph = onnx.load(str(quantized), load_external_data=False)
    quantized_layers = sum(node.op_type == 'MatMulInteger' for node in graph.graph.node)
    if not quantized_layers or any(t.data_location == onnx.TensorProto.EXTERNAL for t in graph.graph.initializer):
        raise ValueError('量化文件必须独立包含 INT8 矩阵乘权重')
    del graph
    fp_session = cpu_session(intermediate)
    fp_logits = [infer_one(fp_session, sample) for sample in samples]
    del fp_session
    int_session = cpu_session(quantized)
    int_logits = [infer_one(int_session, sample) for sample in samples]
    del int_session
    shutil.copyfile(args.checkpoint / 'tokenizer.json', args.package / 'tokenizer.json')
    # Keep FP32 available for diagnosis if the weights alone exceed the budget.
    check_package_size(args.package, manifest_bytes=0, remove_fp32=True)
    checks = finish_export(intermediate, reference, fp_logits, int_logits)
    manifest = dict(schema_version=1, labels=list(LABELS), max_length=MAX_LENGTH,
                    model_sha256=digest(quantized), tokenizer_sha256=digest(args.package / 'tokenizer.json'),
                    split_manifest_sha256=digest(args.manifest), training=training,
                    export_checks=checks | dict(quantized_layers=quantized_layers, opset=17,
                    per_channel=True, weight_type='QInt8', MatMulConstBOnly=True,
                    provider='CPUExecutionProvider', calibration_ids=[r['id'] for r in rows]),
                    temperature=None, policies={})
    write_package_manifest(args.package, manifest)
    print(json.dumps(checks, indent=2), flush=True)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('train', 'export', 'calibrate', 'evaluate'):
        sub = commands.add_parser(name)
        sub.add_argument('--manifest', type=Path, default=DEFAULT_MANIFEST)
        if name == 'train':
            sub.add_argument('--base', type=Path, required=True)
        if name in ('train', 'export'):
            sub.add_argument('--checkpoint', type=Path, required=True)
        if name != 'train':
            sub.add_argument('--package', type=Path, required=True)
        if name == 'export':
            sub.add_argument('--resume', action='store_true', help='仅在尚无 manifest.json 的暂存目录重新导出')
        if name == 'evaluate':
            sub.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == 'train':
        train(args)
    elif args.command == 'export':
        with export_workspace(args.package, resume=args.resume):
            export(args)
    else:
        from .bert_evaluation import calibrate, evaluate
        (calibrate if args.command == 'calibrate' else evaluate)(args)


if __name__ == '__main__':
    main()
