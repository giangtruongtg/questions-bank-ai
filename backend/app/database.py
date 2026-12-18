from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize_database() -> None:
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    from app import models  # noqa: F401

    Base.metadata.create_all(engine)
    # Upgrade databases created by the earlier text-only prototype.
    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TYPE bloom_level ADD VALUE IF NOT EXISTS 'APPLY_HIGH'"
        ))
        connection.execute(text("""
            INSERT INTO subjects (code, name)
            SELECT DISTINCT subject, subject
            FROM questions
            WHERE subject IS NOT NULL
            ON CONFLICT (code) DO NOTHING
        """))
        connection.execute(text(
            "ALTER TABLE questions ADD COLUMN IF NOT EXISTS question_type VARCHAR(24) NOT NULL DEFAULT 'ESSAY'"
        ))
        connection.execute(text("ALTER TABLE questions ADD COLUMN IF NOT EXISTS answer TEXT"))
        connection.execute(text("ALTER TABLE questions ADD COLUMN IF NOT EXISTS based_on_id INTEGER REFERENCES questions(id) ON DELETE SET NULL"))
        connection.execute(text("ALTER TABLE questions ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64)"))
        connection.execute(text("ALTER TABLE questions ADD COLUMN IF NOT EXISTS clone_group_id VARCHAR(36)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_questions_content_hash ON questions(content_hash)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_questions_clone_group_id ON questions(clone_group_id)"))
        for column in ("chapter", "clo", "bloom", "difficulty"):
            connection.execute(text(f"ALTER TABLE questions ALTER COLUMN {column} DROP NOT NULL"))
        connection.execute(text("""
            DO $$ BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint WHERE conname = 'fk_questions_subject_code'
                ) THEN
                    ALTER TABLE questions ADD CONSTRAINT fk_questions_subject_code
                    FOREIGN KEY (subject) REFERENCES subjects(code) NOT VALID;
                END IF;
            END $$
        """))
        connection.execute(text("ALTER TABLE questions VALIDATE CONSTRAINT fk_questions_subject_code"))
        connection.execute(text("ALTER TABLE exam_batches ADD COLUMN IF NOT EXISTS session_id VARCHAR(36)"))
        connection.execute(text("ALTER TABLE exam_batches ADD COLUMN IF NOT EXISTS exam_date DATE"))
        connection.execute(text("ALTER TABLE exam_batches ADD COLUMN IF NOT EXISTS shift_label VARCHAR(40)"))
        connection.execute(text("ALTER TABLE exam_batches ADD COLUMN IF NOT EXISTS policy JSON"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_exam_batches_session_id ON exam_batches(session_id)"))
        connection.execute(text("""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_exam_batches_session_id') THEN
                    ALTER TABLE exam_batches ADD CONSTRAINT fk_exam_batches_session_id
                    FOREIGN KEY (session_id) REFERENCES exam_sessions(id) ON DELETE RESTRICT NOT VALID;
                END IF;
            END $$
        """))
        connection.execute(text("ALTER TABLE exam_batches VALIDATE CONSTRAINT fk_exam_batches_session_id"))
        had_variant_status = connection.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'exam_variants'
                  AND column_name = 'status'
            )
        """))
        connection.execute(text("ALTER TABLE exam_variants ADD COLUMN IF NOT EXISTS status VARCHAR(12) NOT NULL DEFAULT 'DRAFT'"))
        connection.execute(text("ALTER TABLE exam_variants ADD COLUMN IF NOT EXISTS released_at TIMESTAMPTZ"))
        connection.execute(text("ALTER TABLE exam_variants ADD COLUMN IF NOT EXISTS released_by VARCHAR(120)"))
        connection.execute(text("ALTER TABLE exam_variants ADD COLUMN IF NOT EXISTS discarded_at TIMESTAMPTZ"))
        connection.execute(text("ALTER TABLE exam_variants ADD COLUMN IF NOT EXISTS generation_meta JSON"))
        if not had_variant_status:
            connection.execute(text("""
                UPDATE exam_variants
                SET status = 'RELEASED',
                    released_at = created_at,
                    released_by = 'legacy-migration'
            """))
        connection.execute(text("""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_exam_variant_status') THEN
                    ALTER TABLE exam_variants ADD CONSTRAINT ck_exam_variant_status
                    CHECK (status IN ('DRAFT','RELEASED','DISCARDED')) NOT VALID;
                END IF;
            END $$
        """))
        connection.execute(text("ALTER TABLE exam_variants VALIDATE CONSTRAINT ck_exam_variant_status"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_question_embedding_chunks_embedding_hnsw ON question_embedding_chunks USING hnsw (embedding vector_cosine_ops)"))
        connection.execute(text("ALTER TABLE exam_variant_questions ALTER COLUMN overlap_key TYPE VARCHAR(80)"))
