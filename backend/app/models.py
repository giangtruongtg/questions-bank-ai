from datetime import date, datetime
from uuid import uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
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
        String(120),
        ForeignKey("subjects.code", ondelete="RESTRICT"),
        nullable=False,
        index=True,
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
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    clone_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    options: Mapped[list["QuestionOption"]] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        order_by="QuestionOption.position",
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


class QuestionEmbeddingChunk(Base):
    __tablename__ = "question_embedding_chunks"
    __table_args__ = (
        UniqueConstraint("question_id", "chunk_index", name="uq_question_embedding_chunk"),
        Index("ix_question_embedding_chunks_question_id", "question_id"),
        Index(
            "ix_question_embedding_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(768), nullable=False)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)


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


class ExamBatch(Base):
    __tablename__ = "exam_batches"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    subject: Mapped[str] = mapped_column(
        String(120),
        ForeignKey("subjects.code", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    academic_year: Mapped[str] = mapped_column(String(20), nullable=False)
    blueprint: Mapped[dict] = mapped_column(JSON, nullable=False)
    overlap_limit_mcq: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    random_seed: Mapped[str] = mapped_column(String(64), nullable=False)
    session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey(
            "exam_sessions.id",
            ondelete="RESTRICT",
            name="fk_exam_batches_session_id",
        ),
        nullable=True,
        index=True,
    )
    exam_date: Mapped[date | None] = mapped_column(nullable=True)
    shift_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    policy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class ExamVariant(Base):
    __tablename__ = "exam_variants"
    __table_args__ = (
        UniqueConstraint("batch_id", "code", name="uq_exam_variant_batch_code"),
        CheckConstraint("status IN ('DRAFT','RELEASED','DISCARDED')", name="ck_exam_variant_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("exam_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    # Snapshot preserves the exact question and answer version used in this exam.
    question_snapshot: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="DRAFT", server_default="DRAFT")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    generation_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class ExamSession(Base):
    __tablename__ = "exam_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    subject: Mapped[str] = mapped_column(
        String(120), ForeignKey("subjects.code", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    academic_year: Mapped[str] = mapped_column(String(20), nullable=False)
    starts_on: Mapped[date] = mapped_column(nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ExamVariantQuestion(Base):
    __tablename__ = "exam_variant_questions"
    __table_args__ = (
        UniqueConstraint("variant_id", "number", name="uq_exam_variant_question_number"),
        UniqueConstraint("variant_id", "overlap_key", name="uq_exam_variant_question_overlap"),
        Index("ix_exam_variant_questions_overlap_key", "overlap_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    variant_id: Mapped[int] = mapped_column(
        ForeignKey("exam_variants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    question_type: Mapped[str] = mapped_column(String(24), nullable=False)
    chapter: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bloom: Mapped[str | None] = mapped_column(String(24), nullable=True)
    difficulty: Mapped[str | None] = mapped_column(String(24), nullable=True)
    overlap_key: Mapped[str] = mapped_column(String(80), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class QuestionBankUnlock(Base):
    __tablename__ = "question_bank_unlocks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject: Mapped[str] = mapped_column(
        String(120), ForeignKey("subjects.code", ondelete="RESTRICT"), nullable=False, index=True
    )
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="HARD", server_default="HARD")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    performed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
