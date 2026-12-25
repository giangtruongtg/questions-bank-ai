import logging
import base64
import binascii
import random
import hashlib
from collections.abc import Generator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
import secrets
from fractions import Fraction
from typing import Any
from pydantic import ValidationError

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.embeddings import embed_many_full, embed_with_chunks
from app.errors import AppError
from app.import_excel import ImportWorkbookError, read_sheet_rows
from app.exam_generator import assign_cell_counts, check_exam_inventory
from app.models import (
    DuplicateCheck,
    ExamBatch,
    ExamSession,
    ExamVariant,
    ExamVariantQuestion,
    QuestionBankUnlock,
    Question,
    QuestionEmbeddingChunk,
    QuestionOption,
    Subject,
)
from app.exam.allocation import AllocationRequest, Cell, allocate_cells
from app.exam.clone_groups import content_hash as question_content_hash, overlap_keys
from app.exam.rules import max_shared_questions, overlap_budgets
from app.exam.selection import Candidate, ExistingExam, select_questions
from app.schemas import (
    DuplicateOut,
    DuplicateRequest,
    ExamBatchCreate,
    ExamBatchV2Create,
    ExamQuestionCell,
    ExamMatrixProposeRequest,
    ExamMatrixProposeOut,
    ExamPolicyOut,
    ExamSessionCreate,
    ExamSessionOut,
    ExamReleaseRequest,
    HardUnlockRequest,
    Difficulty,
    MatchOut,
    QuestionCreate,
    QuestionImportCommitRequest,
    QuestionImportPreviewRequest,
    QuestionOut,
    SearchRequest,
    SubjectCreate,
    SubjectOut,
)
from app.text import clean_and_segment
from app.auth_guard import AuthUser, assert_subject_access, get_current_user, require_roles

def is_template_question(content: str) -> bool:
    normalized = " ".join((content or "").split()).casefold()
    return normalized.startswith("về nội dung «") and "mô tả nào phù hợp" in normalized



logger = logging.getLogger(__name__)
MAX_IMPORT_BYTES = 20 * 1024 * 1024
IMPORT_PREVIEW_TTL = timedelta(minutes=30)
_import_previews: dict[str, dict[str, Any]] = {}

