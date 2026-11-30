from datetime import datetime

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (Index("ix_questions_metadata", "subject", "chapter", "clo", "bloom", "difficulty"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    cleaned_content: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    chapter: Mapped[str] = mapped_column(String(200), nullable=False)
    clo: Mapped[str] = mapped_column(String(120), nullable=False)
    bloom: Mapped[str] = mapped_column(Enum("REMEMBER", "UNDERSTAND", "APPLY", name="bloom_level"), nullable=False)
    difficulty: Mapped[str] = mapped_column(Enum("EASY", "MEDIUM", "HARD", name="difficulty_level"), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(768), nullable=False)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class DuplicateCheck(Base):
    __tablename__ = "duplicate_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int | None] = mapped_column(ForeignKey("questions.id", ondelete="SET NULL"))
    candidate_text: Mapped[str] = mapped_column(Text, nullable=False)
    matched_question_id: Mapped[int | None] = mapped_column(ForeignKey("questions.id", ondelete="SET NULL"))
    similarity: Mapped[float] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
