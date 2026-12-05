"""Validate a complete module 7 replacement before publishing it to student readers."""
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .categories import NoticeCategory
from .contests import is_known_contest
from .eligibility import _directory

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class WireValue(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Audience(WireValue):
    school_id: Text
    college_ids: list[Text]
    major_ids: list[Text]
    grades: list[Annotated[int, Field(ge=1, le=8)]]
    # Accept older correction callers; always emit the new dimension on output.
    admission_years: list[Annotated[int, Field(ge=1900, le=2100)]] = Field(default_factory=list)

    @model_validator(mode='after')
    def known_catalog_ids(self) -> Self:
        colleges, majors = _directory()
        available = {m['id'] for m in majors if not self.college_ids or m['college_id'] in self.college_ids}
        if (self.school_id != 'csu' or not set(self.college_ids) <= set(colleges.values())
                or not set(self.major_ids) <= available):
            raise ValueError('适用对象与中南大学目录不一致')
        return self


class Replacement(WireValue):
    notice_id: Text
    content_version: Text
    admission: Literal['eligible', 'excluded', 'review']
    category: NoticeCategory | None
    contest_id: Text | None
    contest_policy: Literal['confirmed', 'unverified', 'not_applicable']
    competition_matches: list[Literal['benefit', 'professional', 'broad']]
    audience: list[Audience] | None
    open_state: Literal['open', 'closed', 'unknown']
    closes_at: str | None
    reason: Text
    evidence: list[Text]

    @model_validator(mode='after')
    def consistent_decision(self) -> Self:
        if (self.admission == 'eligible') != (self.category is not None):
            raise ValueError('准入与分类不一致')
        if (self.category == 'competition') == (self.contest_policy == 'not_applicable'):
            raise ValueError('竞赛认定不适用于当前分类')
        if self.contest_id is not None and (self.category != 'competition' or not is_known_contest(self.contest_id)):
            raise ValueError('无效的竞赛行号')
        if self.contest_policy == 'confirmed' and self.contest_id is None:
            raise ValueError('确认政策需要赛事行号')
        if (self.competition_matches and self.contest_policy != 'confirmed'
                or len(set(self.competition_matches)) != len(self.competition_matches)):
            raise ValueError('方向匹配与政策状态不一致')
        if self.closes_at is not None and datetime.fromisoformat(self.closes_at).utcoffset() is None:
            raise ValueError('截止时间必须带时区')
        return self
