from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://questionbank:[password]@localhost:5432/questionbank"
    model_name: str = "bkai-foundation-models/vietnamese-bi-encoder"
    similarity_threshold: float = 0.82 # ngưỡng STS đánh dấu trùng ý
    top_k: int = 10
    frontend_origin: str = "http://localhost:5500"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
