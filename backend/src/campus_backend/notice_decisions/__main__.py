"""Replay module 2 documents or access a stored decision using the local operator account."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from campus_backend.core.config import Settings
from campus_backend.core.db import build_engine, make_session_factory
from . import decide, decide_many
from .persistence.repository import DecisionStore


def _json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main(argv=None):
    parser = argparse.ArgumentParser(description='模块 3 通知判定与本机维护')
    commands = parser.add_subparsers(dest='command', required=True)
    classify = commands.add_parser('classify', help='读取一份 document 或一个 document 数组')
    classify.add_argument('input', type=Path)
    classify.add_argument('--backend', choices=('rules', 'local_onnx', 'cascade'))
    classify.add_argument('--policy', type=Path, help='本届政策记录 JSON，可传数组')
    classify.add_argument('--at', type=datetime.fromisoformat)
    current = commands.add_parser('current', help='读取当前可展示原文对应的判定')
    current.add_argument('notice_id')
    current.add_argument('--at', type=datetime.fromisoformat)
    rejudge = commands.add_parser('rejudge', help='以当前 rules 重算 SQLite 当前原文准入，保留人工修正')
    rejudge.add_argument('--dry-run', action='store_true', help='只报告预计变化，不写数据库')
    rejudge.add_argument('--notice-id', action='append', help='仅处理指定通知，可重复传入；默认全部当前版本')
    rejudge.add_argument('--at', type=datetime.fromisoformat)
    for name in ('correct', 'set-policy'):
        write = commands.add_parser(name, help='按模块 7 的 JSON 修订单更新本地数据库')
        write.add_argument('input', type=Path)
        write.add_argument('--actor', required=True, help='本机维护者的审计标识')
        if name == 'correct':
            write.add_argument('--edition', help='维护者已核实的本条原文对应届次')
    change = commands.add_parser('change', help='按 change_id 查询维护修订记录')
    change.add_argument('change_id')
    args = parser.parse_args(argv)
    now = getattr(args, 'at', None) or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        parser.error('--at 需要指定时区')
    if args.command == 'classify':
        source = _json(args.input)
        classify_fn = decide_many if isinstance(source, list) else decide
        result = classify_fn(source, now=now, policy=_json(args.policy) if args.policy else None,
                             backend=args.backend)
    else:
        engine = build_engine(Settings.from_env().database_url)
        try:
            store = DecisionStore(make_session_factory(engine))
            if args.command == 'current':
                result = store.current(args.notice_id, now=now)
            elif args.command == 'rejudge':
                from .persistence.rejudge import rejudge_current
                result = rejudge_current(make_session_factory(engine), now=now,
                                         dry_run=args.dry_run, notice_ids=args.notice_id)
            elif args.command == 'change':
                result = store.change(args.change_id)
            elif args.command == 'correct':
                result = store.correct(_json(args.input), edition=args.edition, actor=args.actor, now=now)
            else:
                result = store.set_policy(_json(args.input), actor=args.actor, now=now)
        finally:
            engine.dispose()
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
