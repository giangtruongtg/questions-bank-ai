from datetime import datetime

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Subject(Base):
    __tablename__ = "subjects"

    code: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        Index(
            "ix_questions_metadata",
            "subject",
            "chapter",
            "clo",
            "bloom",
            "difficulty",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_type: Mapped[str] = mapped_column(String(24), nullable=False, default="ESSAY")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    cleaned_content: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(
        String(120), ForeignKey("subjects.code", ondelete="RESTRICT"), nullable=False, index=True
    )
    subject_info: Mapped[Subject] = relationship()
    chapter: Mapped[str | None] = mapped_column(String(200), nullable=True)
    clo: Mapped[str | None] = mapped_column(String(120), nullable=True)
    bloom: Mapped[str | None] = mapped_column(
        Enum("REMEMBER", "UNDERSTAND", "APPLY", "APPLY_HIGH", name="bloom_level"),
        nullable=True,
    )
    difficulty: Mapped[str | None] = mapped_column(
        Enum("EASY", "MEDIUM", "HARD", name="difficulty_level"),
        nullable=True,
    )
    embedding: Mapped[list[float]] = mapped_column(VECTOR(768), nullable=False)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    based_on_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    options: Mapped[list["QuestionOption"]] = relationship(
        back_populates="question", cascade="all, delete-orphan", order_by="QuestionOption.position"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    @property
    def subject_name(self) -> str:
        return self.subject_info.name


class QuestionOption(Base):
    __tablename__ = "question_options"
    __table_args__ = (
        CheckConstraint("position BETWEEN 1 AND 4", name="ck_question_option_position"),
        Index("uq_question_option_position", "question_id", "position", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(1), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    question: Mapped[Question] = relationship(back_populates="options")


class DuplicateCheck(Base):
    __tablename__ = "duplicate_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL")
    )
    candidate_text: Mapped[str] = mapped_column(Text, nullable=False)
    matched_question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL")
    )
    similarity: Mapped[float] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
