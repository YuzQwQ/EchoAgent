from __future__ import annotations

import re
from typing import Iterable, Sequence, Tuple


def normalize_query(value: object, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("query is required")
    query = " ".join(value.strip().split())
    if len(query) > maximum:
        raise ValueError(f"query exceeds {maximum} characters")
    return query


def tokenize(value: str) -> list[str]:
    lowered = value.lower()
    tokens = re.findall(r"[a-z0-9_\-]{2,}", lowered)
    for sequence in re.findall(r"[\u4e00-\u9fff]{2,}", lowered):
        tokens.append(sequence)
        if len(sequence) > 2:
            tokens.extend(sequence[index : index + 2] for index in range(len(sequence) - 1))
    return list(dict.fromkeys(tokens))


def lexical_score(query: str, weighted_fields: Sequence[Tuple[str, int]]) -> int:
    normalized_query = query.lower()
    query_tokens = tokenize(query)
    score = 0
    for raw_text, weight in weighted_fields:
        text = str(raw_text or "").lower()
        if not text:
            continue
        if normalized_query == text:
            score += weight * 8
        elif normalized_query in text:
            score += weight * 4
        text_tokens = set(tokenize(text))
        score += sum(weight for token in query_tokens if token in text_tokens or token in text)
    return score


def bounded_snippet(value: object, maximum: int) -> tuple[str, bool]:
    text = str(value or "").strip()
    if len(text) <= maximum:
        return text, False
    suffix = "...[truncated]"
    return text[: max(0, maximum - len(suffix))] + suffix, True


def clamp_limit(value: object, default: int, maximum: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return min(maximum, max(1, parsed))
