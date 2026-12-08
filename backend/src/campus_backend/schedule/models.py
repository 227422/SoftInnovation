"""Storage for independently merged contest editions and verified live nodes."""
from sqlalchemy import Float, ForeignKeyConstraint, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from campus_backend.core.db import Base


class LiveEdition(Base):
    __tablename__ = 'contest_live_editions'
    contest_id: Mapped[str] = mapped_column(String, primary_key=True)
    edition_key: Mapped[str] = mapped_column(String, primary_key=True)
    track_key: Mapped[str] = mapped_column(String, primary_key=True)
    edition_label: Mapped[str] = mapped_column(String)
    data_source: Mapped[str] = mapped_column(String)
    updated_at: Mapped[float] = mapped_column(Float)
    last_notice_id: Mapped[str | None] = mapped_column(String)


class LiveNode(Base):
    __tablename__ = 'contest_live_nodes'
    __table_args__ = (ForeignKeyConstraint(['contest_id', 'edition_key', 'track_key'],
        ['contest_live_editions.contest_id', 'contest_live_editions.edition_key',
         'contest_live_editions.track_key']),)
    contest_id: Mapped[str] = mapped_column(String, primary_key=True)
    edition_key: Mapped[str] = mapped_column(String, primary_key=True)
    track_key: Mapped[str] = mapped_column(String, primary_key=True)
    stage_type: Mapped[str] = mapped_column(String, primary_key=True)
    stage: Mapped[str] = mapped_column(String)
    start_at: Mapped[str | None] = mapped_column(String)
    end_at: Mapped[str | None] = mapped_column(String)
    precision: Mapped[str] = mapped_column(String)
    priority_rank: Mapped[int] = mapped_column(Integer)
    source_origin: Mapped[str] = mapped_column(String)
    source_notice_id: Mapped[str | None] = mapped_column(String, index=True)
    source_url: Mapped[str | None] = mapped_column(Text)
    evidence_quote: Mapped[str] = mapped_column(Text)
    published_at: Mapped[str] = mapped_column(String)
    extracted_at: Mapped[str] = mapped_column(String)
