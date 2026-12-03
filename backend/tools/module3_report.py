"""离线汇总模块三已落地的判定：学生通知主类、开放状态、适用对象、赛事识别。

只读数据库，用已入库原文重算这些判定，不需要重跑分类规则，也不写回库。
用途是规则调整后立刻看影响面，以及验收时核对分布。

    PYTHONPATH=src ./.venv/Scripts/python.exe tools/module3_report.py --limit 5
"""
import argparse
import json
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


def _database_path(value):
    value = value or os.environ.get('CAMPUS_DATABASE_URL') or 'sqlite:///backend/.runtime/dev/campus.db'
    return value[len('sqlite:///'):] if value.startswith('sqlite:///') else value


def _rows(path):
    connection = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    rows = connection.execute('''
        select n.id, n.title, v.document, v.analysis
        from notices n join notice_versions v
          on v.notice_id = n.id and v.content_version = n.current_version
        where v.document is not null''').fetchall()
    connection.close()
    return rows


def run(argv=None):
    parser = argparse.ArgumentParser(description='模块三：学生通知分类、开放状态、对象和赛事分布')
    parser.add_argument('--database', default=None)
    parser.add_argument('--limit', type=int, default=3, help='每类抽样条数')
    args = parser.parse_args(argv)

    from campus_backend.classification.admission import assess_admission
    from campus_backend.classification.student_categories import CATEGORIES, student_category
    from campus_backend.classification.audience_scope import evaluate_audience
    from campus_backend.classification.competitions import recognize
    from campus_backend.classification.lifecycle import extract_temporal_facts
    from campus_backend.classification.opening import evaluate_opening

    opening, audience, contest, admission = Counter(), Counter(), Counter(), Counter()
    categories = dict.fromkeys(CATEGORIES, 0)
    samples = {'closed': [], 'open': [], 'unlisted': [], 'ambiguous': []}
    for notice_id, title, document, analysis in _rows(_database_path(args.database)):
        payload = json.loads(document)['payload']
        body = payload.get('body_status') or 'complete'
        notice = {'title': title, 'content': payload.get('content') or '',
                  'body_status': 'title_only' if body == 'title_only' else 'partial'}
        stored = json.loads(analysis)['payload'] if analysis else {}
        # 不传库里的旧对象判定：那是上一版规则算的，会把今天的排除结论盖掉。
        status = assess_admission(payload)['status']
        admission[status] += 1
        category = student_category(payload, status)
        if category:
            categories[category] += 1
        facts = extract_temporal_facts(notice, now=__import__('datetime').datetime.now())
        state = evaluate_opening(notice, facts=facts, action_deadline=stored.get('deadline'))
        opening[state['state']] += 1
        groups = evaluate_audience(notice)['audience']
        audience['null' if groups is None else ('empty' if not groups else 'groups')] += 1
        found = recognize(title, notice['content'])
        contest[found['status']] += 1
        for key in ('closed', 'open', 'unlisted', 'ambiguous'):
            if found['status'] == key or state['state'] == key:
                if len(samples[key]) < args.limit:
                    samples[key].append({'id': notice_id[:12], 'title': title[:52],
                                         'state': state['state'], 'contest': found['contest_id'] or found['status']})
                break
    print(json.dumps({'total': sum(admission.values()), 'admission': dict(admission),
                      'opening': dict(opening), 'audience': dict(audience),
                      'contest': dict(contest), 'categories': categories, 'samples': samples}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    run()
