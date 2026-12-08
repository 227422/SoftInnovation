"""Authenticated GET-only schedule contract."""
from typing import Annotated
from fastapi import APIRouter, Depends
from campus_backend.auth.dependencies import Principal, require_user
from campus_backend.providers import get_schedule_service
from .schemas import SchedulePage, ScheduleDetail
from .service import ScheduleService

router = APIRouter(prefix='/v2/me/schedule', tags=['schedule'])


@router.get('', response_model=SchedulePage)
def schedule(principal: Annotated[Principal, Depends(require_user)],
             service: Annotated[ScheduleService, Depends(get_schedule_service)],
             categories: str | None = None, starred_only: bool = False):
    return service.page(principal.user_id, categories=categories, starred_only=starred_only)


@router.get('/{contest_id}', response_model=ScheduleDetail)
def detail(contest_id: str, principal: Annotated[Principal, Depends(require_user)],
           service: Annotated[ScheduleService, Depends(get_schedule_service)]):
    return service.detail(principal.user_id, contest_id)
