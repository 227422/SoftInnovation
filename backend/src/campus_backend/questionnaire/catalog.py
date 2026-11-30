"""Questionnaire catalog: questions, options and their effects."""
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data' / 'catalog.json'

# Q3 gives a first guess; a later answer in the same group replaces it.
OVERRIDE_GROUPS = {
    'q5': ('research',),
    'q6': ('postgrad_recommendation', 'postgrad_exam', 'study_abroad', 'employment'),
    'q7': ('course', 'club', 'volunteer', 'social_practice', 'aid', 'campus_life'),
}


@dataclass(frozen=True)
class Option:
    id: str
    text: str
    effects: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    single: bool
    options: dict[str, Option]
    exclusive: frozenset[str]


class QuestionnaireCatalog:
    def __init__(self, payload: dict):
        self.payload = payload
        self.version = int(payload['version'])
        self.catalogs = {name: dict(values) for name, values in payload['catalogs'].items()}
        self.questions: dict[str, Question] = {}
        for raw in payload['questions']:
            if raw.get('mode') == 'text':
                continue
            options = {}
            for item in raw.get('options', []):
                effects = {group: tuple(values) for group, values in item.get('effects', {}).items()}
                options[item['id']] = Option(item['id'], item.get('text', ''), effects)
            self.questions[raw['id']] = Question(
                id=raw['id'], text=raw.get('text', ''), single=raw.get('mode') == 'single',
                options=options, exclusive=frozenset(raw.get('exclusive') or ()),
            )

    def question(self, question_id: str) -> Question | None:
        return self.questions.get(question_id)

    def signature_question(self) -> dict:
        return next(item for item in self.payload['questions'] if item.get('mode') == 'text')

    def text_options(self) -> dict[str, list[str]]:
        """Readable option labels, used by the app to render the questionnaire."""
        result = {}
        for raw in self.payload['questions']:
            if raw.get('mode') == 'text':
                continue
            result[raw['id']] = [{'id': option['id'], 'text': option.get('text', '')}
                                 for option in raw.get('options', [])]
        return result


@lru_cache(maxsize=1)
def load_questionnaire_catalog() -> QuestionnaireCatalog:
    return QuestionnaireCatalog(json.loads(DATA.read_text(encoding='utf-8')))
