"""Rebuild full-content embeddings as per-chunk vectors for existing questions.

Run with the same DATABASE_URL and MODEL_NAME as the API. This is an explicit
maintenance command and is not run automatically during application startup.
"""

from sqlalchemy import delete, select

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.embeddings import embed_with_chunks
from app.exam.clone_groups import content_hash
from app.models import Question, QuestionEmbeddingChunk


def main() -> None:
    initialize_database()
    created = 0
    with SessionLocal() as session:
        questions = list(session.scalars(select(Question).order_by(Question.id)).all())
        for question in questions:
            if not question.content_hash:
                question.content_hash = content_hash(question)
            chunk_models = set(session.scalars(select(QuestionEmbeddingChunk.model_name).where(
                QuestionEmbeddingChunk.question_id == question.id
            )).all())
            if chunk_models == {settings.model_name} and question.model_name == settings.model_name:
                continue
            if chunk_models:
                session.execute(delete(QuestionEmbeddingChunk).where(
                    QuestionEmbeddingChunk.question_id == question.id
                ))
            centroid, chunks = embed_with_chunks(question.cleaned_content or question.content)
            question.embedding = centroid
            question.model_name = settings.model_name
            session.add_all([
                QuestionEmbeddingChunk(
                    question_id=question.id,
                    chunk_index=index,
                    token_count=token_count,
                    embedding=vector,
                    model_name=settings.model_name,
                )
                for index, (vector, token_count) in enumerate(chunks)
            ])
            created += len(chunks)
            if question.id % 100 == 0:
                session.commit()
        session.commit()
    print(f"Created {created} embedding chunks using {settings.model_name}.")


if __name__ == "__main__":
    main()
