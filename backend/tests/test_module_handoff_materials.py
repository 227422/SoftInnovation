"""Exercise the handoff examples against the actual inputs given to each team."""
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from jsonschema import Draft202012Validator, FormatChecker
from openpyxl import load_workbook

from campus_backend.core.artifacts import validate_artifact

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / '工程各模块交付要求.md'
RULES = ROOT / 'docs/materials/通知分类与竞赛匹配.md'
QUESTIONNAIRE = ROOT / 'docs/materials/问卷与社区标签.json'
CATALOG = json.loads(QUESTIONNAIRE.read_text())
QUESTIONS = {q['id']: q for q in CATALOG['questions']}


def example(letter):
    section = GUIDE.read_text().split(f'示例 {letter} · ', 1)[1]
    return json.loads(re.search(r'```json\n(.*?)\n```', section, re.S)[1])


def test_questionnaire_option_ids_and_effects_resolve_in_shared_catalogs():
    assert list(QUESTIONS) == [f'q{i}' for i in range(1, 9)]
    all_ids = set()
    for question in QUESTIONS.values():
        assert question['required'] is False
        options = question.get('options', [])
        ids = {opt['id'] for opt in options}
        assert len(ids) == len(options)
        assert ids.isdisjoint(all_ids)
        all_ids.update(ids)
        assert set(question.get('exclusive', ())) <= ids
        for opt in options:
            for group, values in opt['effects'].items():
                assert set(values) <= CATALOG['catalogs'][group].keys()
                assert len(values) == len(set(values))
                if group == 'notice_categories':
                    assert question['id'] == 'q2'
    assert QUESTIONS['q8']['field'] == 'signature'
    assert CATALOG['intro']['preamble'] == '由创作者自行输入'


def test_notice_subscription_choices_and_community_tags_have_separate_vocabularies():
    labels = {'competition': '竞赛', 'further_study': '升学留学', 'employment': '实习就业', 'daily': '日常通知'}
    assert CATALOG['catalogs']['notice_categories'] == labels
    q2 = QUESTIONS['q2']
    assert q2['mode'] == 'multiple'
    assert q2['exclusive'] == ['q2_7']
    assert [(opt['id'], opt['label'], opt['effects']) for opt in q2['options']] == [
        ('q2_1', '竞赛', {'notice_categories': ['competition']}),
        ('q2_3', '升学留学', {'notice_categories': ['further_study']}),
        ('q2_4', '实习就业', {'notice_categories': ['employment']}),
        ('q2_6', '日常通知', {'notice_categories': ['daily']}),
        ('q2_7', '暂不需要', {}),
    ]
    assert set(CATALOG['catalogs']['topic_tags']) == {
        'competition', 'research', 'postgrad_recommendation', 'postgrad_exam', 'study_abroad', 'employment',
        'course', 'club', 'volunteer', 'social_practice', 'aid', 'campus_life',
    }


def test_profile_examples_use_real_identity_and_matching_questionnaire_selections():
    request, projection = example('A'), example('B')
    assert request['questionnaire_version'] == CATALOG['version']
    notice, community = projection['for_notices'], projection['for_community']
    assert notice['user_id'] == community['user_id']
    directory = json.loads((ROOT / 'backend/src/campus_backend/catalog/data/csu.json').read_text())
    assert notice['school_id'] == directory['school']['id']
    assert any(c['id'] == notice['college_id'] for c in directory['colleges'])
    assert any(m['id'] == notice['major_id'] and m['college_id'] == notice['college_id']
               for m in directory['majors'])
    mapped = {name: set() for name in CATALOG['catalogs']}
    for key, values in request['answers'].items():
        by_id = {o['id']: o for o in QUESTIONS[key]['options']}
        for value in values:
            for group, effects in by_id[value]['effects'].items():
                mapped[group].update(effects)
    for group, effects in mapped.items():
        assert effects == set((notice | community)[group])


def test_document_to_feed_to_card_preserves_version_and_competition_decision():
    doc, decision = example('C'), example('D')
    schema = json.loads((ROOT / 'backend/docs/collector/stage.schema.json').read_text())
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(doc)
    validate_artifact(doc, expected_stage='document')
    workbook = load_workbook(ROOT / '计算机学院--三类竞赛分类表单.xlsx', read_only=True, data_only=True)
    try:
        row, = [r for r in workbook['竞赛分类'].iter_rows(min_row=7, values_only=True)
                if r[0] == decision['contest_id']]
        assert set(decision['competition_matches']) == {
            key for key, cell in zip(('benefit', 'professional', 'broad'), row[3:6])
            if cell == '纳入'}
    finally:
        workbook.close()
    ref, card = example('E')['items'][0], example('F')['items'][0]
    for key in ('notice_id', 'content_version'):
        assert doc[key] == decision[key] == ref[key] == card[key]
    assert decision['category'] == ref['category'] == card['category']
    assert ref['decision_version'] == decision['version']
    assert card['category'] in example('B')['for_notices']['notice_categories']
    for key in ('title', 'source_name', 'source_url', 'published_at', 'body_status'):
        assert card[key] == doc['payload'][key]
    assert set(decision['evidence']) >= {doc['payload']['segments'][0]['location']}


def test_community_fixture_matches_author_tags_and_reader_preference():
    post, profile = example('G'), example('B')['for_community']
    assert set(post['topic_tags']) <= CATALOG['catalogs']['topic_tags'].keys()
    assert set(post['topic_tags']).intersection(profile['topic_tags'])
    assert post['post_type'] in profile['preferred_post_types']
    assert post['author_id'] != profile['user_id']


def test_delivery_links_and_github_table_columns():
    for doc in (GUIDE, RULES):
        content = doc.read_text()
        width = None
        for line in content.splitlines():
            if not line.startswith('|'):
                width = None
                continue
            columns = len(re.findall(r'(?<!\\)\|', line))
            if width is None:
                width = columns
            assert columns == width, line
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', content):
            parsed = urlsplit(target)
            if not parsed.scheme and parsed.path:
                assert (doc.parent / unquote(parsed.path)).exists(), (doc, target)
