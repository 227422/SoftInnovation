"""Add publication links to read payloads without modifying collected artifacts."""
from sqlalchemy import select

from .models import NoticeSource


def source_ids_for(db, notice):
    ids = db.scalars(select(NoticeSource.source_id).where(NoticeSource.notice_id == notice.id))
    return sorted({notice.source_id, *ids} - {None, ''})


def with_source_ids(document, source_ids):
    if document is None:
        return None
    return document | {'payload': document['payload'] | {'source_ids': source_ids}}
