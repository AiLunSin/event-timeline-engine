"""Offline multi-source pipeline tests."""

from __future__ import annotations

import sys

import numpy as np
import pytest

from chronicle.cluster import pipeline
from chronicle.storage import db


def test_duplicate_documents_map_to_representative_cluster(
    temp_db, monkeypatch
) -> None:
    conn = db.connect()
    doc_ids = [
        db.insert_doc(
            conn,
            {
                "source": "rss:a.example",
                "external_id": "dup-1",
                "title": "Acme launches X1 sensor",
                "url": "https://a.example/x1",
                "text": "Acme announced the X1 sensor.",
                "ts": 1002,
            },
        ),
        db.insert_doc(
            conn,
            {
                "source": "rss:b.example",
                "external_id": "dup-2",
                "title": "Acme launches X1 sensor",
                "url": "https://b.example/x1",
                "text": "Acme announced the X1 sensor.",
                "ts": 1001,
            },
        ),
        db.insert_doc(
            conn,
            {
                "source": "rss:c.example",
                "external_id": "other",
                "title": "Ocean research expedition returns",
                "url": "https://c.example/ocean",
                "text": "Researchers measured coral reef recovery.",
                "ts": 1000,
            },
        ),
    ]
    conn.close()

    monkeypatch.setattr(pipeline, "deduplicate", lambda *args, **kwargs: [0, 0, 2])
    monkeypatch.setattr(
        pipeline, "encode", lambda texts: np.ones((len(texts), 2), dtype=np.float32)
    )
    monkeypatch.setattr(
        pipeline,
        "cluster_embeddings",
        lambda X, **kwargs: (
            np.array([0, -1], dtype=np.int32),
            np.array([0.9, 0.0], dtype=np.float32),
        ),
    )

    assert pipeline.run_batch() == 1

    conn = db.connect()
    clusters = db.get_clusters(conn)
    conn.close()

    assert len(clusters) == 1
    cluster_id = next(iter(clusters))
    members = {document["id"] for document in clusters[cluster_id]["docs"]}
    assert members == {doc_ids[0], doc_ids[1]}
    assert doc_ids[2] not in members
    assert cluster_id == pipeline._cluster_id([doc_ids[0]])


def test_multisource_documents_form_one_cluster(temp_db, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "hdbscan", None)
    monkeypatch.setattr(pipeline.settings, "embedding_backend", "tfidf")
    monkeypatch.setattr(pipeline.settings, "cluster_min_size", 2)
    monkeypatch.setattr(pipeline.settings, "dedup_threshold", 0.99)

    documents = [
        {
            "source": "rss:a.example",
            "external_id": "a1",
            "title": "Acme launches X1 sensor",
            "url": "https://a.example/x1",
            "text": "Acme announced the X1 sensor with a new battery for industrial use.",
            "ts": 1000,
        },
        {
            "source": "rss:b.example",
            "external_id": "b1",
            "title": "Acme launches X1 sensor device",
            "url": "https://b.example/x1",
            "text": "Acme announced the X1 sensor with a new battery for industrial use.",
            "ts": 1001,
        },
        {
            "source": "baidu_hot",
            "external_id": "baidu-x1",
            "title": "Acme X1 sensor launches",
            "url": "https://www.baidu.com/s?wd=acme-x1",
            "text": "Acme announced the X1 sensor with a new battery for industrial use.",
            "ts": 1002,
        },
        {
            "source": "rss:c.example",
            "external_id": "ocean",
            "title": "Ocean research expedition returns",
            "url": "https://c.example/ocean",
            "text": "Researchers measured coral reef recovery in the Pacific Ocean.",
            "ts": 1003,
        },
    ]

    conn = db.connect()
    document_ids = [db.insert_doc(conn, document) for document in documents]
    conn.close()

    assert pipeline.run_batch() >= 1

    conn = db.connect()
    clusters = db.get_clusters(conn)
    conn.close()

    matching = [
        payload
        for payload in clusters.values()
        if any(document["id"] == document_ids[0] for document in payload["docs"])
    ]
    assert matching, "expected the Acme documents to form a cluster"
    payload = matching[0]
    sources = {document["source"] for document in payload["docs"]}
    assert len(payload["docs"]) >= 2
    assert len(sources) >= 2
    assert payload["docs"] == sorted(
        payload["docs"], key=lambda document: document["ts"], reverse=True
    )
