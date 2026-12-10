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
