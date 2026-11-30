"""Authenticated questionnaire: versioned answers plus a display-only signature."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictStr
from typing_extensions import Self

from campus_backend.core.versions import ExpectedVersion, Version

OptionId = Annotated[StrictStr, Field(min_length=1, max_length=64)]
OptionIds = Annotated[list[OptionId], Field(max_length=32, json_schema_extra={"uniqueItems": True})]
Signature = Annotated[StrictStr, Field(max_length=120)]

QUESTION_IDS = tuple(f"q{index}" for index in range(1, 8))


class QuestionnaireUpdate(BaseModel):
    """Partial by question: omitted keys keep their stored answer.

    ``answers`` omitted entirely means "only touch the signature"; an explicit
    empty list clears that question. ``signature`` omitted keeps the old value,
    ``null`` clears it.
    """

    model_config = ConfigDict(extra="forbid")

    questionnaire_version: int
    expected_version: ExpectedVersion
    answers: dict[StrictStr, OptionIds] | None = None
    signature: Signature | None = None


class QuestionnaireView(BaseModel):
    questionnaire_version: int
    version: Version
    answers: dict[str, list[str]]
    signature: str | None

    @classmethod
    def empty(cls, questionnaire_version: int) -> Self:
        return cls(questionnaire_version=questionnaire_version, version=0,
                   answers={question: [] for question in QUESTION_IDS}, signature=None)
