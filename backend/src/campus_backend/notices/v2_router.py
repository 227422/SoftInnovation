"""Authenticated v2 reading routes; user IDs always come from the session."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, Query
from campus_backend.auth.dependencies import Principal, require_mutation, require_user
from campus_backend.core.errors import AppError
from campus_backend.providers import get_notice_reader
from .schemas import Detail, NoticePage, ReadUpdate, ReadView
from .v2_service import NoticeReader

router = APIRouter(prefix='/v2/me/notices', tags=['notices-v2'])


@router.get('', response_model=NoticePage)
def feed(principal: Annotated[Principal, Depends(require_user)],
         reader: Annotated[NoticeReader, Depends(get_notice_reader)],
         view: Literal['subscribed', 'browse', 'following'] = 'subscribed',
         category: Literal['competition', 'further_study', 'employment', 'daily'] | None = None,
         cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20,
         q4_match: str | None = None, contest_badge: Literal['confirmed', 'unverified'] | None = None):
    if q4_match is not None and q4_match != 'true':
        raise AppError(422, 'validation_error', 'q4_match 仅支持 true，省略表示不限')
    return reader.page(principal.user_id, view=view, category=category, cursor=cursor, limit=limit,
                       q4_match=True if q4_match is not None else None, contest_badge=contest_badge)


@router.get('/{notice_id}', response_model=Detail)
def detail(notice_id: str, principal: Annotated[Principal, Depends(require_user)],
           reader: Annotated[NoticeReader, Depends(get_notice_reader)]):
    return reader.detail(principal.user_id, notice_id)


@router.put('/{notice_id}/read', response_model=ReadView)
def set_read(notice_id: str, payload: ReadUpdate,
             principal: Annotated[Principal, Depends(require_mutation)],
             reader: Annotated[NoticeReader, Depends(get_notice_reader)]):
    return reader.set_read(principal.user_id, notice_id, payload.read)
