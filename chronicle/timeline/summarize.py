from __future__ import annotations

import logging
import re
from typing import Dict, List

import httpx
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from chronicle.config import settings

logger = logging.getLogger(__name__)


def summarize(docs: List[Dict], max_sentences: int = 3) -> str:
    if max_sentences <= 0:
        return ""
    texts = [d.get("text") or d.get("title") or "" for d in docs]
    joined = " ".join(texts)
    sents = re.split(r"(?<=[.!?])\s+", joined)
    if len(sents) <= max_sentences:
        return " ".join(sents[:max_sentences]).strip()
    try:
        vec = TfidfVectorizer(max_features=2048).fit(sents)
    except ValueError:
        return " ".join(sents[:max_sentences]).strip()
    X = vec.transform(sents).toarray()
    scores = X.sum(axis=1)
    idx = np.argsort(scores)[::-1][:max_sentences]
    idx.sort()
    return " ".join([sents[i] for i in idx]).strip()


def summarize_event(
    docs: List[Dict],
    max_sentences: int = 3,
    *,
    client: httpx.Client | None = None,
) -> str:
    """Summarize an event with optional LLM support and extractive fallback."""
    extractive = summarize(docs, max_sentences=max_sentences)
    if not docs or not settings.llm_enabled or not settings.llm_api_key.strip():
        return extractive
    try:
        return _summarize_with_llm(
            docs,
            max_sentences=max_sentences,
            client=client,
        )
    except Exception as exc:
        logger.warning("LLM summary failed; falling back: %s", type(exc).__name__)
        return extractive


def _summarize_with_llm(
    docs: List[Dict],
    *,
    max_sentences: int,
    client: httpx.Client | None = None,
) -> str:
    prompt = _build_prompt(docs, max_sentences=max_sentences)
    payload = {
        "model": settings.llm_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You summarize news events. Use only the supplied items. "
                    "Do not invent facts. Return plain text."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    owned = client is None
    http_client = client or httpx.Client(timeout=settings.llm_timeout)
    try:
        response = http_client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
        raw_content = data["choices"][0]["message"]["content"]
        content = str(raw_content).strip() if raw_content is not None else ""
    finally:
        if owned:
            http_client.close()
    if not content:
        raise ValueError("empty LLM response")
    return content


def _build_prompt(docs: List[Dict], *, max_sentences: int) -> str:
    items: list[str] = []
    for index, document in enumerate(docs, start=1):
        title = (document.get("title") or "").strip()
        text = (document.get("text") or "").strip()
        items.append(f"[{index}] {title}\n{text}")
    body = "\n\n".join(items)[: settings.llm_max_input_chars]
    return (
        f"Summarize the event in at most {max_sentences} sentences. "
        "Use only the items below. Output plain text without a heading.\n\n"
        f"{body}"
    )
