import logging
import base64
import binascii
from collections.abc import Generator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import secrets
from typing import Any
from pydantic import ValidationError

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.embeddings import embed, embed_many
from app.errors import AppError
from app.import_excel import ImportWorkbookError, read_sheet_rows
from app.models import DuplicateCheck, Question, QuestionOption, Subject
from app.schemas import (
    DuplicateOut,
    DuplicateRequest,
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
    allow_methods=["*"],
    allow_headers=["*"],
)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse(status_code=status_code, content={"error": error})


@app.exception_handler(AppError)
async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
    return _error_response(exc.status_code, exc.code, exc.message)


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
) -> list[MatchOut]:
    query = select(
        Question,
        Question.embedding.cosine_distance(vector).label("distance"),
    )
    for field, value in filters.items():
        if value is not None:
            query = query.where(getattr(Question, field) == value)

    rows = db.execute(query.order_by("distance").limit(limit)).all()
    matches = []
    for item, distance in rows:
        similarity = max(0.0, min(1.0, 1.0 - float(distance)))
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
    return sorted(matches, key=lambda row: row.relevance, reverse=True)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "ai-question-bank"}


@app.get("/api/metadata")
def metadata(subject: str | None = None, db: Session = Depends(get_db)) -> dict[str, list[str]]:
    query = select(Question)
    if subject:
        query = query.where(Question.subject == subject.strip())
    rows = db.scalars(query).all()
    return {
        "subjects": sorted({question.subject for question in rows}),
        "chapters": sorted({question.chapter for question in rows if question.chapter}),
        "clos": sorted({question.clo for question in rows if question.clo}),
        "bloom": ["REMEMBER", "UNDERSTAND", "APPLY", "APPLY_HIGH"],
        "difficulty": ["EASY", "MEDIUM", "HARD"],
    }


@app.get("/api/subjects", response_model=list[SubjectOut])
def list_subjects(db: Session = Depends(get_db)) -> list[Subject]:
    return list(db.scalars(select(Subject).order_by(Subject.name)).all())


@app.post("/api/subjects", response_model=SubjectOut, status_code=201)
def create_subject(payload: SubjectCreate, db: Session = Depends(get_db)) -> Subject:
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


@app.get("/api/questions", response_model=list[QuestionOut])
def list_questions(
    subject: str | None = None,
    db: Session = Depends(get_db),
) -> list[Question]:
    query = select(Question).order_by(Question.created_at.desc()).limit(500)
    if subject is not None and subject.strip():
        query = query.where(Question.subject == subject.strip())
    return list(db.scalars(query).all())


@app.post("/api/questions/import/preview")
def preview_question_import(
    request: QuestionImportPreviewRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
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

    vectors = (
        embed_many([clean_and_segment(payload.content) for _, payload in valid_payloads])
        if valid_payloads
        else []
    )
    cached_questions = []
    for (row_number, payload), vector in zip(valid_payloads, vectors):
        matches = score_matches(
            db,
            vector,
            {"subject": request.subject.upper()},
            {},
            settings.top_k,
        )
        preview_row = next(row for row in preview_rows if row["row_number"] == row_number)
        preview_row["matches"] = [match.model_dump(mode="json") for match in matches]
        cached_questions.append({
            "row_number": row_number,
            "question": payload.model_dump(mode="json"),
            "embedding": vector,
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
    if db.get(Subject, subject) is None:
        raise AppError("SUBJECT_NOT_FOUND", "Môn học không còn tồn tại trong danh mục.", 404)

    new_questions = []
    for row_number in request.row_numbers:
        item = available[row_number]
        payload = QuestionCreate.model_validate(item["question"])
        new_questions.append(_new_question(payload, item["embedding"]))
    try:
        db.add_all(new_questions)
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
) -> Question:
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
    vector = embed(clean_and_segment(payload.content))
    item = _new_question(payload.model_copy(update={"chapter": chapter, "clo": clo}), vector)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@app.post("/api/questions/duplicates", response_model=DuplicateOut)
def check_duplicates(
    payload: DuplicateRequest,
    db: Session = Depends(get_db),
) -> DuplicateOut:
    cleaned = clean_and_segment(payload.content)
    vector = embed(cleaned)
    matches = score_matches(
        db,
        vector,
        {"subject": payload.subject},
        {},
        settings.top_k,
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
) -> list[MatchOut]:
    cleaned = clean_and_segment(payload.query)
    vector = embed(cleaned)
    filters = {
        "subject": payload.subject,
        "chapter": payload.chapter,
        "difficulty": payload.difficulty.value if payload.difficulty else None,
    }
    preferences = {
        "clo": payload.clo,
        "bloom": payload.bloom.value if payload.bloom else None,
    }
    return score_matches(db, vector, filters, preferences, payload.limit)