BLOOM_IMPORT_LABELS = {
    "NHẬN BIẾT": "REMEMBER",
    "REMEMBER": "REMEMBER",
    "THÔNG HIỂU": "UNDERSTAND",
    "UNDERSTAND": "UNDERSTAND",
    "VẬN DỤNG": "APPLY",
    "APPLY": "APPLY",
    "VẬN DỤNG CAO": "APPLY_HIGH",
    "APPLY_HIGH": "APPLY_HIGH",
}
DIFFICULTY_IMPORT_LABELS = {
    "DỄ": "EASY",
    "EASY": "EASY",
    "TRUNG BÌNH": "MEDIUM",
    "MEDIUM": "MEDIUM",
    "KHÓ": "HARD",
    "HARD": "HARD",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="AI Question Bank API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    options: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    if options is not None:
        error["options"] = options
    return JSONResponse(status_code=status_code, content={"error": error})


@app.exception_handler(AppError)
async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
    return _error_response(
        exc.status_code,
        exc.code,
        exc.message,
        exc.details or None,
        exc.options or None,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    details = []
    for error in exc.errors():
        location = error.get("loc", ())[1:]
        details.append(
            {
                "field": ".".join(str(part) for part in location) or "request",
                "message": error["msg"],
            }
        )
    return _error_response(
        422,
        "VALIDATION_ERROR",
        "Dữ liệu gửi lên không hợp lệ.",
        details,
    )


@app.exception_handler(SQLAlchemyError)
async def handle_database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("Database operation failed", exc_info=exc)
    return _error_response(
        503,
        "DATABASE_UNAVAILABLE",
        "Cơ sở dữ liệu hiện không khả dụng.",
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(
    _: Request, exc: StarletteHTTPException
) -> JSONResponse:
    if exc.status_code == 404:
        return _error_response(404, "NOT_FOUND", "Không tìm thấy tài nguyên.")
    if exc.status_code == 405:
        return _error_response(405, "METHOD_NOT_ALLOWED", "Phương thức không được hỗ trợ.")
    return _error_response(exc.status_code, "HTTP_ERROR", str(exc.detail))


@app.exception_handler(Exception)
async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception(
        "Unhandled API exception",
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return _error_response(
        500,
        "INTERNAL_ERROR",
        "Đã xảy ra lỗi ngoài dự kiến.",
    )


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _prune_import_previews() -> None:
    cutoff = datetime.now(timezone.utc) - IMPORT_PREVIEW_TTL
    for preview_id, preview in list(_import_previews.items()):
        if preview["created_at"] < cutoff:
            _import_previews.pop(preview_id, None)


def _import_question_payload(row: dict[str, str], subject: str) -> QuestionCreate:
    question_type = row.get("LoaiCau", "").strip().upper()
    if question_type == "MCQ":
        question_type = "MULTIPLE_CHOICE"
    elif question_type == "ESSAY":
        question_type = "ESSAY"
    else:
        raise ValueError("LoaiCau phải là MCQ hoặc ESSAY.")

    bloom_label = row.get("Bloom", "").strip()
    difficulty_label = row.get("DoKho", "").strip()
    bloom = BLOOM_IMPORT_LABELS.get(bloom_label.upper()) if bloom_label else None
    difficulty = DIFFICULTY_IMPORT_LABELS.get(difficulty_label.upper()) if difficulty_label else None
    if bloom_label and bloom is None:
        raise ValueError(f"Bloom '{bloom_label}' không thuộc danh sách mức Bloom hỗ trợ.")
    if difficulty_label and difficulty is None:
        raise ValueError(f"DoKho '{difficulty_label}' không thuộc Dễ, Trung bình hoặc Khó.")

    answer_key = row.get("DapAnDung", "").strip().upper()
    answer_reference = row.get("DapAnThamKhao", "").strip()
    options = []
    answer = None
    if question_type == "MULTIPLE_CHOICE":
        if answer_reference:
            raise ValueError("Câu MCQ phải để trống DapAnThamKhao.")
        if answer_key not in {"A", "B", "C", "D"}:
            raise ValueError("Câu MCQ cần DapAnDung là A, B, C hoặc D.")
        for label in ("A", "B", "C", "D"):
            option_text = row.get(label, "").strip()
            if not option_text:
                raise ValueError(f"Thiếu phương án {label}.")
            options.append({"label": label, "content": option_text, "is_correct": label == answer_key})
    else:
        if any(row.get(label, "").strip() for label in ("A", "B", "C", "D")) or answer_key:
            raise ValueError("Câu ESSAY phải để trống A-D và DapAnDung.")
        if not answer_reference:
            raise ValueError("Câu ESSAY cần có DapAnThamKhao.")
        answer = answer_reference

    subject_in_file = row.get("MaMonHoc", "").strip().upper()
    if subject_in_file != subject.upper():
        raise ValueError(f"MaMonHoc trong file là '{subject_in_file}', khác môn đang chọn '{subject}'.")
    content = row.get("NoiDung", "").strip()
    if len(content) < 5:
        raise ValueError("NoiDung cần có ít nhất 5 ký tự.")
    return QuestionCreate.model_validate({
        "content": content,
        "subject": subject,
        "question_type": question_type,
        "chapter": row.get("Chuong", "").strip() or None,
        "clo": row.get("CLO", "").strip() or None,
        "bloom": bloom,
        "difficulty": difficulty,
        "answer": answer,
        "options": options,
    })


def _new_question(payload: QuestionCreate, vector: list[float]) -> Question:
    return Question(
        content=payload.content,
        cleaned_content=clean_and_segment(payload.content),
        subject=payload.subject,
        chapter=payload.chapter,
        clo=payload.clo,
        bloom=payload.bloom.value if payload.bloom else None,
        difficulty=payload.difficulty.value if payload.difficulty else None,
        question_type=payload.question_type.value,
        answer=payload.answer,
        based_on_id=payload.based_on_id,
        content_hash=question_content_hash(payload),
        embedding=vector,
        model_name=settings.model_name,
        options=[
            QuestionOption(
                label=option.label,
                content=option.content,
                position=ord(option.label) - ord("A") + 1,
                is_correct=option.is_correct,
            )
            for option in payload.options
        ],
    )


def _save_embedding_chunks(
    db: Session,
    question: Question,
    chunks: list[tuple[list[float], int]],
) -> None:
    for index, (vector, token_count) in enumerate(chunks):
        db.add(QuestionEmbeddingChunk(
            question_id=question.id,
            chunk_index=index,
            token_count=token_count,
            embedding=vector,
            model_name=settings.model_name,
        ))


def relation_label(score: float) -> str:
    if score >= settings.similarity_threshold:
        return "VERY_SIMILAR"
    if score >= 0.46:
        return "RELATED"
    return "LOW_RELATION"


def score_matches(
    db: Session,
    vector: list[float],
    filters: dict[str, str | None],
    preferences: dict[str, str | None],
    limit: int,
    query_chunks: list[tuple[list[float], int]] | None = None,
    require_document_coverage: bool = True,
) -> list[MatchOut]:
    if not query_chunks:
        query = select(Question, Question.embedding.cosine_distance(vector).label("distance"))
        for field, value in filters.items():
            if value is not None:
                query = query.where(getattr(Question, field) == value)
        rows = db.execute(query.order_by("distance").limit(limit)).all()
        scored_rows = [
            (item, max(0.0, min(1.0, 1.0 - float(distance))))
            for item, distance in rows
        ]
    else:
        candidate_ids: set[int] = set()
        candidate_limit = max(limit * 4, 30)
        for chunk_vector, _token_count in query_chunks:
            chunk_query = select(QuestionEmbeddingChunk.question_id).join(
                Question, Question.id == QuestionEmbeddingChunk.question_id
            ).where(
                QuestionEmbeddingChunk.model_name == settings.model_name,
                Question.model_name == settings.model_name,
            )
            for field, value in filters.items():
                if value is not None:
                    chunk_query = chunk_query.where(getattr(Question, field) == value)
            candidate_ids.update(db.scalars(
                chunk_query.order_by(
                    QuestionEmbeddingChunk.embedding.cosine_distance(chunk_vector)
                ).limit(candidate_limit)
            ).all())

        # Keep questions created before chunk persistence was introduced in retrieval.
        chunks_for_active_model = select(QuestionEmbeddingChunk.question_id).where(
            QuestionEmbeddingChunk.model_name == settings.model_name
        )
        legacy_query = select(Question.id).where(
            Question.model_name == settings.model_name,
            ~Question.id.in_(chunks_for_active_model)
        )
        for field, value in filters.items():
            if value is not None:
                legacy_query = legacy_query.where(getattr(Question, field) == value)
        candidate_ids.update(db.scalars(
            legacy_query.order_by(Question.embedding.cosine_distance(vector)).limit(candidate_limit)
        ).all())

        candidate_questions = list(db.scalars(
            select(Question).where(Question.id.in_(candidate_ids))
        ).all()) if candidate_ids else []
        stored_chunks: dict[int, list[tuple[list[float], int]]] = {}
        if candidate_ids:
            chunk_rows = db.scalars(select(QuestionEmbeddingChunk).where(
                QuestionEmbeddingChunk.question_id.in_(candidate_ids),
                QuestionEmbeddingChunk.model_name == settings.model_name,
            ).order_by(QuestionEmbeddingChunk.question_id, QuestionEmbeddingChunk.chunk_index)).all()
            for row in chunk_rows:
                stored_chunks.setdefault(row.question_id, []).append(
                    ([float(value) for value in row.embedding], max(1, row.token_count))
                )

        query_vectors = [([float(value) for value in values], max(1, token_count)) for values, token_count in query_chunks]

        def dot(left: list[float], right: list[float]) -> float:
            return sum(a * b for a, b in zip(left, right))

        scored_rows = []
        for question in candidate_questions:
            docs = stored_chunks.get(question.id)
            if not docs:
                docs = [([float(value) for value in question.embedding], 1)]
            query_coverage = sum(
                token_count * max(dot(query_vector, doc_vector) for doc_vector, _ in docs)
                for query_vector, token_count in query_vectors
            ) / sum(token_count for _, token_count in query_vectors)
            doc_coverage = sum(
                token_count * max(dot(doc_vector, query_vector) for query_vector, _ in query_vectors)
                for doc_vector, token_count in docs
            ) / sum(token_count for _, token_count in docs)
            if require_document_coverage:
                # Both directions must match; one common passage cannot make an
                # otherwise unrelated long question look like a duplicate.
                similarity = max(0.0, min(1.0, (max(0.0, query_coverage) * max(0.0, doc_coverage)) ** 0.5))
            else:
                # Retrieval should find a long question when the query matches
                # one relevant passage, even if the rest of that question is
                # about other material.
                similarity = max(0.0, min(1.0, query_coverage))
            scored_rows.append((question, similarity))

    matches = []
    for item, similarity in scored_rows:
        bloom_pref = preferences.get("bloom")
        clo_pref = preferences.get("clo")
        bloom_match = float(bloom_pref is not None and item.bloom == bloom_pref)
        clo_match = float(clo_pref is not None and item.clo == clo_pref)
        relevance = 0.70 * similarity + 0.15 * bloom_match + 0.15 * clo_match
        matches.append(
            MatchOut(
                **QuestionOut.model_validate(item).model_dump(),
                similarity=round(similarity, 4),
                relevance=round(relevance, 4),
                relation=relation_label(similarity),
            )
        )
    return sorted(matches, key=lambda row: row.relevance, reverse=True)[:limit]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "ai-question-bank"}


@app.get("/api/metadata")
def metadata(
    subject: str | None = None,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, list[str]]:
    query = select(Question)
    if subject:
        normalized_subject = subject.strip()
        assert_subject_access(db, user, normalized_subject)
        query = query.where(Question.subject == normalized_subject)
    rows = db.scalars(query).all()
    return {
        "subjects": sorted({question.subject for question in rows}),
        "chapters": sorted({question.chapter for question in rows if question.chapter}),
        "clos": sorted({question.clo for question in rows if question.clo}),
        "bloom": ["REMEMBER", "UNDERSTAND", "APPLY", "APPLY_HIGH"],
        "difficulty": ["EASY", "MEDIUM", "HARD"],
    }


@app.get("/api/subjects", response_model=list[SubjectOut])
def list_subjects(
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> list[Subject]:
    return list(db.scalars(select(Subject).order_by(Subject.name)).all())


@app.post("/api/subjects", response_model=SubjectOut, status_code=201)
def create_subject(
    payload: SubjectCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("ADMIN")),
) -> Subject:
    existing_code = db.get(Subject, payload.code)
    if existing_code:
        if existing_code.name.casefold() == payload.name.casefold():
            return existing_code
        raise AppError("SUBJECT_CODE_EXISTS", "Mã môn này đã được dùng cho một môn khác.", 409)
    existing_name = db.scalar(
        select(Subject).where(func.lower(Subject.name) == payload.name.lower())
    )
    if existing_name:
        raise AppError(
            "SUBJECT_NAME_EXISTS",
            f"Tên môn đã có trong hệ thống với mã {existing_name.code}. Hãy chọn môn đó hoặc kiểm tra lại.",
            409,
        )
    subject = Subject(code=payload.code, name=payload.name)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


@app.get("/api/quality/questions")
def question_quality_summary(
    subject: str | None = None,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    query = select(Question.id, Question.content)
    if subject and subject.strip():
        normalized_subject = subject.strip()
        assert_subject_access(db, user, normalized_subject)
        query = query.where(Question.subject == normalized_subject)
    rows = db.execute(query).all()
    flagged = [row.id for row in rows if is_template_question(row.content)]
    return {"total": len(rows), "template_count": len(flagged), "question_ids": flagged}


@app.get("/api/questions")
def list_questions(
    subject: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    query = select(Question)
    count_query = select(func.count(Question.id))
    if subject is not None and subject.strip():
        normalized_subject = subject.strip()
        assert_subject_access(db, user, normalized_subject)
        query = query.where(Question.subject == normalized_subject)
        count_query = count_query.where(Question.subject == normalized_subject)
    total = db.scalar(count_query) or 0
    questions = list(db.scalars(
        query.order_by(Question.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all())
    return {
        "items": [
            QuestionOut.model_validate(question).model_dump(mode="json")
            for question in questions
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


@app.post("/api/questions/import/preview")
def preview_question_import(
    request: QuestionImportPreviewRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    assert_subject_access(db, user, request.subject.upper())
    if not request.file_name.lower().endswith(".xlsx"):
        raise AppError("INVALID_IMPORT_FILE", "Chỉ hỗ trợ file Excel .xlsx theo mẫu.", 422)
    if len(request.content_base64) > (MAX_IMPORT_BYTES * 4 // 3) + 8:
        raise AppError("IMPORT_FILE_TOO_LARGE", "File import vượt quá 20 MB.", 413)
    try:
        file_bytes = base64.b64decode(request.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError("INVALID_IMPORT_FILE", "Nội dung file tải lên không hợp lệ.", 422) from exc
    if len(file_bytes) > MAX_IMPORT_BYTES:
        raise AppError("IMPORT_FILE_TOO_LARGE", "File import vượt quá 20 MB.", 413)
    if db.get(Subject, request.subject.upper()) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn đang chọn chưa có trong danh mục.", 404)

    try:
        records = read_sheet_rows(file_bytes, "CauHoi")
    except ImportWorkbookError as exc:
        raise AppError("INVALID_IMPORT_WORKBOOK", str(exc), 422) from exc
    if len(records) > 1000:
        raise AppError("IMPORT_TOO_MANY_ROWS", "Mỗi lần chỉ import tối đa 1.000 câu hỏi.", 422)

    preview_rows: list[dict[str, Any]] = []
    valid_payloads: list[tuple[int, QuestionCreate]] = []
    exact_text_rows: dict[str, int] = {}
    for record in records:
        errors: list[str] = []
        payload = None
        try:
            payload = _import_question_payload(record, request.subject.upper())
        except (ValueError, ValidationError) as exc:
            if isinstance(exc, ValidationError):
                errors.extend(error["msg"] for error in exc.errors())
            else:
                errors.append(str(exc))

        internal_duplicate_row = None
        if payload is not None:
            normalized = clean_and_segment(payload.content).casefold()
            internal_duplicate_row = exact_text_rows.get(normalized)
            if internal_duplicate_row is None:
                exact_text_rows[normalized] = record["row_number"]
            valid_payloads.append((record["row_number"], payload))

        preview_rows.append({
            "row_number": record["row_number"],
            "source_question_id": record.get("MaCauHoiNguon", ""),
            "valid": not errors,
            "errors": errors,
            "question": payload.model_dump(mode="json") if payload is not None else None,
            "matches": [],
            "internal_duplicate_row": internal_duplicate_row,
        })

    embeddings = (
        embed_many_full([clean_and_segment(payload.content) for _, payload in valid_payloads])
        if valid_payloads
        else []
    )
    cached_questions = []
    for (row_number, payload), (vector, chunks) in zip(valid_payloads, embeddings):
        matches = score_matches(
            db,
            vector,
            {"subject": request.subject.upper()},
            {},
            settings.top_k,
            query_chunks=chunks,
        )
        preview_row = next(row for row in preview_rows if row["row_number"] == row_number)
        preview_row["matches"] = [match.model_dump(mode="json") for match in matches]
        cached_questions.append({
            "row_number": row_number,
            "question": payload.model_dump(mode="json"),
            "embedding": vector,
            "embedding_chunks": chunks,
        })

    _prune_import_previews()
    preview_id = secrets.token_urlsafe(20)
    _import_previews[preview_id] = {
        "created_at": datetime.now(timezone.utc),
        "subject": request.subject.upper(),
        "questions": cached_questions,
    }
    return {
        "preview_id": preview_id,
        "total": len(preview_rows),
        "valid_count": sum(row["valid"] for row in preview_rows),
        "invalid_count": sum(not row["valid"] for row in preview_rows),
        "duplicate_count": sum(
            any(match.get("relation") == "VERY_SIMILAR" for match in row["matches"])
            or row["internal_duplicate_row"] is not None
            for row in preview_rows
            if row["valid"]
        ),
        "rows": preview_rows,
    }


@app.post("/api/questions/import/commit")
def commit_question_import(
    request: QuestionImportCommitRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    _prune_import_previews()
    preview = _import_previews.get(request.preview_id)
    if preview is None:
        raise AppError("IMPORT_PREVIEW_EXPIRED", "Phiên xem trước đã hết hạn. Hãy tải file và kiểm tra lại.", 410)
    available = {item["row_number"]: item for item in preview["questions"]}
    selected = set(request.row_numbers)
    if not selected.issubset(available):
        raise AppError("INVALID_IMPORT_SELECTION", "Có dòng được chọn không hợp lệ hoặc không có trong bản xem trước.", 422)
    subject = preview["subject"]
    assert_subject_access(db, user, subject)
    if db.get(Subject, subject) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn học không còn tồn tại trong danh mục.", 404)

    new_questions = []
    question_chunks = []
    for row_number in request.row_numbers:
        item = available[row_number]
        payload = QuestionCreate.model_validate(item["question"])
        question = _new_question(payload, item["embedding"])
        new_questions.append(question)
        question_chunks.append(item.get("embedding_chunks", []))
    try:
        db.add_all(new_questions)
        db.flush()
        for question, chunks in zip(new_questions, question_chunks):
            _save_embedding_chunks(db, question, chunks)
        db.commit()
    except Exception:
        db.rollback()
        raise
    for question in new_questions:
        db.refresh(question)
    _import_previews.pop(request.preview_id, None)
    return {"created_count": len(new_questions), "ids": [question.id for question in new_questions]}


@app.post("/api/questions", response_model=QuestionOut, status_code=201)
def create_question(
    payload: QuestionCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> Question:
    assert_subject_access(db, user, payload.subject)
    if payload.based_on_id is not None:
        source = db.get(Question, payload.based_on_id)
        if source is None or source.subject != payload.subject:
            raise AppError("INVALID_VERSION_SOURCE", "Câu gốc không tồn tại trong môn đã chọn.", 422)

    chapter = payload.chapter
    if chapter:
        known_chapter = db.scalar(select(Question.chapter).where(
            Question.subject == payload.subject,
            func.lower(Question.chapter) == chapter.lower(),
            Question.chapter.is_not(None),
        ).limit(1))
        chapter = known_chapter or chapter
    clo = payload.clo
    if clo:
        known_clo = db.scalar(select(Question.clo).where(
            Question.subject == payload.subject,
            func.lower(Question.clo) == clo.lower(),
            Question.clo.is_not(None),
        ).limit(1))
        clo = known_clo or clo
    vector, chunks = embed_with_chunks(clean_and_segment(payload.content))
    item = _new_question(payload.model_copy(update={"chapter": chapter, "clo": clo}), vector)
    db.add(item)
    db.flush()
    _save_embedding_chunks(db, item, chunks)
    db.commit()
    db.refresh(item)
    return item


@app.post("/api/questions/duplicates", response_model=DuplicateOut)
def check_duplicates(
    payload: DuplicateRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> DuplicateOut:
    assert_subject_access(db, user, payload.subject)
    cleaned = clean_and_segment(payload.content)
    vector, chunks = embed_with_chunks(cleaned)
    matches = score_matches(
        db,
        vector,
        {"subject": payload.subject},
        {},
        settings.top_k,
        query_chunks=chunks,
    )
    matches = [
        match
        for match in matches
        if match.similarity >= settings.similarity_threshold
        and match.id != payload.exclude_id
    ]
    for match in matches:
        db.add(
            DuplicateCheck(
                candidate_text=payload.content,
                matched_question_id=match.id,
                similarity=match.similarity,
            )
        )
    db.commit()
    return DuplicateOut(threshold=settings.similarity_threshold, matches=matches)


@app.post("/api/search", response_model=list[MatchOut])
def semantic_search(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> list[MatchOut]:
    if payload.subject:
        assert_subject_access(db, user, payload.subject)
    cleaned = clean_and_segment(payload.query)
    vector, chunks = embed_with_chunks(cleaned)
    filters = {
        "subject": payload.subject,
        "chapter": payload.chapter,
        "difficulty": payload.difficulty.value if payload.difficulty else None,
    }
    preferences = {
        "clo": payload.clo,
        "bloom": payload.bloom.value if payload.bloom else None,
    }
    return score_matches(
        db,
        vector,
        filters,
        preferences,
        payload.limit,
        query_chunks=chunks,
        require_document_coverage=False,
    )


@app.get("/api/exams/policy", response_model=ExamPolicyOut)
def exam_policy(
    total: int = Query(ge=1, le=1000),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    ratio = Fraction(settings.min_difference_ratio)
    return {
        "total": total,
        "min_difference_ratio": float(ratio),
        "max_shared_total": max_shared_questions(total, ratio),
        "overlap_lookback_sessions": settings.overlap_lookback_sessions,
        "hard_cooldown_sessions": settings.hard_cooldown_sessions,
        "essay_overlap_limit": settings.essay_overlap_limit,
    }


@app.post("/api/exams/sessions", status_code=201, response_model=ExamSessionOut)
def create_exam_session(
    payload: ExamSessionCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("ADMIN", "HEAD")),
) -> ExamSession:
    subject = payload.subject.strip().upper()
    assert_subject_access(db, user, subject)
    if db.get(Subject, subject) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn học chưa có trong ngân hàng câu hỏi.", 404)
    session = ExamSession(
        subject=subject,
        name=payload.name.strip(),
        academic_year=payload.academic_year.strip(),
        starts_on=payload.starts_on,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@app.get("/api/exams/sessions", response_model=list[ExamSessionOut])
def list_exam_sessions(
    subject: str = Query(min_length=1, max_length=120),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> list[ExamSession]:
    code = subject.strip().upper()
    assert_subject_access(db, user, code)
    return list(db.scalars(
        select(ExamSession).where(ExamSession.subject == code)
        .order_by(ExamSession.starts_on.desc(), ExamSession.id.desc())
    ).all())


def _matrix_max_variants(capacity: int, count: int, shared: int, limit: int = 200) -> int:
    if count <= 0:
        return limit
    used = 0
    variants = 0
    while variants < limit:
        needed = max(0, count - shared * variants)
        if used + needed > capacity:
            break
        used += needed
        variants += 1
    return variants


def _lock_exam_subject(db: Session, subject: str) -> None:
    """Serialize history-sensitive generation/release operations per subject."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:subject))"), {"subject": subject})


def _exam_policy(batch: ExamBatch) -> dict[str, Any]:
    """Read the policy frozen on a batch, with defaults for older rows."""
    saved = batch.policy or {}
    return {
        "min_difference_ratio": Fraction(str(saved.get("min_difference_ratio", settings.min_difference_ratio))),
        "essay_overlap_limit": int(saved.get("essay_overlap_limit", settings.essay_overlap_limit)),
        "overlap_lookback_sessions": int(saved.get("lookback_sessions", settings.overlap_lookback_sessions)),
        "hard_cooldown_sessions": saved.get("hard_cooldown_sessions", settings.hard_cooldown_sessions),
        "solver_time_limit_s": float(saved.get("solver_time_limit_s", settings.solver_time_limit_s)),
    }


def _hard_cooldown_enabled() -> bool:
    return settings.hard_cooldown_sessions is None or settings.hard_cooldown_sessions > 0


def _require_session_for_hard_questions(has_hard_questions: bool, session_id: str | None) -> None:
    if has_hard_questions and _hard_cooldown_enabled() and not session_id:
        raise AppError(
            "EXAM_SESSION_REQUIRED",
            "Cần chọn hoặc tạo đợt thi để áp dụng cooldown và tránh dùng lại câu khó.",
            422,
        )


def _batch_has_hard_questions(batch: ExamBatch) -> bool:
    blueprint = batch.blueprint or {}
    if blueprint.get("version") == 2:
        return any(
            cell.get("difficulty") == "HARD" and int(cell.get("count", 0)) > 0
            for plan_name in ("mcq", "essay")
            for cell in blueprint.get(plan_name, {}).get("cells", [])
        )
    return any(
        int(count) > 0
        for dimension in (blueprint.get("mcq_difficulty", {}), blueprint.get("essay_difficulty", {}))
        for level, count in dimension.items()
        if str(getattr(level, "value", level)) == "HARD"
    )


@app.post("/api/exams/matrix/propose", response_model=ExamMatrixProposeOut)
def propose_exam_matrix(
    payload: ExamMatrixProposeRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    subject = payload.subject.strip().upper()
    assert_subject_access(db, user, subject)
    if db.get(Subject, subject) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn học chưa có trong ngân hàng câu hỏi.", 404)

    questions = list(db.scalars(select(Question).where(
        Question.subject == subject,
        Question.question_type == payload.question_type.value,
    )).all())
    if payload.exclude_templates:
        questions = [q for q in questions if not is_template_question(q.content)]
    key_by_id = overlap_keys(questions)
    chapter_labels = (
        {" ".join(key.split()).casefold(): " ".join(key.split()) for key in payload.chapters}
        if payload.chapters is not None else {}
    )
    chapter_quota = (
        {" ".join(key.split()).casefold(): value for key, value in payload.chapters.items()}
        if payload.chapters is not None else None
    )
    if chapter_quota is not None and "*" in chapter_quota and len(chapter_quota) == 1:
        chapter_quota = {"*": payload.total}
    collapse_chapters = (chapter_quota is None or chapter_quota == {"*": payload.total}) and not any(
        " ".join(lock.chapter.split()).casefold() != "*" for lock in payload.locks
    )

    grouped: dict[Cell, set[str]] = {}
    excluded = 0
    for question in questions:
        if not question.bloom or not question.difficulty or (not question.chapter and not collapse_chapters):
            excluded += 1
            continue
        chapter = " ".join(question.chapter.split()).casefold() if question.chapter else "*"
        if collapse_chapters:
            chapter = "*"
        cell = Cell(chapter, str(question.bloom), str(question.difficulty))
        if chapter_quota is not None and "*" not in chapter_quota and cell.chapter not in chapter_quota:
            continue
        grouped.setdefault(cell, set()).add(key_by_id[question.id])

    locks = {
        Cell(" ".join(lock.chapter.split()).casefold(), lock.bloom.value, lock.difficulty.value): lock.count
        for lock in payload.locks
    }
    if collapse_chapters:
        locks = {Cell("*", cell.bloom, cell.difficulty): count for cell, count in locks.items()}
    bloom_quota = {key.value: value for key, value in payload.bloom.items()} if payload.bloom is not None else None
    difficulty_quota = {key.value: value for key, value in payload.difficulty.items()} if payload.difficulty is not None else None
    if payload.question_type.value == "ESSAY":
        share_budget = {value: settings.essay_overlap_limit for value in ("EASY", "MEDIUM", "HARD")}
    else:
        share_budget = overlap_budgets(payload.exam_total or payload.total, payload.overlap_limit)

    result = allocate_cells(AllocationRequest(
        total=payload.total,
        candidates_by_cell={cell: tuple(sorted(keys)) for cell, keys in grouped.items()},
        chapter_quota=chapter_quota,
        bloom_quota=bloom_quota,
        difficulty_quota=difficulty_quota,
        locks=locks,
        planned_variants=payload.planned_variants,
        share_budget=share_budget,
        seed=0,
        time_limit_seconds=settings.solver_time_limit_s,
    ))
    details = [{
        "cell": {"chapter": item["cell"].chapter, "bloom": item["cell"].bloom, "difficulty": item["cell"].difficulty},
        "needed": item["requested"],
        "available": item["available"],
        "reason": item["reason"],
    } for item in result.shortages]
    if result.status == "UNKNOWN":
        raise AppError(
            "EXAM_SOLVER_TIMEOUT",
            "Bộ giải ma trận hết thời gian trước khi tìm được phương án.",
            503,
        )
    feasible = result.status in {"OPTIMAL", "FEASIBLE"}
    if not feasible and not details:
        dimension_specs = (
            ("chapter", chapter_quota, lambda cell: cell.chapter),
            ("bloom", bloom_quota, lambda cell: cell.bloom),
            ("difficulty", difficulty_quota, lambda cell: cell.difficulty),
        )
        for dimension, quota, key_for in dimension_specs:
            if quota is None:
                continue
            for key, needed in quota.items():
                available_keys = {
                    overlap_key
                    for cell, keys in grouped.items()
                    if key_for(cell) == key
                    for overlap_key in keys
                }
                if needed > len(available_keys):
                    details.append({
                        "dimension": dimension,
                        "key": key,
                        "needed": needed,
                        "available": len(available_keys),
                    })
    cells = []
    for cell, count in sorted(result.cells.items()):
        capacity = len(grouped.get(cell, set()))
        shared = max(0, int(share_budget.get(cell.difficulty, 0)))
        cells.append({
            "chapter": chapter_labels.get(cell.chapter, cell.chapter),
            "bloom": cell.bloom,
            "difficulty": cell.difficulty,
            "count": count,
            "capacity": capacity,
            "max_variants_estimate": _matrix_max_variants(capacity, count, shared),
            "locked": cell in locks,
        })
    if not feasible and not details:
        details.append({"reason": result.status, "message": "Không tìm được ma trận khả thi với các giới hạn đã nhập."})
    return {
        "feasible": feasible,
        "status": result.status,
        "total": payload.total,
        "cells": cells,
        "excluded_unclassified": excluded,
        "shortages": details,
    }

def _create_v2_exam_batch(payload: ExamBatchV2Create, db: Session) -> dict[str, Any]:
    subject = payload.subject.strip().upper()
    if db.get(Subject, subject) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn học chưa có trong ngân hàng câu hỏi.", 404)
    if payload.mcq.count + payload.essay.count < 1:
        raise AppError("EXAM_MATRIX_INVALID", "Đề cần có ít nhất một câu hỏi.", 422)
    has_hard_questions = any(
        cell.count > 0 and cell.difficulty == Difficulty.HARD
        for plan in (payload.mcq, payload.essay)
        for cell in plan.cells
    )
    _require_session_for_hard_questions(has_hard_questions, payload.session_id)
    if payload.session_id:
        session = db.get(ExamSession, payload.session_id)
        if session is None or session.subject != subject:
            raise AppError("EXAM_SESSION_NOT_FOUND", "Đợt thi không tồn tại trong môn đã chọn.", 404)
        if session.academic_year != payload.academic_year.strip():
            raise AppError("EXAM_SESSION_YEAR_MISMATCH", "Năm học của ca thi phải khớp năm học của đợt.", 422)

    total = payload.mcq.count + payload.essay.count
    max_shared = max_shared_questions(total, Fraction(settings.min_difference_ratio))
    if payload.overlap_limit > max_shared:
        raise AppError(
            "EXAM_OVERLAP_EXCEEDS_DIFFERENCE_RULE",
            f"K không được vượt {max_shared} câu cho đề {total} câu.",
            422,
            details=[{"total": total, "max_shared_total": max_shared, "requested": payload.overlap_limit}],
        )

    questions = list(db.scalars(
        select(Question).where(Question.subject == subject).order_by(Question.id)
    ).all())
    if payload.exclude_templates:
        questions = [q for q in questions if not is_template_question(q.content)]
    keys_by_id = overlap_keys(questions)
    inventory: dict[str, list[dict[str, Any]]] = {"mcq": [], "essay": []}
    saved_plans: dict[str, dict[str, Any]] = {}
    for name, plan, question_type in (
        ("mcq", payload.mcq, "MULTIPLE_CHOICE"),
        ("essay", payload.essay, "ESSAY"),
    ):
        selected_questions = [q for q in questions if q.question_type == question_type]
        planned_cells: list[tuple[ExamQuestionCell, Cell]] = []
        candidates: dict[Cell, set[str]] = {}
        for spec in plan.cells:
            chapter_key = " ".join(spec.chapter.split()).casefold()
            cell = Cell(chapter_key, spec.bloom.value, spec.difficulty.value)
            planned_cells.append((spec, cell))
            candidates.setdefault(cell, set())
        for question in selected_questions:
            if not question.bloom or not question.difficulty:
                continue
            chapter_key = " ".join(question.chapter.split()).casefold() if question.chapter else None
            for spec, cell in planned_cells:
                if (spec.chapter == "*" or chapter_key == cell.chapter) and \
                        question.bloom == cell.bloom and question.difficulty == cell.difficulty:
                    candidates[cell].add(keys_by_id[question.id])

        locks = {cell: spec.count for spec, cell in planned_cells}
        if question_type == "ESSAY":
            tier_budgets = {level: settings.essay_overlap_limit for level in ("EASY", "MEDIUM", "HARD")}
        else:
            tier_budgets = overlap_budgets(total, payload.overlap_limit)
        allocation = allocate_cells(AllocationRequest(
            total=plan.count,
            candidates_by_cell={cell: tuple(sorted(keys)) for cell, keys in candidates.items()},
            locks=locks,
            planned_variants=payload.planned_variants,
            share_budget=tier_budgets,
            time_limit_seconds=settings.solver_time_limit_s,
        ))
        if allocation.status not in {"OPTIMAL", "FEASIBLE"}:
            if allocation.status == "UNKNOWN":
                raise AppError(
                    "EXAM_SOLVER_TIMEOUT",
                    "Bộ giải ma trận hết thời gian trước khi tìm được phương án.",
                    503,
                )
            details = []
            for spec, cell in planned_cells:
                available = len(candidates.get(cell, set()))
                if spec.count > available:
                    details.append({
                        "cell": {"chapter": spec.chapter, "bloom": spec.bloom.value, "difficulty": spec.difficulty.value},
                        "needed": spec.count,
                        "available": available,
                    })
            raise AppError(
                "EXAM_INSUFFICIENT_QUESTIONS" if details else "EXAM_MATRIX_INVALID",
                "Chưa đủ câu phù hợp cho ma trận đã chọn." if details else "Ma trận không khả thi do các câu tương tự nằm ở nhiều ô.",
                422,
                details=details,
                options=[
                    {"action": "REDUCE_TOTAL", "available": bool(details), "params": {"requires_confirmation": True}},
                    {"action": "RELAX_TO_NEIGHBOR_CELLS", "available": False, "params": {}},
                    {"action": "GENERATE_AI_QUESTIONS", "available": False, "params": {}},
                ],
            )
        cells = []
        for spec, cell in planned_cells:
            capacity = len(candidates.get(cell, set()))
            cells.append({
                "chapter": spec.chapter,
                "bloom": spec.bloom.value,
                "difficulty": spec.difficulty.value,
                "count": spec.count,
                "capacity": capacity,
                "max_variants_estimate": _matrix_max_variants(
                    capacity, spec.count, int(tier_budgets.get(spec.difficulty.value, 0)),
                ),
            })
        inventory[name] = cells
        saved_plans[name] = {"count": plan.count, "cells": cells}

    policy = {
        "overlap_limit": payload.overlap_limit,
        "essay_overlap_limit": settings.essay_overlap_limit,
        "min_difference_ratio": settings.min_difference_ratio,
        "hard_cooldown_sessions": settings.hard_cooldown_sessions,
        "lookback_sessions": settings.overlap_lookback_sessions,
        "solver_time_limit_s": settings.solver_time_limit_s,
    }
    blueprint = {
        "version": 2,
        "exclude_templates": payload.exclude_templates,
        **saved_plans,
        "duration_minutes": payload.duration_minutes,
        "total_points": payload.total_points,
        "planned_variants": payload.planned_variants,
    }
    batch = ExamBatch(
        subject=subject,
        academic_year=payload.academic_year.strip(),
        blueprint=blueprint,
        overlap_limit_mcq=payload.overlap_limit,
        random_seed=secrets.token_hex(16),
        session_id=payload.session_id,
        exam_date=payload.exam_date,
        shift_label=payload.shift_label.strip() if payload.shift_label else None,
        policy=policy,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return {
        "batch_id": batch.id,
        "subject": subject,
        "academic_year": batch.academic_year,
        "blueprint": blueprint,
        "inventory": inventory,
        "planned_variants": payload.planned_variants,
        "max_shared_total": max_shared,
        "warnings": [],
    }


def _create_v2_exam_variant(batch: ExamBatch, db: Session) -> dict[str, Any]:
    _lock_exam_subject(db, batch.subject)
    policy = _exam_policy(batch)
    blueprint = batch.blueprint
    questions = list(db.scalars(
        select(Question).where(Question.subject == batch.subject).order_by(Question.id)
    ).all())
    if blueprint.get("exclude_templates", False):
        questions = [q for q in questions if not is_template_question(q.content)]
    question_by_id = {question.id: question for question in questions}
    key_by_id = overlap_keys(questions)
    needs: dict[tuple[str, Cell], int] = {}
    cell_specs: dict[tuple[str, Cell], dict[str, Any]] = {}
    for question_type, plan_name in (("MULTIPLE_CHOICE", "mcq"), ("ESSAY", "essay")):
        plan = blueprint[plan_name]
        for spec in plan["cells"]:
            cell = Cell(
                " ".join(spec["chapter"].split()).casefold(),
                spec["bloom"],
                spec["difficulty"],
            )
            key = (question_type, cell)
            needs[key] = int(spec["count"])
            cell_specs[key] = spec

    candidate_rows: list[Candidate] = []
    blocked_hard_keys: set[str] = set()
    blocked_reason_by_key: dict[str, str] = {}
    all_batch_variants = list(db.scalars(select(ExamVariant).where(
        ExamVariant.batch_id == batch.id,
    ).order_by(ExamVariant.id)).all())
    previous_variants = [row for row in all_batch_variants if row.status != "DISCARDED"]
    for old_variant in previous_variants:
        for item in old_variant.question_snapshot:
            if item.get("difficulty") == "HARD":
                key = key_by_id.get(item.get("question_id"), item.get("overlap_key") or f"q{item.get('question_id')}")
                blocked_hard_keys.add(key)
                blocked_reason_by_key[key] = "same_shift"
    if batch.session_id:
        same_session_batch_ids = list(db.scalars(select(ExamBatch.id).where(
            ExamBatch.subject == batch.subject,
            ExamBatch.session_id == batch.session_id,
        )).all())
        same_session_variants = list(db.scalars(select(ExamVariant).where(
            ExamVariant.batch_id.in_(same_session_batch_ids),
            ExamVariant.status != "DISCARDED",
        )).all()) if same_session_batch_ids else []
        for old_variant in same_session_variants:
            for item in old_variant.question_snapshot:
                if item.get("difficulty") == "HARD":
                    key = key_by_id.get(item.get("question_id"), item.get("overlap_key") or f"q{item.get('question_id')}")
                    blocked_hard_keys.add(key)
                    blocked_reason_by_key.setdefault(key, "same_session")

    # Hard questions cool down across published sittings. A refresh record
    # resets the history cutoff without deleting any audit rows.
    if batch.session_id:
        session_rows = list(db.scalars(select(ExamSession).where(
            ExamSession.subject == batch.subject
        ).order_by(ExamSession.starts_on, ExamSession.id)).all())
        session_ids = [row.id for row in session_rows]
        if batch.session_id in session_ids:
            current_index = session_ids.index(batch.session_id)
            released_session_ids = set(db.scalars(
                select(ExamBatch.session_id)
                .join(ExamVariant, ExamVariant.batch_id == ExamBatch.id)
                .where(
                    ExamBatch.subject == batch.subject,
                    ExamVariant.status == "RELEASED",
                    ExamBatch.session_id.is_not(None),
                ).distinct()
            ).all())
            cooldown_count = policy["hard_cooldown_sessions"]
            if cooldown_count is None or cooldown_count > 0:
                cooldown_session_ids = set()
                for other_index, other_id in enumerate(session_ids):
                    if other_index == current_index or other_id not in released_session_ids:
                        continue
                    left, right = sorted((current_index, other_index))
                    between = sum(
                        1 for session_id in session_ids[left + 1:right]
                        if session_id in released_session_ids
                    )
                    if cooldown_count is None or between < cooldown_count:
                        cooldown_session_ids.add(other_id)
            else:
                cooldown_session_ids = set()
            if cooldown_session_ids:
                unlock_at = db.scalar(select(func.max(QuestionBankUnlock.created_at)).where(
                    QuestionBankUnlock.subject == batch.subject,
                    QuestionBankUnlock.scope == "HARD",
                ))
                old_batches = list(db.scalars(select(ExamBatch).where(
                    ExamBatch.subject == batch.subject,
                    ExamBatch.session_id.in_(cooldown_session_ids),
                )).all())
                old_batch_ids = [row.id for row in old_batches]
                if old_batch_ids:
                    old_variants = list(db.scalars(select(ExamVariant).where(
                        ExamVariant.batch_id.in_(old_batch_ids),
                        ExamVariant.status == "RELEASED",
                    )).all())
                    for variant in old_variants:
                        if unlock_at and variant.released_at and variant.released_at <= unlock_at:
                            continue
                        for item in variant.question_snapshot:
                            if item.get("difficulty") == "HARD":
                                key = key_by_id.get(item.get("question_id"), item.get("overlap_key") or f"q{item.get('question_id')}")
                                blocked_hard_keys.add(key)
                                blocked_reason_by_key.setdefault(key, "cooldown")

    all_keys_by_cell: dict[tuple[str, Cell], set[str]] = {}
    question_ids_by_cell: dict[tuple[str, Cell], set[int]] = {}
    blocked_keys_by_cell: dict[tuple[str, Cell], dict[str, set[str]]] = {}
    for question in questions:
        if not question.bloom or not question.difficulty:
            continue
        actual_chapter = " ".join(question.chapter.split()).casefold() if question.chapter else None
        question_type = question.question_type
        if question_type not in {"MULTIPLE_CHOICE", "ESSAY"}:
            continue
        matches = [
            (key, spec) for key, spec in cell_specs.items()
            if key[0] == question_type
            and key[1].bloom == question.bloom
            and key[1].difficulty == question.difficulty
            and (spec["chapter"] == "*" or key[1].chapter == actual_chapter)
        ]
        if not matches:
            continue
        # Wildcard and named chapter cells for the same Bloom/difficulty would
        # make one question count toward two requirements; reject such plans at schema validation.
        (need_key, _spec) = sorted(matches, key=lambda item: (item[0][1].chapter == "*", item[0][1].chapter))[0]
        overlap_key = key_by_id[question.id]
        allocation_key = (question_type, need_key[1])
        all_keys_by_cell.setdefault(allocation_key, set()).add(overlap_key)
        question_ids_by_cell.setdefault(allocation_key, set()).add(question.id)
        if overlap_key in blocked_hard_keys:
            reason = blocked_reason_by_key.get(overlap_key, "cooldown")
            blocked_keys_by_cell.setdefault(allocation_key, {}).setdefault(reason, set()).add(overlap_key)
            continue
        candidate_rows.append(Candidate(
            id=question.id,
            overlap_key=overlap_key,
            question_type=question_type,
            cell=need_key[1],
        ))

    total = sum(blueprint[name]["count"] for name in ("mcq", "essay"))
    max_shared = max_shared_questions(total, policy["min_difference_ratio"])
    same_shift = min(batch.overlap_limit_mcq, max_shared)
    budgets = {
        "SAME_SHIFT": {
            "total": same_shift,
            "EASY": same_shift,
            "MEDIUM": same_shift // 2,
            "HARD": 0,
            "ESSAY": policy["essay_overlap_limit"],
        },
        "SAME_DAY": {
            "total": max_shared,
            "EASY": max_shared,
            "MEDIUM": max_shared,
            "HARD": 0,
            "ESSAY": policy["essay_overlap_limit"],
        },
        "OTHER": {
            "total": max_shared,
            "EASY": max_shared,
            "MEDIUM": max_shared,
            # Hard questions are separately blocked by the configured
            # released-session cooldown; after it expires the total cap applies.
            "HARD": max_shared,
            "ESSAY": policy["essay_overlap_limit"],
        },
    }
    batch_rows = list(db.scalars(select(ExamBatch).where(
        ExamBatch.subject == batch.subject
    )).all())
    batch_by_id = {row.id: row for row in batch_rows}
    sessions = list(db.scalars(select(ExamSession).where(
        ExamSession.subject == batch.subject
    ).order_by(ExamSession.starts_on, ExamSession.id)).all())
    current_session_index = next((i for i, row in enumerate(sessions) if row.id == batch.session_id), None)
    lookback_ids = set()
    if current_session_index is not None and policy["overlap_lookback_sessions"] > 0:
        lookback_ids = {
            row.id for row in sessions[max(0, current_session_index - policy["overlap_lookback_sessions"]):current_session_index]
        }

    history: list[ExistingExam] = []
    all_history = list(db.scalars(select(ExamVariant).where(
        ExamVariant.batch_id.in_(batch_by_id),
        ExamVariant.status != "DISCARDED",
    ).order_by(ExamVariant.id)).all()) if batch_by_id else []
    exposure_by_key: dict[str, int] = {}
    for variant in all_history:
        if variant.status != "RELEASED":
            continue
        variant_keys = set()
        for item in variant.question_snapshot:
            qid = item.get("question_id")
            key = key_by_id.get(qid, item.get("overlap_key") or (f"q{qid}" if qid is not None else None))
            if key:
                variant_keys.add(key)
        for key in variant_keys:
            exposure_by_key[key] = exposure_by_key.get(key, 0) + 1
    candidate_rows = [
        Candidate(
            id=item.id,
            overlap_key=item.overlap_key,
            question_type=item.question_type,
            cell=item.cell,
            exposure=exposure_by_key.get(item.overlap_key, 0),
        )
        for item in candidate_rows
    ]
    for variant in all_history:
        old_batch = batch_by_id.get(variant.batch_id)
        if old_batch is None:
            continue
        if old_batch.id == batch.id:
            scope = "SAME_SHIFT"
        elif batch.exam_date is not None and old_batch.exam_date == batch.exam_date:
            scope = "SAME_DAY"
        elif batch.session_id and old_batch.session_id == batch.session_id:
            scope = "SAME_DAY"
        elif old_batch.session_id in lookback_ids and variant.status == "RELEASED":
            scope = "OTHER"
        else:
            continue
        if scope == "OTHER" and variant.status != "RELEASED":
            continue
        keys = {}
        for item in variant.question_snapshot:
            qid = item.get("question_id")
            q = question_by_id.get(qid)
            key = key_by_id.get(qid, item.get("overlap_key") or (f"q{qid}" if qid else None))
            if not key:
                continue
            qtype = item.get("question_type") or (q.question_type if q else "ESSAY")
            difficulty = item.get("difficulty") or (q.difficulty if q else None)
            keys[key] = "ESSAY" if qtype == "ESSAY" else (difficulty or "MEDIUM")
        other_policy = _exam_policy(old_batch)
        history.append(ExistingExam(
            scope,
            keys,
            len(variant.question_snapshot),
            other_policy["min_difference_ratio"],
            other_policy["essay_overlap_limit"],
        ))

    result = select_questions(
        needs,
        candidate_rows,
        history,
        budgets,
        seed=int(batch.random_seed[:8], 16) + len(previous_variants),
        time_limit_seconds=policy["solver_time_limit_s"],
        min_difference_ratio=policy["min_difference_ratio"],
    )
    if result.status not in {"OPTIMAL", "FEASIBLE"}:
        if result.status == "UNKNOWN":
            raise AppError(
                "EXAM_SOLVER_TIMEOUT",
                "Bộ giải chọn câu hết thời gian trước khi tìm được phương án.",
                503,
            )
        shortage_details = []
        candidates_by_cell: dict[tuple[str, Cell], set[str]] = {}
        for candidate in candidate_rows:
            candidates_by_cell.setdefault((candidate.question_type, candidate.cell), set()).add(candidate.overlap_key)
        for (qtype, cell), count in needs.items():
            available = len(candidates_by_cell.get((qtype, cell), set()))
            if count > available:
                shortage_details.append({
                    "cell": {"chapter": cell.chapter, "bloom": cell.bloom, "difficulty": cell.difficulty},
                    "needed": count,
                    "available": available,
                    "in_bank": len(all_keys_by_cell.get((qtype, cell), set())),
                    "stored_questions": len(question_ids_by_cell.get((qtype, cell), set())),
                    "blocked": {
                        reason: len(keys)
                        for reason, keys in blocked_keys_by_cell.get((qtype, cell), {}).items()
                    },
                })
        raise AppError(
            "EXAM_INSUFFICIENT_QUESTIONS" if shortage_details else "EXAM_OVERLAP_LIMIT_REACHED",
            "Không đủ câu khả dụng cho các ô đã chọn." if shortage_details else "Không thể đáp ứng giới hạn trùng với các mã đề trong phạm vi này.",
            409,
            details=shortage_details,
            options=[
                {"action": "REDUCE_TOTAL", "available": bool(shortage_details), "params": {"requires_confirmation": True}},
                {"action": "INCREASE_OVERLAP", "available": same_shift < max_shared, "params": {"suggested_limit": min(max_shared, same_shift + 1)}},
                {"action": "RELAX_TO_NEIGHBOR_CELLS", "available": False, "params": {}},
                {"action": "GENERATE_AI_QUESTIONS", "available": False, "params": {}},
            ],
        )

    selected = [question_by_id[qid] for qid in result.question_ids]
    variant_count = len(all_batch_variants)
    seed_material = f"{batch.random_seed}:{variant_count}"
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)
    rng.shuffle(selected)
    next_code = max((int(item.code) for item in all_batch_variants if item.code.isdigit()), default=0) + 1
    code = f"{next_code:03d}"
    snapshot: list[dict[str, Any]] = []
    student_questions: list[dict[str, Any]] = []
    answer_key: list[dict[str, Any]] = []
    for number, question in enumerate(selected, start=1):
        options = sorted(question.options, key=lambda option: (option.position, option.id))
        rng.shuffle(options)
        option_records = [
            {"label": chr(65 + index), "content": option.content, "is_correct": option.is_correct}
            for index, option in enumerate(options)
        ]
        correct = next((item["label"] for item in option_records if item["is_correct"]), None)
        snapshot_item = {
            "question_id": question.id,
            "number": number,
            "question_type": question.question_type,
            "content": question.content,
            "options": option_records,
            "correct_option": correct,
            "answer": question.answer,
            "chapter": question.chapter,
            "bloom": question.bloom,
            "difficulty": question.difficulty,
            "overlap_key": key_by_id[question.id],
            "content_hash": question.content_hash,
        }
        snapshot.append(snapshot_item)
        student_questions.append({
            "number": number,
            "question_type": question.question_type,
            "content": question.content,
            "options": [{"label": row["label"], "content": row["content"]} for row in option_records],
        })
        answer_key.append({
            "number": number,
            "answer": correct if question.question_type == "MULTIPLE_CHOICE" else question.answer,
        })
    variant = ExamVariant(
        batch_id=batch.id,
        code=code,
        question_snapshot=snapshot,
        status="DRAFT",
        generation_meta={
            "seed_material": seed_material,
            "solver_status": result.status,
            "shared_with": [],
        },
    )
    db.add(variant)
    db.flush()
    for question, item in zip(selected, snapshot):
        db.add(ExamVariantQuestion(
            variant_id=variant.id,
            question_id=question.id,
            number=item["number"],
            question_type=question.question_type,
            chapter=question.chapter,
            bloom=question.bloom,
            difficulty=question.difficulty,
            overlap_key=item["overlap_key"],
            content_hash=item["content_hash"],
        ))
    db.commit()
    db.refresh(variant)
    subject_info = db.get(Subject, batch.subject)
    return {
        "variant_id": variant.id,
        "code": variant.code,
        "status": variant.status,
        "subject": subject_info.name if subject_info else batch.subject,
        "academic_year": batch.academic_year,
        "duration_minutes": blueprint["duration_minutes"],
        "total_points": blueprint["total_points"],
        "question_count": len(student_questions),
        "student_questions": student_questions,
        "answer_key": answer_key,
    }


@app.post("/api/exams/batches", status_code=201)
def create_exam_batch(
    payload: ExamBatchCreate | ExamBatchV2Create,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    assert_subject_access(db, user, payload.subject.strip().upper())
    if isinstance(payload, ExamBatchV2Create):
        return _create_v2_exam_batch(payload, db)
    subject = payload.subject.strip().upper()

    if db.get(Subject, subject) is None:
        raise AppError(
            "SUBJECT_NOT_FOUND",
            "Môn học chưa có trong ngân hàng câu hỏi.",
            404,
        )

    has_hard_questions = (
        payload.mcq_difficulty.get(Difficulty.HARD, 0) > 0
        or payload.essay_difficulty.get(Difficulty.HARD, 0) > 0
    )
    _require_session_for_hard_questions(has_hard_questions, payload.session_id)
    if payload.session_id:
        session = db.get(ExamSession, payload.session_id)
        if session is None or session.subject != subject:
            raise AppError("EXAM_SESSION_NOT_FOUND", "Đợt thi không tồn tại trong môn đã chọn.", 404)
        if session.academic_year != payload.academic_year.strip():
            raise AppError("EXAM_SESSION_YEAR_MISMATCH", "Năm học của ca thi phải khớp năm học của đợt.", 422)

    questions = list(db.scalars(
        select(Question).where(Question.subject == subject).order_by(Question.id)
    ).all())

    inventory = check_exam_inventory(questions, payload)

    if not inventory["feasible"]:
        raise AppError(
            "EXAM_MATRIX_UNAVAILABLE",
            (
                f"Chưa đủ câu theo ma trận của môn {subject}. "
                f"Trắc nghiệm: cần {inventory['mcq_requested']}, "
                f"xếp được {inventory['mcq_assignable']}; "
                f"tự luận: cần {inventory['essay_requested']}, "
                f"xếp được {inventory['essay_assignable']}."
            ),
            422,
        )

    blueprint = payload.model_dump(mode="json")
    mcq_questions = [q for q in questions if q.question_type == "MULTIPLE_CHOICE"]
    essay_questions = [q for q in questions if q.question_type == "ESSAY"]
    mcq_cells = assign_cell_counts(mcq_questions, payload.mcq_bloom, payload.mcq_difficulty) or {}
    essay_cells = assign_cell_counts(essay_questions, payload.essay_bloom, payload.essay_difficulty) or {}
    blueprint["mcq_cells"] = [
        {"bloom": bloom, "difficulty": difficulty, "count": count}
        for (bloom, difficulty), count in sorted(mcq_cells.items())
    ]
    blueprint["essay_cells"] = [
        {"bloom": bloom, "difficulty": difficulty, "count": count}
        for (bloom, difficulty), count in sorted(essay_cells.items())
    ]
    max_shared = max_shared_questions(
        payload.mcq_count + payload.essay_count,
        Fraction(settings.min_difference_ratio),
    )
    effective_overlap = min(payload.overlap_limit_mcq, max_shared)
    blueprint["overlap_limit_mcq"] = effective_overlap
    blueprint.update({
        "version": 2,
        "mcq": {
            "count": payload.mcq_count,
            "cells": [{"chapter": "*", **cell} for cell in blueprint["mcq_cells"]],
        },
        "essay": {
            "count": payload.essay_count,
            "cells": [{"chapter": "*", **cell} for cell in blueprint["essay_cells"]],
        },
    })

    batch = ExamBatch(
        subject=subject,
        academic_year=payload.academic_year.strip(),
        blueprint=blueprint,
        overlap_limit_mcq=effective_overlap,
        random_seed=secrets.token_hex(16),
        session_id=payload.session_id,
        exam_date=payload.exam_date,
        shift_label=payload.shift_label.strip() if payload.shift_label else None,
        policy={
            "overlap_limit": effective_overlap,
            "essay_overlap_limit": settings.essay_overlap_limit,
            "min_difference_ratio": settings.min_difference_ratio,
            "hard_cooldown_sessions": settings.hard_cooldown_sessions,
            "lookback_sessions": settings.overlap_lookback_sessions,
            "solver_time_limit_s": settings.solver_time_limit_s,
        },
    )

    db.add(batch)
    db.commit()
    db.refresh(batch)

    return {
        "batch_id": batch.id,
        "subject": batch.subject,
        "academic_year": batch.academic_year,
        "blueprint": blueprint,
        "inventory": inventory,
        "max_shared_total": max_shared,
        "warnings": ([{"code": "OVERLAP_CLAMPED", "from": payload.overlap_limit_mcq, "to": effective_overlap}]
                     if effective_overlap != payload.overlap_limit_mcq else []),
        "variants_created": 0,
    }


def _upgrade_legacy_exam_batch(batch: ExamBatch, db: Session) -> None:
    """Convert an older Bloom × difficulty batch to the current wildcard-chapter plan."""
    if batch.blueprint.get("version") == 2:
        return
    blueprint = dict(batch.blueprint)
    questions = list(db.scalars(
        select(Question).where(Question.subject == batch.subject).order_by(Question.id)
    ).all())
    plans = {}
    for name, question_type in (("mcq", "MULTIPLE_CHOICE"), ("essay", "ESSAY")):
        legacy_cells = blueprint.get(f"{name}_cells")
        plan_count = int(blueprint[f"{name}_count"])
        if legacy_cells is None or (not legacy_cells and plan_count > 0):
            question_type_questions = [row for row in questions if row.question_type == question_type]
            legacy_cells = assign_cell_counts(
                question_type_questions,
                blueprint[f"{name}_bloom"],
                blueprint[f"{name}_difficulty"],
            )
            if legacy_cells is None:
                raise AppError(
                    "EXAM_INVENTORY_CHANGED",
                    "Kho câu hỏi đã thay đổi sau khi tạo đợt. Hãy tạo lại ma trận.",
                    409,
                )
            cells = [
                {"chapter": "*", "bloom": bloom, "difficulty": difficulty, "count": count}
                for (bloom, difficulty), count in sorted(legacy_cells.items())
            ]
        else:
            cells = [{
                "chapter": "*",
                "bloom": cell["bloom"],
                "difficulty": cell["difficulty"],
                "count": int(cell["count"]),
            } for cell in legacy_cells]
        if sum(int(cell["count"]) for cell in cells) != plan_count:
            raise AppError(
                "EXAM_MATRIX_INVALID",
                "Ma trận cũ không còn khớp tổng câu hỏi. Hãy tạo lại đợt đề.",
                409,
            )
        plans[name] = {"count": plan_count, "cells": cells}

    blueprint.update(plans)
    blueprint["version"] = 2
    blueprint.setdefault("planned_variants", 1)
    batch.blueprint = blueprint
    if batch.policy is None:
        batch.policy = {
            "overlap_limit": batch.overlap_limit_mcq,
            "essay_overlap_limit": settings.essay_overlap_limit,
            "min_difference_ratio": settings.min_difference_ratio,
            "hard_cooldown_sessions": settings.hard_cooldown_sessions,
            "lookback_sessions": settings.overlap_lookback_sessions,
            "solver_time_limit_s": settings.solver_time_limit_s,
        }
    db.flush()


@app.post("/api/exams/batches/{batch_id}/variants", status_code=201)
def create_exam_variant(
    batch_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    batch = db.scalar(select(ExamBatch).where(ExamBatch.id == batch_id).with_for_update())
    if batch is None:
        raise AppError("EXAM_BATCH_NOT_FOUND", "Không tìm thấy đợt đề.", 404)
    assert_subject_access(db, user, batch.subject)
    batch_policy = _exam_policy(batch)
    has_hard_questions = _batch_has_hard_questions(batch)
    cooldown = batch_policy["hard_cooldown_sessions"]
    if has_hard_questions and (cooldown is None or cooldown > 0) and not batch.session_id:
        raise AppError(
            "EXAM_SESSION_REQUIRED",
            "Đợt này có câu khó nhưng chưa liên kết phiên thi để kiểm tra cooldown.",
            422,
        )

    if batch.blueprint.get("version") != 2:
        _upgrade_legacy_exam_batch(batch, db)

    if batch.blueprint.get("version") == 2:
        return _create_v2_exam_variant(batch, db)

    blueprint = batch.blueprint
    questions = list(db.scalars(
        select(Question).where(Question.subject == batch.subject).order_by(Question.id)
    ).all())
    mcq = [q for q in questions if q.question_type == "MULTIPLE_CHOICE"]
    essay = [q for q in questions if q.question_type == "ESSAY"]

    def allocate(items: list[Question], bloom: dict, difficulty: dict) -> dict[tuple[str, str], int]:
        allocation = assign_cell_counts(items, bloom, difficulty)
        if allocation is None:
            raise AppError(
                "EXAM_INVENTORY_CHANGED",
                "Kho câu hỏi đã thay đổi sau khi tạo đợt. Hãy kiểm tra lại ma trận.",
                409,
            )
        return allocation

    mcq_cells = {
        (cell["bloom"], cell["difficulty"]): cell["count"]
        for cell in blueprint.get("mcq_cells", [])
    } or allocate(mcq, blueprint["mcq_bloom"], blueprint["mcq_difficulty"])
    essay_cells = {
        (cell["bloom"], cell["difficulty"]): cell["count"]
        for cell in blueprint.get("essay_cells", [])
    } or allocate(essay, blueprint["essay_bloom"], blueprint["essay_difficulty"])

    all_previous = list(db.scalars(
        select(ExamVariant).where(ExamVariant.batch_id == batch.id)
    ).all())
    previous = [variant for variant in all_previous if variant.status != "DISCARDED"]
    key_by_id = overlap_keys(questions)
    previous_sets = [
        {
            key_by_id.get(item.get("question_id"), item.get("overlap_key") or f"q{item.get('question_id')}")
            for item in variant.question_snapshot
        }
        for variant in previous
    ]
    previously_used = set().union(*previous_sets) if previous_sets else set()
    seed_material = f"{batch.random_seed}:{len(all_previous)}"
    rng = random.Random(seed_material)
    selected_keys: set[str] = set()

    def choose(items: list[Question], cells: dict[tuple[str, str], int], enforce_overlap: bool) -> list[Question]:
        pools: dict[tuple[str, str], list[Question]] = {}
        for question in items:
            cell = (question.bloom, question.difficulty)
            if cell in cells:
                pools.setdefault(cell, []).append(question)

        best: list[Question] = []
        best_overlap = float("inf")
        for _ in range(500):
            chosen: list[Question] = []
            chosen_keys = set(selected_keys)
            for cell, count in cells.items():
                candidates = sorted(
                    (question for question in pools.get(cell, [])
                     if key_by_id[question.id] not in chosen_keys),
                    key=lambda question: question.id,
                )
                rng.shuffle(candidates)
                candidates.sort(key=lambda question: key_by_id[question.id] in previously_used)
                picked = candidates[:count]
                chosen.extend(picked)
                chosen_keys.update(key_by_id[question.id] for question in picked)
            if len(chosen) != sum(cells.values()):
                continue

            ids = {key_by_id[question.id] for question in chosen}
            overlaps = [len(ids & prior) for prior in previous_sets]
            maximum_overlap = max(overlaps, default=0)
            if maximum_overlap < best_overlap:
                best, best_overlap = chosen, maximum_overlap
            maximum_shared = min(
                batch.overlap_limit_mcq,
                max_shared_questions(
                    blueprint["mcq_count"] + blueprint["essay_count"],
                    Fraction(settings.min_difference_ratio),
                ),
            )
            if not enforce_overlap or maximum_overlap <= maximum_shared:
                return chosen

        if not best:
            raise AppError("EXAM_SELECTION_FAILED", "Không thể xếp câu theo ma trận.", 409)
        if enforce_overlap:
            raise AppError(
                "EXAM_OVERLAP_LIMIT_REACHED",
                f"Không thể sinh mã mới mà trùng quá {batch.overlap_limit_mcq} câu với mã đã có. Hãy tăng giới hạn trùng hoặc kiểm tra kho.",
                409,
            )
        return best

    selected = choose(mcq, mcq_cells, True)
    selected_keys.update(key_by_id[question.id] for question in selected)
    selected.extend(choose(essay, essay_cells, False))
    rng.shuffle(selected)
    code_number = max((int(item.code) for item in all_previous if item.code.isdigit()), default=0) + 1
    code = f"{code_number:03d}"
    snapshot: list[dict[str, Any]] = []
    student_questions: list[dict[str, Any]] = []
    answer_key: list[dict[str, Any]] = []

    for number, question in enumerate(selected, start=1):
        options = list(question.options)
        rng.shuffle(options)
        option_records = [
            {"label": chr(65 + index), "content": option.content, "is_correct": option.is_correct}
            for index, option in enumerate(options)
        ]
        correct = next((item["label"] for item in option_records if item["is_correct"]), None)
        snapshot_item = {
            "question_id": question.id,
            "number": number,
            "question_type": question.question_type,
            "content": question.content,
            "options": option_records,
            "correct_option": correct,
            "answer": question.answer,
            "chapter": question.chapter,
            "bloom": question.bloom,
            "difficulty": question.difficulty,
            "overlap_key": key_by_id[question.id],
            "content_hash": question.content_hash,
        }
        snapshot.append(snapshot_item)
        student_questions.append({
            "number": number,
            "question_type": question.question_type,
            "content": question.content,
            "options": [
                {"label": item["label"], "content": item["content"]}
                for item in option_records
            ],
        })
        answer_key.append({
            "number": number,
            "answer": correct if question.question_type == "MULTIPLE_CHOICE" else question.answer,
        })

    variant = ExamVariant(
        batch_id=batch.id,
        code=code,
        question_snapshot=snapshot,
        generation_meta={"seed_material": seed_material},
    )
    db.add(variant)
    db.flush()
    for question, item in zip(selected, snapshot):
        db.add(ExamVariantQuestion(
            variant_id=variant.id,
            question_id=question.id,
            number=item["number"],
            question_type=question.question_type,
            chapter=question.chapter,
            bloom=question.bloom,
            difficulty=question.difficulty,
            overlap_key=item["overlap_key"],
            content_hash=item["content_hash"],
        ))
    db.commit()

    subject_info = db.get(Subject, batch.subject)
    return {
        "variant_id": variant.id,
        "code": code,
        "status": variant.status,
        "subject": subject_info.name if subject_info else batch.subject,
        "academic_year": batch.academic_year,
        "duration_minutes": blueprint["duration_minutes"],
        "total_points": blueprint["total_points"],
        "question_count": len(student_questions),
        "student_questions": student_questions,
        "answer_key": answer_key,
    }


def _snapshot_keys_and_tiers(snapshot: list[dict[str, Any]], db: Session) -> dict[str, str]:
    ids = {item.get("question_id") for item in snapshot if item.get("question_id") is not None}
    questions = {
        question.id: question
        for question in db.scalars(select(Question).where(Question.id.in_(ids))).all()
    } if ids else {}
    key_by_id = overlap_keys(questions.values())
    result = {}
    for item in snapshot:
        qid = item.get("question_id")
        question = questions.get(qid)
        key = key_by_id.get(qid, item.get("overlap_key") or (f"q{qid}" if qid is not None else None))
        if key is None:
            continue
        qtype = item.get("question_type") or (question.question_type if question else "ESSAY")
        difficulty = item.get("difficulty") or (question.difficulty if question else "MEDIUM")
        result[key] = "ESSAY" if qtype == "ESSAY" else difficulty
    return result


@app.post("/api/exams/variants/{variant_id}/release")
def release_exam_variant(
    variant_id: int,
    payload: ExamReleaseRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("ADMIN", "HEAD")),
) -> dict[str, Any]:
    variant = db.scalar(select(ExamVariant).where(ExamVariant.id == variant_id).with_for_update())
    if variant is None:
        raise AppError("EXAM_VARIANT_NOT_FOUND", "Không tìm thấy mã đề.", 404)
    if variant.status != "DRAFT":
        raise AppError("EXAM_VARIANT_STATE_INVALID", "Chỉ có thể phát hành mã đề đang ở trạng thái nháp.", 409)
    batch = db.get(ExamBatch, variant.batch_id)
    if batch is None:
        raise AppError("EXAM_BATCH_NOT_FOUND", "Không tìm thấy đợt đề.", 404)
    assert_subject_access(db, user, batch.subject)
    policy = _exam_policy(batch)
    _lock_exam_subject(db, batch.subject)
    own = _snapshot_keys_and_tiers(variant.question_snapshot, db)
    total = len(variant.question_snapshot)
    maximum = max_shared_questions(total, policy["min_difference_ratio"])
    same_shift_limit = min(batch.overlap_limit_mcq, maximum)

    sibling_variants = list(db.scalars(select(ExamVariant).where(
        ExamVariant.id != variant.id,
        ExamVariant.status == "RELEASED",
    )).all())
    all_batches = list(db.scalars(select(ExamBatch).where(ExamBatch.subject == batch.subject)).all())
    batch_by_id = {row.id: row for row in all_batches}
    sessions = list(db.scalars(select(ExamSession).where(
        ExamSession.subject == batch.subject
    ).order_by(ExamSession.starts_on, ExamSession.id)).all())
    current_session_index = next((i for i, row in enumerate(sessions) if row.id == batch.session_id), None)
    prior_session_ids = set()
    cooldown_session_ids = set()
    if current_session_index is not None:
        released_session_ids = {
            old_batch.session_id
            for row in sibling_variants
            if (old_batch := batch_by_id.get(row.batch_id)) is not None and old_batch.session_id
        }
        earlier = [row.id for row in sessions[:current_session_index] if row.id in released_session_ids]
        lookback = policy["overlap_lookback_sessions"]
        prior_session_ids = set(earlier[-lookback:]) if lookback else set()
        cooldown_count = policy["hard_cooldown_sessions"]
        if cooldown_count is None:
            cooldown_session_ids = released_session_ids - {batch.session_id}
        elif cooldown_count > 0:
            session_ids = [row.id for row in sessions]
            for other_index, other_id in enumerate(session_ids):
                if other_index == current_session_index or other_id not in released_session_ids:
                    continue
                left, right = sorted((current_session_index, other_index))
                between = sum(
                    1 for session_id in session_ids[left + 1:right]
                    if session_id in released_session_ids
                )
                if between < cooldown_count:
                    cooldown_session_ids.add(other_id)

    unlock_at = db.scalar(select(func.max(QuestionBankUnlock.created_at)).where(
        QuestionBankUnlock.subject == batch.subject,
        QuestionBankUnlock.scope == "HARD",
    ))
    released_same_session_hard: set[str] = set()
    if batch.session_id:
        same_session_batches = [row.id for row in all_batches if row.session_id == batch.session_id]
        same_session_variants = list(db.scalars(select(ExamVariant).where(
            ExamVariant.batch_id.in_(same_session_batches),
            ExamVariant.id != variant.id,
            ExamVariant.status != "DISCARDED",
        )).all()) if same_session_batches else []
        for row in same_session_variants:
            tiers = _snapshot_keys_and_tiers(row.question_snapshot, db)
            released_same_session_hard.update(key for key, tier in tiers.items() if tier == "HARD")

    for other in sibling_variants:
        other_batch = batch_by_id.get(other.batch_id)
        if other_batch is None:
            continue
        if other_batch.id == batch.id:
            scope = "SAME_SHIFT"
        elif batch.exam_date is not None and other_batch.exam_date == batch.exam_date:
            scope = "SAME_DAY"
        elif batch.session_id and other_batch.session_id == batch.session_id:
            scope = "SAME_DAY"
        elif other_batch.session_id in prior_session_ids:
            scope = "OTHER"
        else:
            continue
        if other.released_at is None:
            continue
        other_keys = _snapshot_keys_and_tiers(other.question_snapshot, db)
        shared = set(own) & set(other_keys)
        shared_tiers = {
            key: (
                "ESSAY" if "ESSAY" in {own[key], other_keys[key]}
                else max((own[key], other_keys[key]), key={"EASY": 1, "MEDIUM": 2, "HARD": 3}.get)
            )
            for key in shared
        }
        pair_maximum = max_shared_questions(
            min(total, len(other.question_snapshot)),
            max(policy["min_difference_ratio"], _exam_policy(other_batch)["min_difference_ratio"]),
        )
        pair_essay_limit = min(
            policy["essay_overlap_limit"],
            _exam_policy(other_batch)["essay_overlap_limit"],
        )
        if scope == "SAME_SHIFT":
            pair_same_shift_limit = min(same_shift_limit, pair_maximum)
            total_cap = pair_same_shift_limit
            tier_caps = {
                "EASY": pair_same_shift_limit,
                "MEDIUM": pair_same_shift_limit // 2,
                "HARD": 0,
                "ESSAY": pair_essay_limit,
            }
        elif scope == "SAME_DAY":
            total_cap = pair_maximum
            tier_caps = {"EASY": pair_maximum, "MEDIUM": pair_maximum, "HARD": 0, "ESSAY": pair_essay_limit}
        else:
            total_cap = pair_maximum
            tier_caps = {"EASY": pair_maximum, "MEDIUM": pair_maximum, "HARD": pair_maximum, "ESSAY": pair_essay_limit}
        if len(shared) > total_cap or any(
            sum(shared_tiers[key] == tier for key in shared) > cap
            for tier, cap in tier_caps.items()
        ):
            raise AppError(
                "EXAM_RELEASE_CONFLICT",
                "Phát hành sẽ vi phạm giới hạn trùng với đề đã phát hành.",
                409,
                details=[{"variant_id": other.id, "scope": scope, "shared_total": len(shared)}],
            )
    if released_same_session_hard & set(own):
        raise AppError(
            "EXAM_RELEASE_CONFLICT",
            "Câu khó không được dùng lại trong cùng đợt thi.",
            409,
            details=[{"tier": "HARD", "scope": "SAME_SESSION"}],
        )
    if cooldown_session_ids:
        old_batches = [row.id for row in all_batches if row.session_id in cooldown_session_ids]
        old_variants = list(db.scalars(select(ExamVariant).where(
            ExamVariant.batch_id.in_(old_batches),
            ExamVariant.status == "RELEASED",
        )).all()) if old_batches else []
        blocked_keys = set()
        for row in old_variants:
            if unlock_at and row.released_at and row.released_at <= unlock_at:
                continue
            tiers = _snapshot_keys_and_tiers(row.question_snapshot, db)
            blocked_keys.update(key for key, tier in tiers.items() if tier == "HARD")
        if set(own) & blocked_keys:
            raise AppError(
                "EXAM_RELEASE_CONFLICT",
                "Câu khó vẫn nằm trong thời gian chờ sử dụng lại.",
                409,
                details=[{"tier": "HARD", "scope": "OTHER"}],
            )

    variant.status = "RELEASED"
    variant.released_at = datetime.now(timezone.utc)
    variant.released_by = user.username
    db.commit()
    return {"variant_id": variant.id, "status": variant.status, "released_at": variant.released_at}


@app.post("/api/exams/variants/{variant_id}/discard")
def discard_exam_variant(
    variant_id: int,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    variant = db.scalar(select(ExamVariant).where(ExamVariant.id == variant_id).with_for_update())
    if variant is None:
        raise AppError("EXAM_VARIANT_NOT_FOUND", "Không tìm thấy mã đề.", 404)
    batch = db.get(ExamBatch, variant.batch_id)
    if batch is not None:
        assert_subject_access(db, user, batch.subject)
    if variant.status != "DRAFT":
        raise AppError("EXAM_VARIANT_STATE_INVALID", "Chỉ có thể hủy mã đề đang ở trạng thái nháp.", 409)
    variant.status = "DISCARDED"
    variant.discarded_at = datetime.now(timezone.utc)
    db.commit()
    return {"variant_id": variant.id, "status": variant.status}


@app.post("/api/exams/subjects/{subject}/hard-unlock", status_code=201)
def unlock_hard_question_bank(
    subject: str,
    payload: HardUnlockRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("ADMIN", "HEAD")),
) -> dict[str, Any]:
    code = subject.strip().upper()
    assert_subject_access(db, user, code)
    if payload.confirm_subject.strip().upper() != code:
        raise AppError(
            "EXAM_UNLOCK_CONFIRMATION_REQUIRED",
            "Mã môn xác nhận không khớp.",
            422,
        )
    if db.get(Subject, code) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn học chưa có trong ngân hàng câu hỏi.", 404)
    row = QuestionBankUnlock(
        subject=code,
        scope="HARD",
        reason=payload.reason.strip(),
        performed_by=user.username,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "subject": row.subject,
        "scope": row.scope,
        "reason": row.reason,
        "performed_by": row.performed_by,
        "created_at": row.created_at,
    }


@app.get("/api/exams/subjects/{subject}/hard-unlocks")
def list_hard_unlocks(
    subject: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    code = subject.strip().upper()
    assert_subject_access(db, user, code)
    return [
        {
            "id": row.id,
            "subject": row.subject,
            "scope": row.scope,
            "reason": row.reason,
            "performed_by": row.performed_by,
            "created_at": row.created_at,
        }
        for row in db.scalars(select(QuestionBankUnlock).where(
            QuestionBankUnlock.subject == code
        ).order_by(QuestionBankUnlock.created_at.desc())).all()
    ]


@app.get("/api/exams/batches/{batch_id}")
def get_exam_batch(
    batch_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    batch = db.get(ExamBatch, batch_id)
    if batch is None:
        raise AppError("EXAM_BATCH_NOT_FOUND", "Không tìm thấy đợt đề.", 404)
    assert_subject_access(db, user, batch.subject)
    variants = list(db.scalars(select(ExamVariant).where(
        ExamVariant.batch_id == batch.id
    ).order_by(ExamVariant.code)).all())
    return {
        "batch_id": batch.id,
        "subject": batch.subject,
        "academic_year": batch.academic_year,
        "blueprint": batch.blueprint,
        "policy": batch.policy,
        "exam_date": batch.exam_date,
        "shift_label": batch.shift_label,
        "variants": [{
            "variant_id": row.id,
            "code": row.code,
            "status": row.status,
            "released_at": row.released_at,
            "released_by": row.released_by,
            "discarded_at": row.discarded_at,
        } for row in variants],
    }


@app.get("/api/exams/history")
def get_exam_history(
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    batches = db.execute(select(
        ExamBatch.id.label("batch_id"),
        ExamBatch.subject,
        ExamBatch.academic_year,
        ExamBatch.created_at,
        ExamBatch.exam_date,
        ExamBatch.shift_label,
        ExamBatch.session_id,
    ).order_by(ExamBatch.created_at.desc())).all()
    if not batches:
        return []
    batch_ids = [batch.batch_id for batch in batches]
    sessions = {
        session.id: {"name": session.name, "starts_on": session.starts_on}
        for session in db.execute(select(ExamSession.id, ExamSession.name, ExamSession.starts_on)).all()
    }
    subjects = {
        subject.code: subject.name
        for subject in db.execute(select(Subject.code, Subject.name)).all()
    }
    variants_by_batch: dict[str, list[dict[str, Any]]] = {batch_id: [] for batch_id in batch_ids}
    variants = db.execute(
        select(
            ExamVariant.id.label("variant_id"),
            ExamVariant.batch_id,
            ExamVariant.code,
            ExamVariant.status,
            ExamVariant.created_at,
            func.json_array_length(ExamVariant.question_snapshot).label("question_count"),
        )
        .where(ExamVariant.batch_id.in_(batch_ids))
        .order_by(ExamVariant.created_at.desc(), ExamVariant.code)
    ).all()
    for variant in variants:
        variants_by_batch[variant.batch_id].append({
            "variant_id": variant.variant_id,
            "code": variant.code,
            "status": variant.status,
            "created_at": variant.created_at,
            "question_count": variant.question_count or 0,
        })
    return [{
        "batch_id": batch.batch_id,
        "subject": batch.subject,
        "subject_name": subjects.get(batch.subject, batch.subject),
        "academic_year": batch.academic_year,
        "created_at": batch.created_at,
        "exam_date": batch.exam_date,
        "shift_label": batch.shift_label,
        "session_id": batch.session_id,
        "session_name": sessions[batch.session_id]["name"] if batch.session_id in sessions else None,
        "session_starts_on": sessions[batch.session_id]["starts_on"] if batch.session_id in sessions else None,
        "variants": variants_by_batch[batch.batch_id],
    } for batch in batches]


@app.get("/api/exams/variants/{variant_id}")
def get_exam_variant(
    variant_id: int,
    include_answer_key: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    variant = db.get(ExamVariant, variant_id)
    if variant is None:
        raise AppError("EXAM_VARIANT_NOT_FOUND", "Không tìm thấy mã đề.", 404)
    batch = db.get(ExamBatch, variant.batch_id)
    if batch is None:
        raise AppError("EXAM_BATCH_NOT_FOUND", "Không tìm thấy đợt đề.", 404)
    assert_subject_access(db, user, batch.subject)
    session = db.get(ExamSession, batch.session_id) if batch.session_id else None
    subject = db.get(Subject, batch.subject)
    items = sorted(variant.question_snapshot, key=lambda item: item.get("number", 0))
    student_questions = [{
        "number": item.get("number"),
        "question_type": item.get("question_type"),
        "content": item.get("content", ""),
        "options": [
            {"label": option.get("label"), "content": option.get("content", "")}
            for option in item.get("options", [])
        ],
    } for item in items]
    response = {
        "variant_id": variant.id,
        "code": variant.code,
        "status": variant.status,
        "created_at": variant.created_at,
        "released_at": variant.released_at,
        "released_by": variant.released_by,
        "subject": subject.name if subject else batch.subject,
        "subject_code": batch.subject,
        "academic_year": batch.academic_year,
        "session_name": session.name if session else None,
        "session_starts_on": session.starts_on if session else None,
        "batch_created_at": batch.created_at,
        "exam_date": batch.exam_date,
        "shift_label": batch.shift_label,
        "duration_minutes": batch.blueprint.get("duration_minutes"),
        "total_points": batch.blueprint.get("total_points"),
        "question_count": len(student_questions),
        "student_questions": student_questions,
    }
    if include_answer_key:
        response["answer_key"] = [{
            "number": item.get("number"),
            "answer": item.get("correct_option") if item.get("question_type") == "MULTIPLE_CHOICE" else item.get("answer"),
        } for item in items]
    return response

# Read-only dashboard aggregates for the workspace overview.
@app.get("/api/dashboard/overview")
def dashboard_overview(
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    subject_rows = db.execute(
        select(Subject.code, Subject.name, func.count(Question.id))
        .outerjoin(Question, Question.subject == Subject.code)
        .group_by(Subject.code, Subject.name)
        .order_by(Subject.name)
    ).all()
    correct_option = Question.options.any(QuestionOption.is_correct.is_(True))
    missing = (
        ((Question.question_type == "MULTIPLE_CHOICE") & ~correct_option)
        | ((Question.question_type == "ESSAY") &
           (func.length(func.trim(func.coalesce(Question.answer, ""))) == 0))
    )
    question_count = db.scalar(select(func.count(Question.id))) or 0
    missing_count = db.scalar(select(func.count(Question.id)).where(missing)) or 0
    grouped_count = db.scalar(
        select(func.count(Question.id)).where(Question.clone_group_id.is_not(None))
    ) or 0
    exam_count = db.scalar(select(func.count(ExamVariant.id))) or 0
    recent_questions = db.execute(
        select(Question.id, Question.content, Subject.name, Question.created_at)
        .join(Subject, Subject.code == Question.subject)
        .order_by(Question.created_at.desc(), Question.id.desc()).limit(5)
    ).all()
    recent_exams = db.execute(
        select(ExamVariant.id, ExamVariant.code, Subject.name, ExamVariant.created_at)
        .join(ExamBatch, ExamBatch.id == ExamVariant.batch_id)
        .join(Subject, Subject.code == ExamBatch.subject)
        .order_by(ExamVariant.created_at.desc(), ExamVariant.id.desc()).limit(5)
    ).all()
    return {
        "question_count": question_count,
        "subject_count": len(subject_rows),
        "exam_count": exam_count,
        "missing_answers": missing_count,
        "grouped_questions": grouped_count,
        "subjects": [{"code": c, "name": n, "count": k} for c, n, k in subject_rows],
        "recent_questions": [
            {"id": i, "content": c, "subject_name": n, "created_at": t}
            for i, c, n, t in recent_questions
        ],
        "recent_exams": [
            {"id": i, "code": c, "subject_name": n, "created_at": t}
            for i, c, n, t in recent_exams
        ],
    }
@app.get("/api/dashboard/review")
def dashboard_review(
    kind: str = Query(..., pattern="^(missing|grouped)$"),
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    correct_option = Question.options.any(QuestionOption.is_correct.is_(True))
    missing = (
        ((Question.question_type == "MULTIPLE_CHOICE") & ~correct_option)
        | ((Question.question_type == "ESSAY") &
           (func.length(func.trim(func.coalesce(Question.answer, ""))) == 0))
    )
    condition = missing if kind == "missing" else Question.clone_group_id.is_not(None)
    total = db.scalar(select(func.count(Question.id)).where(condition)) or 0
    rows = db.execute(
        select(Question.id, Question.content, Subject.name)
        .join(Subject, Subject.code == Question.subject)
        .where(condition)
        .order_by(Question.created_at.desc(), Question.id.desc())
        .offset((page - 1) * 20).limit(20)
    ).all()
    return {
        "items": [{"id": i, "content": c, "subject_name": n} for i, c, n in rows],
        "total_pages": (total + 19) // 20,
    }


@app.get("/api/dashboard/questions/{question_id}")
def dashboard_question_detail(
    question_id: int,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> QuestionOut:
    question = db.get(Question, question_id)
    if question is None:
        raise AppError("QUESTION_NOT_FOUND", "Không tìm thấy câu hỏi.", 404)
    assert_subject_access(db, user, question.subject)
    return QuestionOut.model_validate(question)