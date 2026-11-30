"""Heuristic token estimate shared by ingestion chunking and RAG context assembly."""

from __future__ import annotations


def estimate_tokens(text: str) -> int:
    """Cheap upper-bound token estimate without a real tokenizer.

    XLM-RoBERTa (bge-m3) often splits Persian into short subwords, so we
    treat every 2 characters as one token, with a floor of the whitespace
    word count.
    """
    if not text:
        return 0
    by_chars = max(1, (len(text) + 1) // 2)
    by_words = len(text.split())
    return max(by_chars, by_words)
