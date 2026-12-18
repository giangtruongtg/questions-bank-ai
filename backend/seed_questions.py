import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.embeddings import embed_with_chunks
from app.models import DuplicateCheck, Question, QuestionEmbeddingChunk, Subject
from app.text import clean_and_segment


DATA_FILE = Path(__file__).parent / "data" / "test_questions.json"


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def main() -> None:
    initialize_database()
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        # Compatibility with the earlier question-only JSON format.
        questions = payload
        duplicate_checks = []
    else:
        questions = payload["questions"]
        duplicate_checks = payload.get("duplicate_checks", [])

    inserted_questions = 0
    skipped_questions = 0
    inserted_checks = 0
    skipped_checks = 0

    with SessionLocal() as session:
        source_to_db_id: dict[int, int] = {}

        for row in questions:
            subject_code = row["subject"]
            if session.get(Subject, subject_code) is None:
                session.add(Subject(code=subject_code, name=subject_code))
                session.flush()

            question = session.scalar(
                select(Question).where(
                    Question.subject == subject_code,
                    Question.content == row["content"],
                )
            )

            if question is None:
                cleaned = clean_and_segment(row["content"])
                vector, chunks = embed_with_chunks(cleaned)
                question_fields = dict(
                    content=row["content"],
                    cleaned_content=cleaned,
                    subject=subject_code,
                    chapter=row.get("chapter"),
                    clo=row.get("clo"),
                    bloom=row.get("bloom"),
                    difficulty=row.get("difficulty"),
                    embedding=vector,
                    model_name=settings.model_name,
                )
                created_at = _parse_datetime(row.get("created_at"))
                if created_at is not None:
                    question_fields["created_at"] = created_at
                question = Question(**question_fields)
                session.add(question)
                session.flush()
                session.add_all([
                    QuestionEmbeddingChunk(
                        question_id=question.id,
                        chunk_index=index,
                        token_count=token_count,
                        embedding=chunk_vector,
                        model_name=settings.model_name,
                    )
                    for index, (chunk_vector, token_count) in enumerate(chunks)
                ])
                inserted_questions += 1
            else:
                skipped_questions += 1

            if row.get("source_id") is not None:
                source_to_db_id[int(row["source_id"])] = question.id

        for row in duplicate_checks:
            source_question_id = row.get("source_question_id")
            source_matched_id = row.get("matched_source_question_id")
            question_id = (
                source_to_db_id[int(source_question_id)]
                if source_question_id is not None
                else None
            )
            matched_question_id = (
                source_to_db_id[int(source_matched_id)]
                if source_matched_id is not None
                else None
            )
            created_at = _parse_datetime(row.get("created_at"))

            query = select(DuplicateCheck.id).where(
                DuplicateCheck.candidate_text == row["candidate_text"],
                DuplicateCheck.matched_question_id == matched_question_id,
                DuplicateCheck.similarity == float(row["similarity"]),
            )
            query = query.where(
                DuplicateCheck.question_id.is_(None)
                if question_id is None
                else DuplicateCheck.question_id == question_id
            )
            if created_at is not None:
                query = query.where(DuplicateCheck.created_at == created_at)

            if session.scalar(query) is not None:
                skipped_checks += 1
                continue

            check_fields = dict(
                question_id=question_id,
                candidate_text=row["candidate_text"],
                matched_question_id=matched_question_id,
                similarity=float(row["similarity"]),
            )
            if created_at is not None:
                check_fields["created_at"] = created_at
            session.add(DuplicateCheck(**check_fields))
            inserted_checks += 1

        session.commit()

    print(
        "Nạp xong: "
        f"thêm {inserted_questions} câu, bỏ qua {skipped_questions} câu đã có; "
        f"thêm {inserted_checks} lịch sử kiểm tra trùng, "
        f"bỏ qua {skipped_checks} lịch sử đã có."
    )


if __name__ == "__main__":
    main()
