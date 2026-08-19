from openai import OpenAI
import config
from storage.redis_cache import get_cached_embedding, cache_embedding


client = OpenAI(
    api_key=config.OPENAI_API_KEY,
    base_url=config.OPENAI_BASE_URL,
)


def reload_embedding_client() -> None:
    global client
    client = OpenAI(api_key=config.OPENAI_API_KEY, base_url=config.OPENAI_BASE_URL)


def get_embedding(text: str) -> list[float]:
    cached = get_cached_embedding(text)
    if cached:
        return cached
    response = client.embeddings.create(
        model=config.EMBEDDING_MODEL,
        input=text,
    )
    embedding = response.data[0].embedding
    cache_embedding(text, embedding)
    return embedding


def get_embeddings_batch(texts: list[str], batch_size: int = 20) -> list[list[float]]:
    embeddings: list[list[float]] = []
    uncached_texts: list[str] = []
    uncached_indices: list[int] = []

    for i, text in enumerate(texts):
        cached = get_cached_embedding(text)
        if cached:
            embeddings.append(cached)
        else:
            embeddings.append([])
            uncached_texts.append(text)
            uncached_indices.append(i)

    for start in range(0, len(uncached_texts), batch_size):
        batch = uncached_texts[start : start + batch_size]
        batch_indices = uncached_indices[start : start + batch_size]
        response = client.embeddings.create(
            model=config.EMBEDDING_MODEL,
            input=batch,
        )
        for j, data in enumerate(response.data):
            emb = data.embedding
            original_idx = batch_indices[j]
            embeddings[original_idx] = emb
            cache_embedding(batch[j], emb)

    return embeddings
