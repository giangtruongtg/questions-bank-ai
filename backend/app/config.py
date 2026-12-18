from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://questionbank:change-me@localhost:5432/questionbank"
    model_name: str = "bkai-foundation-models/vietnamese-bi-encoder"
    similarity_threshold: float = 0.82
    min_difference_ratio: str = "0.8"
    overlap_lookback_sessions: int = 1
    hard_cooldown_sessions: int | None = 3
    essay_overlap_limit: int = 0
    solver_time_limit_s: float = 5.0

    @field_validator("hard_cooldown_sessions", mode="before")
    @classmethod
    def parse_hard_cooldown(cls, value: object) -> object:
        if isinstance(value, str) and value.strip().casefold() in {"", "none", "null"}:
            return None
        return value

    @field_validator("min_difference_ratio")
    @classmethod
    def validate_difference_ratio(cls, value: str) -> str:
        from fractions import Fraction

        ratio = Fraction(value)
        if not 0 <= ratio <= 1:
            raise ValueError("MIN_DIFFERENCE_RATIO must be between 0 and 1")
        return value

    @field_validator("overlap_lookback_sessions", "hard_cooldown_sessions")
    @classmethod
    def validate_session_counts(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("Session counts must be non-negative")
        return value
    top_k: int = 10
    frontend_origin: str = "http://localhost:5500"
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        extra="ignore",
    )


settings = Settings()
