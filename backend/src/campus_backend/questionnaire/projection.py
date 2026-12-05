"""Turn stored answers into the two projections other modules read.

Notifications read only Q2 (categories) and Q4 (competition preferences);
the community reads topic tags and post-type leanings.  Q8 never leaks here.
"""
from .catalog import OVERRIDE_GROUPS, QuestionnaireCatalog


def _selected(catalog: QuestionnaireCatalog, answers: dict[str, list[str]], question_id: str):
    question = catalog.question(question_id)
    if question is None:
        return []
    return [question.options[option_id] for option_id in answers.get(question_id, [])
            if option_id in question.options]


def _effects(catalog: QuestionnaireCatalog, answers: dict[str, list[str]], group: str) -> list[str]:
    values: list[str] = []
    for question in catalog.questions.values():
        for option in _selected(catalog, answers, question.id):
            values.extend(option.effects.get(group, ()))
    return values


def project(catalog: QuestionnaireCatalog, answers: dict[str, list[str]], identity: dict) -> dict:
    notice_categories = list(dict.fromkeys(_effects(catalog, answers, 'notice_categories')))
    competition_preferences = list(dict.fromkeys(_effects(catalog, answers, 'competition_preferences')))
    preferred_post_types = list(dict.fromkeys(_effects(catalog, answers, 'preferred_post_types')))

    tags = list(dict.fromkeys(_effects(catalog, answers, 'topic_tags')))
    # A later answer replaces the guess Q3 made for that group; skipping it keeps Q3's.
    for question_id, group in OVERRIDE_GROUPS.items():
        if not answers.get(question_id) or (question_id == 'q6' and not
                set(answers[question_id]).intersection(('q6_1', 'q6_2', 'q6_3', 'q6_4'))):
            continue
        replacements = list(dict.fromkeys(_effects(catalog, {question_id: answers[question_id]}, 'topic_tags')))
        tags = [tag for tag in tags if tag not in group]
        tags.extend(tag for tag in replacements if tag not in tags)

    return {
        'for_notices': {
            'user_id': identity.get('user_id'),
            'school_id': identity.get('school_id'),
            'college_id': identity.get('college_id'),
            'major_id': identity.get('major_id'),
            'grade': identity.get('grade'),
            'admission_year': identity.get('admission_year'),
            'notice_categories': notice_categories,
            'competition_preferences': competition_preferences,
        },
        'for_community': {
            'user_id': identity.get('user_id'),
            'topic_tags': tags,
            'preferred_post_types': preferred_post_types,
        },
    }
