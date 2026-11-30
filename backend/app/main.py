from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.embeddings import embed
from app.models import DuplicateCheck, Question
from app.schemas import DuplicateOut, DuplicateRequest, MatchOut, QuestionCreate, QuestionOut, SearchRequest
from app.text import clean_and_segment


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="AI Question Bank API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_methods=["*"], allow_headers=["*"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def relation_label(score: float) -> str:
    if score >= settings.similarity_threshold:
        return "VERY_SIMILAR"
    if score >= 0.46:
        return "RELATED"
    return "LOW_RELATION"


def score_matches(db: Session, vector: list[float], filters: dict, preferences: dict, limit: int) -> list[MatchOut]:
    query = select(Question, Question.embedding.cosine_distance(vector).label("distance"))
    for field, value in filters.items():
        if value is not None:
            query = query.where(getattr(Question, field) == value)
    rows = db.execute(query.order_by("distance").limit(limit)).all()
    result = []
    for item, distance in rows:
        similarity = max(0.0, min(1.0, 1.0 - float(distance)))
        bloom_match = float(item.bloom == preferences.get("bloom")) if preferences.get("bloom") else 0.0
        clo_match = float(item.clo == preferences.get("clo")) if preferences.get("clo") else 0.0
        relevance = 0.70 * similarity + 0.15 * bloom_match + 0.15 * clo_match
        result.append(MatchOut(**QuestionOut.model_validate(item).model_dump(), similarity=round(similarity, 4), relevance=round(relevance, 4), relation=relation_label(similarity)))
    return sorted(result, key=lambda row: row.relevance, reverse=True)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "ai-question-bank"}


@app.get("/api/metadata")
def metadata(db: Session = Depends(get_db)):
    rows = db.scalars(select(Question)).all()
    return {"subjects": sorted({q.subject for q in rows}), "chapters": sorted({q.chapter for q in rows}), "clos": sorted({q.clo for q in rows}), "bloom": ["REMEMBER", "UNDERSTAND", "APPLY"], "difficulty": ["EASY", "MEDIUM", "HARD"]}


@app.get("/api/questions", response_model=list[QuestionOut])
def list_questions(subject: str | None = None, db: Session = Depends(get_db)):
    query = select(Question).order_by(Question.created_at.desc()).limit(500)
    if subject:
        query = query.where(Question.subject == subject)
    return db.scalars(query).all()


@app.post("/api/questions", response_model=QuestionOut, status_code=201)
def create_question(payload: QuestionCreate, db: Session = Depends(get_db)):
    try:
        cleaned = clean_and_segment(payload.content)
        vector = embed(cleaned)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Text processing or embedding model is unavailable") from exc
    item = Question(content=payload.content.strip(), cleaned_content=cleaned, subject=payload.subject.strip(), chapter=payload.chapter.strip(), clo=payload.clo.strip(), bloom=payload.bloom.value, difficulty=payload.difficulty.value, embedding=vector, model_name=settings.model_name)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@app.post("/api/questions/duplicates", response_model=DuplicateOut)
def check_duplicates(payload: DuplicateRequest, db: Session = Depends(get_db)):
    try:
        vector = embed(clean_and_segment(payload.content))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Text processing or embedding model is unavailable") from exc
    filters = {"subject": payload.subject}
    matches = score_matches(db, vector, filters, {}, settings.top_k)
    matches = [m for m in matches if m.similarity >= settings.similarity_threshold and m.id != payload.exclude_id]
    for match in matches:
        db.add(DuplicateCheck(candidate_text=payload.content, matched_question_id=match.id, similarity=match.similarity))
    db.commit()
    return {"threshold": settings.similarity_threshold, "matches": matches}


@app.post("/api/search", response_model=list[MatchOut])
def semantic_search(payload: SearchRequest, db: Session = Depends(get_db)):
    try:
        vector = embed(clean_and_segment(payload.query))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Embedding model is unavailable") from exc
    hard_filters = {"subject": payload.subject, "chapter": payload.chapter, "difficulty": payload.difficulty.value if payload.difficulty else None}
    preferences = {"clo": payload.clo, "bloom": payload.bloom.value if payload.bloom else None}
    return score_matches(db, vector, hard_filters, preferences, payload.limit)
