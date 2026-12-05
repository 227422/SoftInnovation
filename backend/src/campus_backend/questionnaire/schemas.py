"""Authenticated questionnaire: versioned answers plus a display-only signature."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator
from typing_extensions import Self

from campus_backend.core.versions import ExpectedVersion, Version

OptionId = Annotated[StrictStr, Field(min_length=1, max_length=64)]
OptionIds = Annotated[list[OptionId], Field(max_length=32, json_schema_extra={"uniqueItems": True})]
# Python str.strip() also strips U+001C–001F; the contract excludes those.
UNICODE_WHITE_SPACE = ('\u0009\u000a\u000b\u000c\u000d\u0020\u0085\u00a0\u1680'
                       '\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a'
                       '\u2028\u2029\u202f\u205f\u3000')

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
    signature: StrictStr | None = None

    @field_validator('signature')
    @classmethod
    def normalize_signature(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip(UNICODE_WHITE_SPACE)
        if len(value) > 60:
            raise ValueError('签名最多 60 个 Unicode 码点')
        return value or None


class QuestionnaireView(BaseModel):
    questionnaire_version: int
    version: Version
    answers: dict[str, list[str]]
    signature: str | None

    @classmethod
    def empty(cls, questionnaire_version: int) -> Self:
        return cls(questionnaire_version=questionnaire_version, version=0,
                   answers={question: [] for question in QUESTION_IDS}, signature=None)
