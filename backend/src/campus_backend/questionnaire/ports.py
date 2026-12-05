"""Account-scoped questionnaire reads and atomic save/replay writes."""
from dataclasses import dataclass
from typing import ContextManager, Protocol

from campus_backend.profile.ports import ProfileRecord

from .schemas import QuestionnaireView


@dataclass(frozen=True)
class QuestionnaireReplay:
    request_hash: str
    result: QuestionnaireView


class QuestionnaireTransaction(Protocol):
    def get_profile(self, user_id: str) -> ProfileRecord | None: ...
    def get_replay(self, user_id: str, key: str) -> QuestionnaireReplay | None: ...
    def save_questionnaire(self, user_id: str, snapshot: QuestionnaireView, expected_version: int) -> bool: ...
    def add_replay(self, user_id: str, key: str, replay: QuestionnaireReplay) -> None: ...


class QuestionnaireStore(Protocol):
    def get_public_nickname(self, user_id: str) -> str | None: ...
    def get_questionnaire(self, user_id: str) -> QuestionnaireView | None: ...
    def transaction(self) -> ContextManager[QuestionnaireTransaction]: ...
