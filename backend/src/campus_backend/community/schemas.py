"""Single public wire contract; private account fields never enter these models."""
from datetime import datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator

from campus_backend.core.versions import ExpectedVersion, Version
from campus_backend.questionnaire.catalog import load_questionnaire_catalog
from campus_backend.questionnaire.schemas import UNICODE_WHITE_SPACE

AVATAR_KEYS = tuple(f'campus_{index:02d}' for index in range(1, 13))
Identifier = Annotated[StrictStr, Field(min_length=1, max_length=128)]
PostType = Literal['help', 'answer']
Status = Literal['visible', 'pending', 'removed']


def clean_text(value: str, minimum: int, maximum: int) -> str:
    value = value.strip(UNICODE_WHITE_SPACE)
    if not minimum <= len(value) <= maximum or any(0xD800 <= ord(ch) <= 0xDFFF for ch in value):
        raise ValueError('文字长度或 Unicode 码点无效')
    return value


def topic_tags(value: list[str]) -> list[str]:
    tags = list(dict.fromkeys(value))
    if not 1 <= len(tags) <= 3 or any(tag not in load_questionnaire_catalog().catalogs['topic_tags'] for tag in tags):
        raise ValueError('请选择 1–3 个有效话题')
    return tags


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class PublicProfileUpdate(Input):
    nickname: StrictStr | None = None
    avatar_key: StrictStr | None = None

    @field_validator('nickname')
    @classmethod
    def nickname_value(cls, value):
        return clean_text(value, 0, 24) or None if value is not None else None

    @field_validator('avatar_key')
    @classmethod
    def avatar_value(cls, value):
        if value is not None and value not in AVATAR_KEYS:
            raise ValueError('请选择内置头像')
        return value


class PublicProfile(BaseModel):
    nickname: str | None
    avatar_key: str | None
    available_avatar_keys: list[str]


class PostCreate(Input):
    body: StrictStr
    topic_tags: list[StrictStr]
    post_type: PostType | None = None
    notice_id: Identifier | None = None
    contest_id: Identifier | None = None

    @field_validator('body')
    @classmethod
    def body_value(cls, value):
        return clean_text(value, 1, 2000)

    @field_validator('topic_tags')
    @classmethod
    def tags_value(cls, value):
        return topic_tags(value)


class PostUpdate(Input):
    expected_version: ExpectedVersion
    body: StrictStr = Field(default=None)
    topic_tags: list[StrictStr] = Field(default=None)
    post_type: PostType | None = None

    @field_validator('body')
    @classmethod
    def body_value(cls, value):
        return clean_text(value, 1, 2000)

    @field_validator('topic_tags')
    @classmethod
    def tags_value(cls, value):
        return topic_tags(value)


class CommentCreate(Input):
    body: StrictStr
    reply_to_comment_id: Identifier | None = None

    @field_validator('body')
    @classmethod
    def body_value(cls, value):
        return clean_text(value, 1, 500)


class ReportCreate(Input):
    target_type: Literal['post', 'comment']
    target_id: Identifier
    reason: StrictStr

    @field_validator('reason')
    @classmethod
    def reason_value(cls, value):
        return clean_text(value, 5, 200)


class LikeUpdate(Input):
    liked: StrictBool


class BookmarkUpdate(Input):
    bookmarked: StrictBool


class FollowUpdate(Input):
    following: StrictBool


class Author(BaseModel):
    author_id: str
    nickname: str
    avatar_key: str | None
    grade: int | None
    education_stage: str | None
    region_name: str | None


class Post(BaseModel):
    post_id: str
    author: Author
    body: str
    topic_tags: list[str]
    post_type: PostType | None
    notice_id: str | None
    contest_id: str | None
    notice_title: str | None
    contest_name: str | None
    status: Status
    created_at: datetime
    version: Version
    liked: bool
    like_count: int
    bookmarked: bool
    bookmark_count: int
    comment_count: int


class PreviewComment(BaseModel):
    """Deliberately compact preview, distinct from the full Comment author card."""
    comment_id: str
    author_id: str
    nickname: str
    body: str
    created_at: datetime


class PostCard(Post):
    preview_comments: list[PreviewComment]


class PostDetail(Post):
    """Comments use their separately paginated resource."""


class Comment(BaseModel):
    comment_id: str
    post_id: str
    author: Author
    body: str
    status: Status
    created_at: datetime
    reply_to_comment_id: str | None
    reply_to_nickname: str | None


class LikeView(BaseModel):
    post_id: str
    liked: bool
    like_count: int


class BookmarkView(BaseModel):
    post_id: str
    bookmarked: bool
    bookmark_count: int


class ReportView(BaseModel):
    report_id: str
    status: Literal['open']


class UserPage(Author):
    signature: str | None
    post_count: int
    follower_count: int
    following_count: int
    is_following: bool
    is_self: bool


class FollowView(BaseModel):
    user_id: str
    following: bool
    follower_count: int


Item = TypeVar('Item')


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    next_cursor: str | None
