from sqlalchemy import JSON, Boolean, ForeignKeyConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from campus_backend.core.db import Base


class DecisionRow(Base):
    __tablename__ = 'notice_decisions'
    __table_args__ = (ForeignKeyConstraint(['notice_id', 'content_version'],
                                          ['notice_versions.notice_id', 'notice_versions.content_version']),)
    notice_id: Mapped[str] = mapped_column(String, primary_key=True)
    content_version: Mapped[str] = mapped_column(String, primary_key=True)
    decision: Mapped[dict] = mapped_column(JSON)
    topic: Mapped[list] = mapped_column(JSON)
    method: Mapped[str] = mapped_column(String)
    edition: Mapped[str | None] = mapped_column(String)
    corrected: Mapped[bool] = mapped_column(Boolean)


class PolicyRow(Base):
    __tablename__ = 'contest_policies'
    contest_id: Mapped[str] = mapped_column(String, primary_key=True)
    edition: Mapped[str] = mapped_column(String, primary_key=True)
    basis_key: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    record: Mapped[dict] = mapped_column(JSON)


class ChangeRow(Base):
    __tablename__ = 'notice_decision_changes'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    entry: Mapped[dict] = mapped_column(JSON)
