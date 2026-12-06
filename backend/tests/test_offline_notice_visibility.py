"""The fixed computer-science demo uses the same admission and source rules."""
import json
from datetime import datetime, timezone
from pathlib import Path

from campus_backend.core.artifacts import make_artifact
from campus_backend.notice_decisions import decide
from campus_backend.subscriptions.query import student_visible

OFFLINE = Path(__file__).resolve().parents[2] / 'android/app/src/main/assets/offline'
NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
IDENTITY = dict(school_id='csu', college_id='csu-college-70de3a80ef24d4d4',
                major_id=None, grade=None, admission_year=None)


def test_offline_samples_cover_four_categories_and_have_exact_detail_pairs():
    feed = json.loads((OFFLINE / 'feed.json').read_text())
    items = feed['items']
    assert feed['total'] == len(items)
    assert len({item['notice_id'] for item in items}) == len(items)
    assert {item['student_category'] for item in items} == {
        'competition', 'further_study', 'employment', 'daily'}
    assert {path.stem for path in (OFFLINE / 'details').glob('*.json')} == {
        item['notice_id'] for item in items}


def test_offline_feed_and_details_obey_live_student_visibility():
    feed = json.loads((OFFLINE / 'feed.json').read_text())
    for item in feed['items']:
        detail = json.loads((OFFLINE / 'details' / f"{item['notice_id']}.json").read_text())
        assert detail['source_ids'], item['notice_id']
        assert item['source_ids'] == detail['source_ids']
        assert item['title'] == detail['title']
        decision = decide(make_artifact('document', item['notice_id'], 'offline-v1', detail, now=NOW),
                          now=NOW, backend='rules')
        assert decision['admission'] == 'eligible', (item['title'], decision)
        assert decision['category'] == item['student_category'] == detail['student_category']
        assert student_visible(decision, IDENTITY, detail), item['title']
        for asset in detail.get('assets', []):
            assert not {'path', 'local_path', 'storage_path'} & asset.keys()
        if item['notice_id'].startswith('demo-'):
            assert '离线演示' in item['title']
            assert not detail.get('source_url')
