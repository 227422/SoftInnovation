"""Exercise the handoff examples against the actual inputs given to each team."""
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from jsonschema import Draft202012Validator, FormatChecker

from campus_backend.community.schemas import Post
from campus_backend.core.artifacts import validate_artifact
from campus_backend.schedule.catalog import entries_by_id
from campus_backend.schedule.schemas import (
    LiveNodeView, Policy, QQGroup, RegistrationAndTeam, RelatedNotice,
    ScheduleDetail, ScheduleItem, SchedulePage, TypicalSpan,
)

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
    entry = entries_by_id()[decision['contest_id']]
    matches = decision['competition_matches']
    assert len(matches) == len(set(matches))
    assert set(matches) == set(entry['categories'])
    ref, card = example('E')['items'][0], example('F')['items'][0]
    for key in ('notice_id', 'content_version'):
        assert doc[key] == decision[key] == ref[key] == card[key]
    assert decision['category'] == ref['category'] == card['category']
    assert ref['decision_version'] == decision['version']
    assert card['category'] in example('B')['for_notices']['notice_categories']
    for key in ('title', 'source_name', 'source_url', 'published_at', 'body_status'):
        assert card[key] == doc['payload'][key]
    assert set(decision['evidence']) >= {doc['payload']['segments'][0]['location']}


def test_schedule_documented_response_fields_match_both_get_interfaces():
    contract = GUIDE.read_text().split('## 8 个性化日程表', 1)[1]
    models = {
        'SchedulePage': SchedulePage, 'ScheduleItem': ScheduleItem, 'Policy': Policy,
        'RegistrationAndTeam': RegistrationAndTeam, 'LiveNode': LiveNodeView,
        'TypicalSpan': TypicalSpan, 'QQGroup': QQGroup, 'RelatedNotice': RelatedNotice,
    }
    for name, model in models.items():
        description = re.search(rf'^{name} \{{([^}}]+)\}}', contract, re.M)[1]
        assert set(re.findall(r'([a-z_]+):', description)) == set(model.model_fields)
    detail_description = re.search(r'^ScheduleDetail = ScheduleItem \+ \{([^}]+)\}', contract, re.M)[1]
    assert set(re.findall(r'([a-z_]+):', detail_description)) == (
        set(ScheduleDetail.model_fields) - set(ScheduleItem.model_fields)
    )


def test_community_fixture_matches_author_tags_and_reader_preference():
    post, profile = Post.model_validate(example('G')), example('B')['for_community']
    assert set(post.topic_tags) <= CATALOG['catalogs']['topic_tags'].keys()
    assert set(post.topic_tags).intersection(profile['topic_tags'])
    assert post.post_type in profile['preferred_post_types']
    assert post.author.author_id != profile['user_id']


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


def test_questionnaire_target_rules_and_signature_metadata():
    options = {o['id']: o for q in QUESTIONS.values() for o in q.get('options', [])}
    assert options['q3_1']['effects'] == {'topic_tags': [
        'postgrad_recommendation', 'postgrad_exam', 'study_abroad']}
    assert options['q3_5']['effects'] == {}
    assert options['q5_3']['effects'] == options['q6_5']['effects'] == {}
    assert 'q6_5' in CATALOG['rules']['topic_override']
    assert 'q5_3' in CATALOG['rules']['topic_override']
    signature = QUESTIONS['q8']
    assert signature['max_length'] == 60
    assert signature['length_unit'] == 'unicode_code_point'
    assert signature['trim_whitespace'] is True
    assert signature['whitespace_rule'] == 'Unicode_White_Space'
    assert signature['blank_as_null'] is True
    assert CATALOG['intro']['required_identity'] == ['school_id', 'college_id', 'major_id', 'grade']
    assert '422 profile_incomplete' in CATALOG['intro']['profile_gate']


def test_identity_handoff_separates_grade_and_admission_year():
    identity = example('B')['for_notices']
    assert 1 <= identity['grade'] <= 8
    assert 'admission_year' in identity
    assert identity['admission_year'] is None or 1900 <= identity['admission_year'] <= 2100
    for audience in example('D')['audience']:
        assert set(audience) == {'school_id', 'college_ids', 'major_ids', 'grades', 'admission_years'}
        assert all(1 <= grade <= 8 for grade in audience['grades'])
        assert all(1900 <= year <= 2100 for year in audience['admission_years'])
    guide = GUIDE.read_text()
    assert 'admission_year:int|null' in guide
    assert 'admission_year ↔ admission_years' in guide
    assert 'App 订阅与浏览放行；系统强提醒暂缓不推' in guide


def test_card_preserves_college_badge_and_q4_hint_without_read_lock():
    ref, card = example('E')['items'][0], example('F')['items'][0]
    assert ref['contest_badge'] == card['contest_badge']
    badge = card['contest_badge']
    assert set(badge) == {'college_id', 'contest_id', 'status', 'label'}
    assert badge['college_id'] == example('B')['for_notices']['college_id']
    assert badge['contest_id'] == example('D')['contest_id']
    assert badge['label'] == {'confirmed': '本院已核实', 'unverified': '在册待核'}[badge['status']]
    assert ref['q4_match'] is card['q4_match'] is True
    assert card['read'] is False
    assert 'read_version' not in card
    assert card['follow_version'] == 0
    read_row = next(line for line in GUIDE.read_text().splitlines() if line.startswith('| 标记已读或未读'))
    assert '提交 `{read:bool}` → `{notice_id:string,read:bool}`' in read_row


def test_community_fixture_includes_public_nickname_and_comment_count():
    post = example('G')
    author = post['author']
    assert author['nickname'] == '校园同学'
    assert set(author) == {'author_id', 'nickname', 'avatar_key', 'grade', 'education_stage', 'region_name'}
    assert {'email', 'author_id', 'nickname'}.isdisjoint(post)
    assert post['comment_count'] == 0
    assert post['status'] == 'visible'
    guide = GUIDE.read_text()
    assert 'cursor,limit,topic_tag,post_type' in guide
    assert 'author_id:string,nickname:string,signature:string|null' in guide
    assert 'comment_id,post_id,author,body,status,created_at,reply_to_comment_id,reply_to_nickname' in guide


def test_notice_ref_and_card_preserve_explicit_deadline_from_decision():
    decision, ref, card = example('D'), example('E')['items'][0], example('F')['items'][0]
    for field in ('open_state', 'closes_at'):
        assert decision[field] == ref[field] == card[field]
    assert card['closes_at'] == '2026-12-03T17:00:00+08:00'
