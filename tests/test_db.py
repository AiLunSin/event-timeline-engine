"""Tests for database operations."""

import json

from chronicle.storage import db


class TestDatabase:
    """Tests for database operations."""

    def test_connect_creates_tables(self, temp_db):
        """Test that connect creates necessary tables."""
        conn = db.connect()
        cursor = conn.cursor()

        # Check that tables exist
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cursor.fetchall()}

        assert "docs" in tables
        assert "vectors" in tables
        assert "clusters" in tables

        conn.close()

    def test_insert_doc(self, temp_db, sample_docs):
        """Test inserting a document."""
        conn = db.connect()
        doc_id = db.insert_doc(conn, sample_docs[0])

        assert isinstance(doc_id, int)
        assert doc_id > 0

        conn.close()

    def test_insert_multiple_docs(self, temp_db, sample_docs):
        """Test inserting multiple documents."""
        conn = db.connect()
        ids = []
        for doc in sample_docs:
            doc_id = db.insert_doc(conn, doc)
            ids.append(doc_id)

        assert len(ids) == len(sample_docs)
        assert len(set(ids)) == len(ids)  # All unique

        conn.close()

    def test_insert_doc_upserts_existing_external_id(self, temp_db, sample_docs):
        """Test that insert_doc upserts by source/external_id."""
        conn = db.connect()

        original = sample_docs[0].copy()
        doc_id_1 = db.insert_doc(conn, original)

        updated = sample_docs[0].copy()
        updated["title"] = "Updated title"
        updated["text"] = "Updated text"
        doc_id_2 = db.insert_doc(conn, updated)

        assert doc_id_1 == doc_id_2

        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM docs WHERE source=? AND external_id=?", ("test", "1")
        )
        assert cursor.fetchone()[0] == 1

        conn.close()

    def test_get_recent_docs(self, temp_db, sample_docs):
        """Test retrieving recent documents."""
        conn = db.connect()

        # Insert documents
        for doc in sample_docs:
            db.insert_doc(conn, doc)

        # Retrieve them
        docs = db.get_recent_docs(conn, limit=10)

        assert len(docs) == len(sample_docs)
        assert all("id" in doc for doc in docs)
        assert all("title" in doc for doc in docs)

        conn.close()

    def test_get_recent_docs_limit(self, temp_db, sample_docs):
        """Test limit parameter in get_recent_docs."""
        conn = db.connect()

        # Insert documents
        for doc in sample_docs:
            db.insert_doc(conn, doc)

        # Retrieve with limit
        docs = db.get_recent_docs(conn, limit=2)

        assert len(docs) == 2

        conn.close()

    def test_upsert_cluster(self, temp_db, sample_docs):
        """Test upserting cluster assignments."""
        conn = db.connect()

        # Insert a document
        doc_id = db.insert_doc(conn, sample_docs[0])

        # Assign to cluster
        db.upsert_cluster(conn, doc_id, "cluster-1", 0.95)

        # Check it was inserted
        cursor = conn.cursor()
        cursor.execute(
            "SELECT cluster_id, score FROM clusters WHERE doc_id=?", (doc_id,)
        )
        result = cursor.fetchone()

        assert result is not None
        assert result[0] == "cluster-1"
        assert abs(result[1] - 0.95) < 0.01

        conn.close()

    def test_upsert_cluster_updates(self, temp_db, sample_docs):
        """Test that upsert updates existing cluster assignments."""
        conn = db.connect()

        # Insert a document
        doc_id = db.insert_doc(conn, sample_docs[0])

        # Assign to cluster
        db.upsert_cluster(conn, doc_id, "cluster-1", 0.80)

        # Update assignment
        db.upsert_cluster(conn, doc_id, "cluster-2", 0.90)

        # Check it was updated
        cursor = conn.cursor()
        cursor.execute(
            "SELECT cluster_id, score FROM clusters WHERE doc_id=?", (doc_id,)
        )
        results = cursor.fetchall()

        assert len(results) == 1  # Should only have one entry
        assert results[0][0] == "cluster-2"

        conn.close()

    def test_get_clusters(self, temp_db, sample_docs):
        """Test retrieving clusters."""
        conn = db.connect()

        # Insert documents
        doc_ids = [db.insert_doc(conn, doc) for doc in sample_docs]

        # Assign to clusters
        db.upsert_cluster(conn, doc_ids[0], "cluster-ai", 0.9)
        db.upsert_cluster(conn, doc_ids[1], "cluster-ai", 0.85)
        db.upsert_cluster(conn, doc_ids[2], "cluster-space", 0.95)

        # Get clusters
        clusters = db.get_clusters(conn)

        assert len(clusters) == 2
        assert "cluster-ai" in clusters
        assert "cluster-space" in clusters
        assert len(clusters["cluster-ai"]["docs"]) == 2
        assert len(clusters["cluster-space"]["docs"]) == 1

        conn.close()

    def test_get_cluster_docs(self, temp_db, sample_docs):
        """Test retrieving documents for a specific cluster."""
        conn = db.connect()

        # Insert documents
        doc_ids = [db.insert_doc(conn, doc) for doc in sample_docs]

        # Assign to cluster
        db.upsert_cluster(conn, doc_ids[0], "cluster-test", 0.9)
        db.upsert_cluster(conn, doc_ids[1], "cluster-test", 0.85)

        # Get cluster docs
        docs = db.get_cluster_docs(conn, "cluster-test")

        assert len(docs) == 2
        assert all("title" in doc for doc in docs)
        assert all("score" in doc for doc in docs)

        conn.close()

    def test_get_cluster_docs_nonexistent(self, temp_db):
        """Test retrieving documents for a nonexistent cluster."""
        conn = db.connect()
        docs = db.get_cluster_docs(conn, "nonexistent-cluster")
        assert docs == []
        conn.close()

    def test_schema_v4_adds_raw_meta_and_source_runs(self, temp_db):
        """Test the schema v4 additions."""
        conn = db.connect()
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "source_runs" in tables
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(docs)").fetchall()
        }
        assert "raw_meta" in columns
        conn.close()

    def test_insert_doc_persists_raw_meta(self, temp_db, sample_docs):
        """Test raw_meta round-trips through SQLite."""
        conn = db.connect()
        doc = {**sample_docs[0], "raw_meta": {"rank": 1, "label": "热"}}
        doc_id = db.insert_doc(conn, doc)
        row = conn.execute(
            "SELECT raw_meta FROM docs WHERE id=?", (doc_id,)
        ).fetchone()
        assert json.loads(row["raw_meta"]) == {"rank": 1, "label": "热"}
        conn.close()

    def test_source_run_upsert_and_read(self, temp_db):
        """Test source run persistence and warning decoding."""
        conn = db.connect()
        run = {
            "source": "rss",
            "status": "partial",
            "last_started_at": 100,
            "last_finished_at": 102,
            "last_success_at": 102,
            "docs_fetched": 5,
            "docs_stored": 3,
            "duration_ms": 2000,
            "warnings": ["one feed failed"],
            "error": None,
            "consecutive_failures": 0,
        }
        db.upsert_source_run(conn, run)
        stored = db.get_source_run(conn, "rss")
        assert stored is not None
        assert stored["status"] == "partial"
        assert stored["warnings"] == ["one feed failed"]
        assert stored["docs_stored"] == 3

        run["status"] = "ok"
        run["warnings"] = []
        db.upsert_source_run(conn, run)
        assert db.get_source_run(conn, "rss")["status"] == "ok"
        assert len(db.get_source_runs(conn)) == 1
        conn.close()
