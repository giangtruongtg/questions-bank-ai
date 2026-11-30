from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Bloom(str, Enum):
    REMEMBER = "REMEMBER"
    UNDERSTAND = "UNDERSTAND"
    APPLY = "APPLY"


class Difficulty(str, Enum):
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"


class QuestionCreate(BaseModel):
    content: str = Field(min_length=5, max_length=20000)
    subject: str = Field(min_length=1, max_length=120)
    chapter: str = Field(min_length=1, max_length=200)
    clo: str = Field(min_length=1, max_length=120)
    bloom: Bloom
    difficulty: Difficulty


class DuplicateRequest(BaseModel):
    content: str = Field(min_length=5, max_length=20000)
    subject: str = Field(min_length=1, max_length=120)
    exclude_id: int | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=20000)
    subject: str | None = None
    chapter: str | None = None
    clo: str | None = None
    bloom: Bloom | None = None
    difficulty: Difficulty | None = None
    limit: int = Field(default=10, ge=1, le=50)


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    content: str
    subject: str
    chapter: str
    clo: str
    bloom: Bloom
    difficulty: Difficulty
    created_at: datetime


class MatchOut(QuestionOut):
    similarity: float
    relevance: float
    relation: str


class DuplicateOut(BaseModel):
    threshold: float
    matches: list[MatchOut]
