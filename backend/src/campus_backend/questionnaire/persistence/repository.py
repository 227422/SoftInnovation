"""Store questionnaire answers and their replay outcomes in one transaction."""
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy.orm import Session

from campus_backend.auth.persistence.repository import SQLAlchemyAuthStore
from campus_backend.profile.persistence.repository import SQLAlchemyProfileStore

from campus_backend.core.persistence import storage_errors, write_transaction

from ..ports import QuestionnaireReplay, QuestionnaireTransaction
from ..schemas import QuestionnaireView
from .models import QuestionnaireIdempotency, StudentQuestionnaire


class _SQLAlchemyQuestionnaireTransaction:
    def __init__(self, db: Session):
        self.db = db

    def get_profile(self, user_id: str):
        return SQLAlchemyProfileStore(self.db).get_profile(user_id)

    def get_replay(self, user_id: str, key: str) -> QuestionnaireReplay | None:
        row = self.db.get(QuestionnaireIdempotency, (user_id, key))
        if row is None:
            return None
        return QuestionnaireReplay(row.request_hash, QuestionnaireView.model_validate(row.result))

    def save_questionnaire(self, user_id: str, snapshot: QuestionnaireView, expected_version: int) -> bool:
        current = self.db.get(StudentQuestionnaire, user_id)
        actual_version = current.version if current is not None else 0
        if actual_version != expected_version:
            return False
        values = snapshot.model_dump()
        if current is None:
            self.db.add(StudentQuestionnaire(user_id=user_id, **values))
        else:
            for field, value in values.items():
                setattr(current, field, value)
        self.db.flush()
        return True

    def add_replay(self, user_id: str, key: str, replay: QuestionnaireReplay) -> None:
        self.db.add(QuestionnaireIdempotency(user_id=user_id, key=key, request_hash=replay.request_hash,
                                             result=replay.result.model_dump()))


class SQLAlchemyQuestionnaireStore:
    def __init__(self, db: Session):
        self.db = db

    def get_public_nickname(self, user_id: str) -> str | None:
        return SQLAlchemyAuthStore(self.db).get_public_nickname(user_id)

    def get_questionnaire(self, user_id: str) -> QuestionnaireView | None:
        with storage_errors():
            row = self.db.get(StudentQuestionnaire, user_id)
            if row is None:
                return None
            return QuestionnaireView.model_validate(row, from_attributes=True)

    @contextmanager
    def transaction(self) -> Iterator[QuestionnaireTransaction]:
        with write_transaction(self.db):
            yield _SQLAlchemyQuestionnaireTransaction(self.db)
