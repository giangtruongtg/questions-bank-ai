from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Bloom(str, Enum):
    REMEMBER = "REMEMBER"
    UNDERSTAND = "UNDERSTAND"
    APPLY = "APPLY"
    APPLY_HIGH = "APPLY_HIGH"


class QuestionImportPreviewRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    file_name: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1)

    @field_validator("subject", "file_name", mode="before")
    @classmethod
    def strip_import_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class QuestionImportCommitRequest(BaseModel):
    preview_id: str = Field(min_length=16, max_length=100)
    row_numbers: list[int] = Field(min_length=1, max_length=1000)

    @field_validator("row_numbers")
    @classmethod
    def unique_row_numbers(cls, value: list[int]) -> list[int]:
        if len(value) != len(set(value)):
            raise ValueError("Danh sách dòng được chọn có dòng trùng.")
        return value


class Difficulty(str, Enum):
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"


class QuestionType(str, Enum):
    MULTIPLE_CHOICE = "MULTIPLE_CHOICE"
    ESSAY = "ESSAY"


class SubjectCreate(BaseModel):
    code: str = Field(min_length=2, max_length=20, pattern="^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class SubjectOut(BaseModel):
    code: str
    name: str


class QuestionOptionCreate(BaseModel):
    label: str = Field(pattern="^[A-D]$")
    content: str = Field(min_length=1, max_length=5000)
    is_correct: bool = False

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class QuestionOptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    label: str
    content: str
    is_correct: bool


class QuestionCreate(BaseModel):
    content: str = Field(min_length=5, max_length=20000)
    subject: str = Field(min_length=1, max_length=120)
    question_type: QuestionType
    chapter: str | None = Field(default=None, max_length=200)
    clo: str | None = Field(default=None, max_length=120)
    bloom: Bloom | None = None
    difficulty: Difficulty | None = None
    answer: str | None = Field(default=None, max_length=20000)
    based_on_id: int | None = Field(default=None, gt=0)
    options: list[QuestionOptionOut] = Field(default_factory=list)

    @field_validator("content", "subject", "chapter", "clo", "answer", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_answer_shape(self) -> "QuestionCreate":
        if self.question_type is QuestionType.MULTIPLE_CHOICE:
            if self.answer and self.answer.strip():
                raise ValueError("Câu trắc nghiệm dùng lựa chọn được đánh dấu đúng làm đáp án.")
            labels = [option.label for option in self.options]
            if sorted(labels) != ["A", "B", "C", "D"]:
                raise ValueError("Câu trắc nghiệm cần đủ bốn lựa chọn A, B, C, D.")
            if sum(option.is_correct for option in self.options) != 1:
                raise ValueError("Hãy đánh dấu chính xác một đáp án đúng.")
        elif not self.answer or not self.answer.strip():
            raise ValueError("Câu tự luận cần có đáp án tham khảo.")
        elif self.options:
            raise ValueError("Câu tự luận không nhận các lựa chọn A–D.")
        return self


class DuplicateRequest(BaseModel):
    content: str = Field(min_length=5, max_length=20000)
    subject: str = Field(min_length=1, max_length=120)
    exclude_id: int | None = None

    @field_validator("content", "subject", mode="before")
    @classmethod
    def strip_required_text(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=20000)
    subject: str | None = Field(default=None, max_length=120)
    chapter: str | None = Field(default=None, max_length=200)
    clo: str | None = Field(default=None, max_length=120)
    bloom: Bloom | None = None
    difficulty: Difficulty | None = None
    limit: int = Field(default=20, ge=1, le=20)

    @field_validator("query", mode="before")
    @classmethod
    def strip_query(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("subject", "chapter", "clo", mode="before")
    @classmethod
    def strip_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    content: str
    question_type: QuestionType
    subject: str
    subject_name: str
    chapter: str | None
    clo: str | None
    bloom: Bloom | None
    difficulty: Difficulty | None
    answer: str | None
    based_on_id: int | None
    options: list[QuestionOptionOut] = Field(default_factory=list)
    created_at: datetime


class MatchOut(QuestionOut):
    similarity: float
    relevance: float
    relation: str


class DuplicateOut(BaseModel):
    threshold: float
    matches: list[MatchOut]


class ExamBatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=120)
    academic_year: str = Field(min_length=4, max_length=20)
    session_id: str | None = Field(default=None, max_length=36)
    exam_date: date | None = None
    shift_label: str | None = Field(default=None, max_length=40)

    mcq_count: int = Field(default=40, ge=1, le=100)
    mcq_bloom: dict[Bloom, int] = Field(
        default_factory=lambda: {
            Bloom.REMEMBER: 14,
            Bloom.UNDERSTAND: 26,
        }
    )
    mcq_difficulty: dict[Difficulty, int] = Field(
        default_factory=lambda: {
            Difficulty.EASY: 11,
            Difficulty.MEDIUM: 29,
        }
    )

    essay_count: int = Field(default=2, ge=0, le=20)
    essay_bloom: dict[Bloom, int] = Field(
        default_factory=lambda: {
            Bloom.APPLY: 1,
            Bloom.UNDERSTAND: 1,
        }
    )
    essay_difficulty: dict[Difficulty, int] = Field(
        default_factory=lambda: {
            Difficulty.MEDIUM: 2,
        }
    )

    overlap_limit_mcq: int = Field(default=10, ge=0, le=100)
    duration_minutes: int = Field(default=90, ge=10, le=300)
    total_points: float = Field(default=10, gt=0, le=100)

    @field_validator("session_id", "shift_label", mode="before")
    @classmethod
    def strip_optional_batch_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator(
        "mcq_bloom",
        "mcq_difficulty",
        "essay_bloom",
        "essay_difficulty",
    )
    @classmethod
    def quota_values_must_be_nonnegative(cls, value: dict[Enum, int]) -> dict[Enum, int]:
        if any(count < 0 for count in value.values()):
            raise ValueError("Số lượng trong ma trận không được âm.")
        return value

    @model_validator(mode="after")
    def validate_exam_matrix(self) -> "ExamBatchCreate":
        if sum(self.mcq_bloom.values()) != self.mcq_count:
            raise ValueError("Tổng phân bổ Bloom trắc nghiệm phải bằng mcq_count.")
        if sum(self.mcq_difficulty.values()) != self.mcq_count:
            raise ValueError("Tổng phân bổ độ khó trắc nghiệm phải bằng mcq_count.")
        if sum(self.essay_bloom.values()) != self.essay_count:
            raise ValueError("Tổng phân bổ Bloom tự luận phải bằng essay_count.")
        if sum(self.essay_difficulty.values()) != self.essay_count:
            raise ValueError("Tổng phân bổ độ khó tự luận phải bằng essay_count.")
        if self.overlap_limit_mcq >= self.mcq_count:
            raise ValueError("Số câu trùng tối đa phải nhỏ hơn số câu trắc nghiệm.")
        return self


class ExamCellLock(BaseModel):
    chapter: str = Field(min_length=1, max_length=200)
    bloom: Bloom
    difficulty: Difficulty
    count: int = Field(ge=0, le=100)

    @field_validator("chapter", mode="before")
    @classmethod
    def normalize_chapter(cls, value: object) -> object:
        return " ".join(value.split()) if isinstance(value, str) else value


class ExamMatrixProposeRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    question_type: QuestionType
    exclude_templates: bool = True
    total: int = Field(ge=1, le=200)
    exam_total: int | None = Field(default=None, ge=1, le=220)
    chapters: dict[str, int] | None = None
    bloom: dict[Bloom, int] | None = None
    difficulty: dict[Difficulty, int] | None = None
    locks: list[ExamCellLock] = Field(default_factory=list)
    planned_variants: int = Field(default=1, ge=1, le=200)
    overlap_limit: int = Field(default=5, ge=0, le=200)

    @model_validator(mode="after")
    def validate_quotas(self) -> "ExamMatrixProposeRequest":
        if self.exam_total is not None and self.exam_total < self.total:
            raise ValueError("exam_total không thể nhỏ hơn total của loại câu này.")
        for name in ("chapters", "bloom", "difficulty"):
            quota = getattr(self, name)
            if quota is not None and (
                any(value < 0 for value in quota.values())
                or sum(quota.values()) != self.total
            ):
                raise ValueError(f"Phân bổ {name} phải không âm và có tổng bằng total.")
        if self.chapters is not None:
            normalized_chapters = [" ".join(chapter.split()).casefold() for chapter in self.chapters]
            if len(normalized_chapters) != len(set(normalized_chapters)):
                raise ValueError("Danh sách phân bổ chương có tên bị lặp sau khi chuẩn hóa.")
        lock_keys = [
            (" ".join(lock.chapter.split()).casefold(), lock.bloom, lock.difficulty)
            for lock in self.locks
        ]
        if len(lock_keys) != len(set(lock_keys)):
            raise ValueError("Danh sách ô khóa có ô bị lặp.")
        return self


class ExamSessionCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    academic_year: str = Field(min_length=4, max_length=20)
    starts_on: date


class ExamQuestionCell(BaseModel):
    chapter: str = Field(min_length=1, max_length=200)
    bloom: Bloom
    difficulty: Difficulty
    count: int = Field(ge=0, le=200)

    @field_validator("chapter", mode="before")
    @classmethod
    def normalize_chapter(cls, value: object) -> object:
        return " ".join(value.split()) if isinstance(value, str) else value


class ExamQuestionPlan(BaseModel):
    count: int = Field(ge=0, le=200)
    cells: list[ExamQuestionCell] = Field(max_length=200)

    @model_validator(mode="after")
    def validate_cells(self) -> "ExamQuestionPlan":
        if sum(cell.count for cell in self.cells) != self.count:
            raise ValueError("Tổng số câu trong các ô phải bằng count.")
        keys = [(" ".join(cell.chapter.split()).casefold(), cell.bloom, cell.difficulty) for cell in self.cells]
        if len(keys) != len(set(keys)):
            raise ValueError("Ma trận có ô bị lặp.")
        for cell in self.cells:
            if " ".join(cell.chapter.split()) == "*" and any(
                " ".join(other.chapter.split()) != "*"
                and other.bloom == cell.bloom
                and other.difficulty == cell.difficulty
                for other in self.cells
            ):
                raise ValueError("Không thể trộn ô gộp tất cả chương với ô chương riêng cùng Bloom/độ khó.")
        return self


class ExamBatchV2Create(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exclude_templates: bool = True

    subject: str = Field(min_length=1, max_length=120)
    academic_year: str = Field(min_length=4, max_length=20)
    session_id: str | None = Field(default=None, max_length=36)
    exam_date: date | None = None
    shift_label: str | None = Field(default=None, max_length=40)
    duration_minutes: int = Field(default=90, ge=10, le=300)
    total_points: float = Field(default=10, gt=0, le=100)
    overlap_limit: int = Field(default=5, ge=0, le=200)
    planned_variants: int = Field(default=1, ge=1, le=200)
    mcq: ExamQuestionPlan
    essay: ExamQuestionPlan = Field(default_factory=lambda: ExamQuestionPlan(count=0, cells=[]))

    @field_validator("session_id", "shift_label", mode="before")
    @classmethod
    def strip_optional_batch_text(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


class HardUnlockRequest(BaseModel):
    confirm_subject: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=10, max_length=2000)
    performed_by: str = Field(min_length=2, max_length=120)

    @field_validator("confirm_subject", "reason", "performed_by", mode="before")
    @classmethod
    def strip_unlock_values(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ExamReleaseRequest(BaseModel):
    released_by: str = Field(min_length=2, max_length=120)

    @field_validator("released_by", mode="before")
    @classmethod
    def strip_released_by(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ExamPolicyOut(BaseModel):
    total: int
    min_difference_ratio: float
    max_shared_total: int
    overlap_lookback_sessions: int
    hard_cooldown_sessions: int | None
    essay_overlap_limit: int


class ExamSessionOut(BaseModel):
    id: str
    subject: str
    name: str
    academic_year: str
    starts_on: date


class ExamMatrixCellOut(BaseModel):
    chapter: str
    bloom: str
    difficulty: str
    count: int
    capacity: int
    max_variants_estimate: int
    locked: bool


class ExamMatrixProposeOut(BaseModel):
    feasible: bool
    status: str
    total: int
    cells: list[ExamMatrixCellOut]
    excluded_unclassified: int
    shortages: list[dict]
