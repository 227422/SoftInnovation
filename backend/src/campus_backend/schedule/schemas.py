"""Public field names mirror the schedule-v1 handoff exactly."""
from typing import Any, Literal
from pydantic import BaseModel

Category = Literal['benefit', 'professional', 'broad']


class Policy(BaseModel):
    status: Literal['confirmed', 'unverified']
    bonus_summary: str
    disclaimer: str


class RegistrationAndTeam(BaseModel):
    team_size: str
    registration_mode: str
    prerequisites: str


class LiveNodeView(BaseModel):
    stage: str
    stage_type: Literal['registration','school_round','preliminary','semifinal','final','exam','other']
    track_key: str
    start_at: str | None
    end_at: str | None
    is_active: bool
    days_left: int | None
    source_origin: Literal['manual_override','campus_official','contest_official','live_regex']
    source_notice_id: str | None
    evidence_quote: str


class TypicalSpan(BaseModel):
    label: str
    start_mmdd: str
    end_mmdd: str
    kind: str


class QQGroup(BaseModel):
    name: str
    qq: str


class ScheduleItem(BaseModel):
    contest_id: str
    name: str
    short_name: str
    categories: list[Category]
    stars: int | None
    tier: Literal['featured','standard']
    user_note: str | None
    overview: str
    policy: Policy
    registration_and_team: RegistrationAndTeam
    schedule_source: Literal['live_llm','live_regex','historical_baseline']
    edition_label: str | None
    flame_level: Literal['intense','medium','mild','none']
    next_deadline_at: str | None
    next_deadline_label: str | None
    days_until_deadline: int | None
    primary_anchor_month: int
    past_period_summary: str
    key_nodes_summary: str
    live_nodes: list[LiveNodeView]
    typical_spans: list[TypicalSpan]
    homepage_url: str
    notice_board_url: str
    qq_groups: list[QQGroup]
    tips: list[str]
    related_notice_count: int
    latest_notice_id: str | None
    related_post_count: int


class SchedulePage(BaseModel):
    as_of: str
    user_preferences: list[Category]
    categories_applied: list[Category]
    urgent_items: list[str]
    items: list[ScheduleItem]


class RelatedNotice(BaseModel):
    notice_id: str
    title: str
    published_at: str | None
    source_name: str
    source_url: str


class ScheduleDetail(ScheduleItem):
    observed_history: dict[str, Any] | None
    related_notices: list[RelatedNotice]
    archive_guide: dict[str, Any]
