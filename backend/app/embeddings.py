from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.config import settings


@lru_cache(maxsize=1)
def _model() -> SentenceTransformer:
    return SentenceTransformer(settings.model_name)


def embed(cleaned_text: str) -> list[float]:
    vector = _model().encode(cleaned_text, normalize_embeddings=True)
    return vector.tolist()
