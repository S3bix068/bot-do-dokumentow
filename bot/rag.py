"""Wyszukiwanie fragmentów (RAG) i generowanie odpowiedzi przez Ollamę."""
import re
from collections.abc import Iterator

import numpy as np
import ollama

from . import config
from .documents import Chunk, load_chunks

# Dopytanie zaczyna się od "a"/"i" albo odnosi się do czegoś zaimkiem.
FOLLOW_UP = re.compile(r"^(a|i)\b|\b(to|tego|tym|nim|niej|jej|ich|tam)\b", re.IGNORECASE)
CJK = re.compile(r"[\u3400-\u9fff]")


def embed(texts: list[str]) -> np.ndarray:
    vectors = np.array(ollama.embed(model=config.EMBED_MODEL, input=texts).embeddings)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


class Index:
    def __init__(self) -> None:
        self.chunks = load_chunks(config.DOCS_DIR, config.CHUNK_SIZE)
        if not self.chunks:
            raise RuntimeError(f"Brak dokumentów w folderze {config.DOCS_DIR}")
        texts = [c.text for c in self.chunks]
        # Porcjami, żeby duże dokumenty nie szły do modelu w jednym żądaniu.
        self.vectors = np.vstack([embed(texts[i : i + 32]) for i in range(0, len(texts), 32)])

    def search(self, query: str) -> list[tuple[Chunk, float]]:
        scores = self.vectors @ embed([query])[0]
        best = np.argsort(scores)[::-1][: config.TOP_K]
        return [(self.chunks[i], float(scores[i])) for i in best if scores[i] >= config.MIN_SCORE]


def find_context(index: Index, question: str, previous: str | None) -> list[tuple[Chunk, float]]:
    hits = index.search(question)
    # Krótkie dopytanie ("a ile to kosztuje?") szukamy razem z poprzednim pytaniem.
    if not hits and previous and len(question.split()) <= 6 and FOLLOW_UP.search(question):
        hits = index.search(f"{previous} {question}")
    return hits


def answer(question: str, hits: list[tuple[Chunk, float]], history: list[dict]) -> Iterator[str]:
    # Filtr tematu: bez pasujących fragmentów w ogóle nie pytamy modelu.
    if not hits:
        yield config.REFUSAL
        return

    context = "\n\n".join(f"[{chunk.source}]\n{chunk.text}" for chunk, _ in hits)
    messages = [
        {"role": "system", "content": config.SYSTEM_PROMPT},
        *({"role": m["role"], "content": m["content"]} for m in history[-6:]),
        {"role": "user", "content": f"Fragmenty dokumentów:\n{context}\n\nPytanie: {question}"},
    ]
    response = ollama.chat(
        model=config.CHAT_MODEL,
        messages=messages,
        options={"temperature": 0.2, "num_ctx": 8192},
    )
    reply = response.message.content
    # qwen potrafi przejść na chiński, gdy nie zna odpowiedzi. Wtedy odmawiamy.
    refused = CJK.search(reply) or config.REFUSAL in reply
    yield config.REFUSAL if refused else reply
