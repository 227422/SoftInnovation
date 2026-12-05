"""The v2 notice wire contract; read state deliberately has no version."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, StrictBool


class ContestBadge(BaseModel):
    college_id: str
    contest_id: str
    status: Literal['confirmed', 'unverified']
    label: str


class Card(BaseModel):
    notice_id: str
    content_version: str
    category: Literal['competition', 'further_study', 'employment', 'daily']
    title: str
    source_name: str
    source_url: str
    published_at: str | None
    body_status: Literal['complete', 'partial', 'title_only']
    updating: bool
    starred: bool
    follow_version: int
    read: bool
    contest_badge: ContestBadge | None
    q4_match: bool
    open_state: Literal['open', 'closed', 'unknown']
    closes_at: str | None


class NoticePage(BaseModel):
    items: list[Card]
    next_cursor: str | None


class Attachment(BaseModel):
    filename: str
    url: str
    status: Literal['available', 'unavailable']


class Detail(Card):
    content: str
    assets: list[Attachment]
    access_reason: str | None


class ReadUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    read: StrictBool


class ReadView(BaseModel):
    notice_id: str
    read: bool
