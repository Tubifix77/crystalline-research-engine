import hashlib
import json
import sqlite3

from scripts.export_gold_annotation_packet import export_annotation_packet


def _workspace(path, *, challenge=False):
    raw = b"<html>real source</html>"
    text = "A sufficiently useful research passage." if not challenge else "Verify you are human reCAPTCHA"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE documents (
            document_id TEXT PRIMARY KEY,
            content_sha256 TEXT NOT NULL,
            original_content BLOB NOT NULL
        );
        CREATE TABLE document_extractions (
            extraction_id TEXT PRIMARY KEY,
            document_id TEXT NOT NULL,
            media_type TEXT,
            title TEXT,
            metadata_json TEXT,
            extracted_text TEXT,
            extraction_status TEXT,
            extraction_method TEXT,
            extractor_version TEXT,
            warnings_json TEXT
        );
        CREATE TABLE source_locations (
            document_id TEXT NOT NULL,
            source_uri TEXT NOT NULL
        );
        CREATE TABLE passages (
            span_id TEXT PRIMARY KEY,
            extraction_id TEXT NOT NULL,
            ordinal INTEGER,
            text TEXT,
            char_start INTEGER,
            char_end INTEGER,
            page_number INTEGER,
            paragraph_number INTEGER,
            section_path_json TEXT
        );
    """)
    digest = hashlib.sha256(raw).hexdigest()
    db.execute("INSERT INTO documents VALUES (?, ?, ?)", (digest, digest, raw))
    db.execute(
        "INSERT INTO document_extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("extract-1", digest, "text/html", "Test paper", "{}", text,
         "complete", "html", "6", "[]"),
    )
    db.execute(
        "INSERT INTO source_locations VALUES (?, ?)",
        (digest, "https://example.test/paper"),
    )
    db.execute(
        "INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("passage-1", "extract-1", 0, text, 0, len(text), None, 1, "[]"),
    )
    db.commit()
    db.close()
    return digest


def test_export_packet_preserves_provenance_and_exact_passage_offsets(tmp_path):
    database = tmp_path / "workspace.sqlite3"
    document_id = _workspace(database)

    packet = export_annotation_packet(str(database))

    assert packet["status"] == "source_inventory_only_not_a_benchmark"
    assert packet["document_count"] == 1
    document = packet["documents"][0]
    assert document["document_id"] == document_id
    assert document["source_sha256"] == hashlib.sha256(b"<html>real source</html>").hexdigest()
    assert document["passages"][0]["offset_valid"] is True
    assert packet["source_manifest_sha256"] == hashlib.sha256(
        json.dumps(
            packet["source_manifest"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def test_export_packet_flags_challenge_content_instead_of_silently_excluding_it(tmp_path):
    database = tmp_path / "workspace.sqlite3"
    _workspace(database, challenge=True)

    packet = export_annotation_packet(str(database))

    assert packet["document_count"] == 1
    assert "possible_browser_challenge" in packet["documents"][0]["review_flags"]


def test_export_packet_rejects_tampered_passage_offsets(tmp_path):
    database = tmp_path / "workspace.sqlite3"
    _workspace(database)
    db = sqlite3.connect(database)
    db.execute("UPDATE passages SET char_end = 3 WHERE span_id = 'passage-1'")
    db.commit()
    db.close()

    packet = export_annotation_packet(str(database))

    assert packet["documents"][0]["passages"][0]["offset_valid"] is False
    assert "passage_offset_errors" in packet["documents"][0]["review_flags"]
