import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Student(Base):
    __tablename__ = "students"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Local Student")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    settings: Mapped["StudentSettings | None"] = relationship(
        back_populates="student",
        uselist=False,
        passive_deletes=True,
    )


class StudentSettings(Base):
    __tablename__ = "student_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    student_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    theme: Mapped[str] = mapped_column(String(16), nullable=False, default="light")
    preferred_explanation_style: Mapped[str] = mapped_column(String(32), nullable=False, default="balanced")
    preferred_difficulty: Mapped[str] = mapped_column(String(32), nullable=False, default="beginner")
    preferred_language: Mapped[str] = mapped_column(String(16), nullable=False, default="python")
    workspace_dir: Mapped[str | None] = mapped_column(String(512), nullable=True)
    backup_dir: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    student: Mapped["Student"] = relationship(back_populates="settings")
