import json
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.embeddings import embed
from app.models import Question
from app.text import clean_and_segment


DATA_FILE = Path(__file__).parent / "data" / "test_questions.json"


def main() -> None:
    initialize_database()
    questions = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    inserted = 0
    skipped = 0

    with SessionLocal() as session:
        for row in questions:
            exists = session.scalar(
                select(Question.id).where(
                    Question.subject == row["subject"],
                    Question.content == row["content"],
                )
            )

            if exists is not None:
                skipped += 1
                continue

            cleaned = clean_and_segment(row["content"])
            vector = embed(cleaned)

            session.add(
                Question(
                    content=row["content"],
                    cleaned_content=cleaned,
                    subject=row["subject"],
                    chapter=row["chapter"],
                    clo=row["clo"],
                    bloom=row["bloom"],
                    difficulty=row["difficulty"],
                    embedding=vector,
                    model_name=settings.model_name,
                )
            )

            inserted += 1

            if inserted % 5 == 0:
                print(f"Đã tạo embedding cho {inserted} câu hỏi...")

        session.commit()

    print(f"Nạp xong: thêm {inserted} câu, bỏ qua {skipped} câu đã tồn tại.")


if __name__ == "__main__":
    main()