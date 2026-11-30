"""Authenticated questionnaire reads and CSRF-protected partial saves."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header

from campus_backend.auth.dependencies import Principal, require_mutation, require_user
from campus_backend.providers import get_questionnaire_store

from .catalog import QuestionnaireCatalog, load_questionnaire_catalog
from .ports import QuestionnaireStore
from .schemas import QuestionnaireUpdate, QuestionnaireView
from .service import get_questionnaire, save_questionnaire

router = APIRouter(prefix="/v2/me/questionnaire", tags=["questionnaire"])


@router.get("", response_model=QuestionnaireView)
def read_questionnaire(
    principal: Annotated[Principal, Depends(require_user)],
    store: Annotated[QuestionnaireStore, Depends(get_questionnaire_store)],
    catalog: Annotated[QuestionnaireCatalog, Depends(load_questionnaire_catalog)],
):
    return get_questionnaire(store, catalog, principal.user_id)


@router.patch("", response_model=QuestionnaireView)
def update_questionnaire(
    payload: QuestionnaireUpdate,
    principal: Annotated[Principal, Depends(require_mutation)],
    store: Annotated[QuestionnaireStore, Depends(get_questionnaire_store)],
    catalog: Annotated[QuestionnaireCatalog, Depends(load_questionnaire_catalog)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
):
    return save_questionnaire(store, catalog, principal.user_id, payload, idempotency_key)
