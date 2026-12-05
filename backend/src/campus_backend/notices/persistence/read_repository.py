"""Per-account read state keyed to the notice across content versions."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from campus_backend.core.persistence import storage_errors, write_transaction

from .models import NoticeRead


class SQLAlchemyReadStore:
    def __init__(self, db: Session):
        self.db = db

    def states(self, user_id: str, notice_ids: Iterable[str]) -> dict[str, bool]:
        states = dict.fromkeys(notice_ids, False)
        if not states:
            return states
        statement = select(NoticeRead.notice_id, NoticeRead.read).where(
            NoticeRead.user_id == user_id, NoticeRead.notice_id.in_(list(states)),
        )
        with storage_errors():
            for notice_id, read in self.db.execute(statement):
                states[notice_id] = read
        return states

    @contextmanager
    def transaction(self) -> Iterator[SQLAlchemyReadStore]:
        with write_transaction(self.db):
            yield self

    def set(self, user_id: str, notice_id: str, read: bool, now: float) -> dict:
        """Write inside the caller's transaction after its visibility check."""
        row = self.db.get(NoticeRead, (user_id, notice_id))
        if row is None:
            if read:
                self.db.add(NoticeRead(user_id=user_id, notice_id=notice_id, read=True, updated_at=now))
        elif row.read != read:
            row.read = read
            row.updated_at = now
        return {'notice_id': notice_id, 'read': read}
