"""Generate the compatibility classifier catalog from the packaged master.

Run from the repository root:
    PYTHONPATH=backend/src python backend/tools/build_competitions.py
"""

import json
from pathlib import Path

from campus_backend.schedule.catalog import classification_patterns, competitions, load_master


ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / 'backend/src/campus_backend/classification/data/competitions.json'


def compatibility_entry(entry):
    aliases, requirement = classification_patterns(entry)
    labels = {category: '纳入' if category in entry['categories'] else '不纳入'
              for category in ('benefit', 'professional', 'broad')}
    return {
        'id': entry['contest_id'],
        'name': entry['name'],
        'base_name': entry['base_name'],
        'stage': entry['stage'],
        'direction': '、'.join(load_master()['category_palette'][category]['label'] for category in entry['categories']),
        'labels': labels,
        'matches': {category: 'yes' if label == '纳入' else 'no' for category, label in labels.items()},
        'policy': entry['policy']['default_policy_status'],
        'policy_evidence': entry['policy']['bonus_summary'],
        'edition': entry['schedule']['past_period_summary'],
        'sources': entry['official_sources']['notice_board_url'] or entry['official_sources']['homepage_url'],
        'aliases': aliases,
        'requirement': requirement,
    }


def main():
    entries = [compatibility_entry(entry) for entry in competitions()]
    payload = {
        'schema': 'campus-competitions/1',
        'source': 'backend/src/campus_backend/schedule/data/competitions_master.json',
        'checked_at': load_master()['generated_at'],
        'note': '公开旧目录列名不等于现届自动认可。',
        'entries': entries,
    }
    TARGET.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    confirmed = sum(entry['policy'] == 'confirmed' for entry in entries)
    print(f'写入 {TARGET.relative_to(ROOT)}：{len(entries)} 条赛事，已核实 {confirmed} 条')


if __name__ == '__main__':
    main()
