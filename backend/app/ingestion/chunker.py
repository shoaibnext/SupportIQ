"""Text chunking for ingestion.

Splits extracted page text into overlapping chunks sized for retrieval.
Overlap keeps context intact across chunk boundaries (headings, sentence
fragments) and improves hit-rate for passage-spanning queries.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    content: str
    page_number: int


def chunk_text(
    pages: list[tuple[str, int]],
    *,
    max_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[Chunk]:
    """Convert (text, page_number) page pairs into overlapping text chunks."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if overlap_tokens < 0 or overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be >= 0 and < max_tokens")

    chunks: list[Chunk] = []

    for text, page_number in pages:
        words = text.split()
        if not words:
            continue
        start = 0
        while start < len(words):
            end = min(start + max_tokens, len(words))
            content = " ".join(words[start:end])
            if content:
                chunks.append(Chunk(content=content, page_number=page_number))
            if end == len(words):
                break
            start = max(end - overlap_tokens, start + 1)

    return chunks
