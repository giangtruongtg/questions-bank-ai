from functools import lru_cache
from math import sqrt

from sentence_transformers import SentenceTransformer

from app.config import settings
from app.errors import EmbeddingUnavailableError


CHUNK_OVERLAP_TOKENS = 32


@lru_cache(maxsize=1)
def _model() -> SentenceTransformer:
    return SentenceTransformer(settings.model_name)


def _text_chunks(text: str, model: SentenceTransformer) -> tuple[list[str], list[int]]:
    tokenizer = model.tokenizer
    token_ids = tokenizer.encode(text, add_special_tokens=False)
    if not token_ids:
        return [text], [1]

    special_tokens = tokenizer.num_special_tokens_to_add(pair=False)
    chunk_size = model.max_seq_length - special_tokens
    if chunk_size <= 0:
        raise ValueError("The embedding model has no room for input tokens.")

    overlap = min(CHUNK_OVERLAP_TOKENS, chunk_size // 8)
    step = max(1, chunk_size - overlap)
    chunks: list[str] = []
    lengths: list[int] = []

    for start in range(0, len(token_ids), step):
        chunk_ids = token_ids[start : start + chunk_size]
        chunks.append(
            tokenizer.decode(
                chunk_ids,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )
        )
        lengths.append(len(chunk_ids))

    return chunks, lengths


def embed_many(cleaned_texts: list[str]) -> list[list[float]]:
    try:
        model = _model()
        groups = [_text_chunks(text, model) for text in cleaned_texts]
        flattened = [chunk for chunks, _ in groups for chunk in chunks]
        if not flattened:
            return []
        vectors = model.encode(flattened, normalize_embeddings=True)
        result: list[list[float]] = []
        offset = 0
        for _, lengths in groups:
            group_vectors = vectors[offset : offset + len(lengths)]
            offset += len(lengths)
            total_tokens = sum(lengths)
            combined = [0.0] * len(group_vectors[0])
            for vector, token_count in zip(group_vectors, lengths):
                for index, value in enumerate(vector):
                    combined[index] += float(value) * token_count
            combined = [value / total_tokens for value in combined]
            magnitude = sqrt(sum(value * value for value in combined))
            if magnitude == 0:
                raise ValueError("The embedding model returned an empty vector.")
            result.append([value / magnitude for value in combined])
        return result
    except Exception as exc:
        raise EmbeddingUnavailableError() from exc


def embed(cleaned_text: str) -> list[float]:
    return embed_many([cleaned_text])[0]
