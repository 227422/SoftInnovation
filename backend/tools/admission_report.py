"""离线汇总：对已入库原文跑前两步准入，输出分布与缺口明细。

只读数据库，不重新采集、不重写分析产物，用于规则调整后快速看影响面。

用法：
    python tools/admission_report.py [--database .runtime/dev/campus.db] [--limit 8] [--json]
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'src'))

from campus_backend.classification.admission import (  # noqa: E402
    assess_admission, assess_evidence, summarize,
)


def _database_path(value):
    value = value or os.environ.get('CAMPUS_DATABASE_URL') or str(
        Path(__file__).resolve().parent.parent / '.runtime/dev/campus.db')
    if value.startswith('sqlite:///'):
        value = value[len('sqlite:///'):]
    return value


def _rows(path):
    connection = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    try:
        cursor = connection.execute(
            '''select n.id, n.title, v.document from notices n
               join notice_versions v on v.notice_id = n.id and v.content_version = n.current_version
               where v.document is not null''')
        return [{'notice_id': row[0], 'title': row[1], 'payload': json.loads(row[2]).get('payload') or {}}
                for row in cursor]
    finally:
        connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database')
    parser.add_argument('--limit', type=int, default=8, help='每类最多列出的样例数')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    rows = _rows(_database_path(args.database))
    results, samples = [], {'excluded': [], 'review': []}
    for row in rows:
        evidence = assess_evidence(row['payload'])
        admission = assess_admission(row['payload'], evidence=evidence)
        results.append(dict(admission, gaps=evidence['gaps']))
        if admission['status'] in samples and len(samples[admission['status']]) < args.limit:
            samples[admission['status']].append({'notice_id': row['notice_id'], 'title': row['title'][:60],
                                                 'reason': admission['reason']})
    summary = summarize(results)
    report = {'total': summary['total'], 'admission': summary['status'], 'gaps': summary['gaps'],
              'samples': samples}
    counts, gaps = report['admission'], report['gaps']
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f'原文 {report["total"]} 条')
        print('准入分布：' + '，'.join(f'{key} {counts.get(key, 0)}'
                                    for key in ('eligible', 'excluded', 'review')))
        print('证据缺口：' + ('，'.join(f'{key} {count}' for key, count in sorted(gaps.items())) or '无'))
        for status, label in (('excluded', '排除'), ('review', '待核')):
            if samples[status]:
                print(f'--- {label}样例 ---')
                for item in samples[status]:
                    print(f'  {item["title"]} ｜ {item["reason"][:40]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
