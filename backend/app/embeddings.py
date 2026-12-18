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
    chunks: list[str] = []
    lengths: list[int] = []
    start = 0
    while start < len(token_ids):
        chunk_ids = token_ids[start : start + chunk_size]
        chunk_text = tokenizer.decode(
            chunk_ids,
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )
        # Decode/re-encode can shift token boundaries. Keep shrinking until
        # the exact text passed to SentenceTransformer fits its model window.
        while len(tokenizer.encode(chunk_text, add_special_tokens=False)) > chunk_size and len(chunk_ids) > 1:
            chunk_ids = chunk_ids[:-1]
            chunk_text = tokenizer.decode(
                chunk_ids,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )
        if start and len(chunk_ids) <= overlap:
            break
        chunks.append(chunk_text)
        # Count overlap tokens only in the first chunk that contains them.
        lengths.append(max(1, len(chunk_ids) - (overlap if start else 0)))
        start += max(1, len(chunk_ids) - overlap)

    return chunks, lengths


def embed_many_with_chunks(cleaned_texts: list[str]) -> list[list[tuple[list[float], int]]]:
    try:
        model = _model()
        groups = [_text_chunks(text, model) for text in cleaned_texts]
        flattened = [chunk for chunks, _ in groups for chunk in chunks]
        if not flattened:
            return []
        vectors = model.encode(flattened, normalize_embeddings=True)
        result: list[list[tuple[list[float], int]]] = []
        offset = 0
        for _, lengths in groups:
            group_vectors = vectors[offset : offset + len(lengths)]
            offset += len(lengths)
            result.append([
                ([float(value) for value in vector], token_count)
                for vector, token_count in zip(group_vectors, lengths)
            ])
        return result
    except Exception as exc:
        raise EmbeddingUnavailableError() from exc


def _centroid(chunks: list[tuple[list[float], int]]) -> list[float]:
    total_tokens = sum(length for _, length in chunks)
    combined = [0.0] * len(chunks[0][0])
    for vector, token_count in chunks:
        for index, value in enumerate(vector):
            combined[index] += value * token_count
    combined = [value / total_tokens for value in combined]
    magnitude = sqrt(sum(value * value for value in combined))
    if magnitude == 0:
        raise ValueError("The embedding model returned an empty vector.")
    return [value / magnitude for value in combined]


def embed_many_full(cleaned_texts: list[str]) -> list[tuple[list[float], list[tuple[list[float], int]]]]:
    return [
        (_centroid(chunks), chunks)
        for chunks in embed_many_with_chunks(cleaned_texts)
    ]


def embed_many(cleaned_texts: list[str]) -> list[list[float]]:
    return [centroid for centroid, _chunks in embed_many_full(cleaned_texts)]


def embed_with_chunks(cleaned_text: str) -> tuple[list[float], list[tuple[list[float], int]]]:
    return embed_many_full([cleaned_text])[0]


def embed(cleaned_text: str) -> list[float]:
    return embed_many([cleaned_text])[0]
