import hashlib
import json
import sqlite3

from cre.corpus_audit import audit_database, _html_list_diagnostics


def make_database(path, *, raw=b"immutable source bytes", media_type="application/pdf"):
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE documents (
                document_id TEXT PRIMARY KEY,
                content_sha256 TEXT NOT NULL,
                original_content BLOB NOT NULL
            );
            CREATE TABLE source_locations (
                source_location_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                source_uri TEXT NOT NULL
            );
            CREATE TABLE document_extractions (
                extraction_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                media_type TEXT NOT NULL,
                title TEXT NOT NULL,
                metadata_json TEXT NOT NULL,
                extracted_text TEXT NOT NULL,
                extraction_status TEXT NOT NULL,
                extraction_method TEXT NOT NULL,
                extractor_version TEXT NOT NULL,
                warnings_json TEXT NOT NULL
            );
            CREATE TABLE passages (
                span_id TEXT PRIMARY KEY,
                extraction_id TEXT NOT NULL,
                ordinal INTEGER NOT NULL,
                text TEXT NOT NULL,
                char_start INTEGER NOT NULL,
                char_end INTEGER NOT NULL,
                page_number INTEGER,
                paragraph_number INTEGER,
                section_path_json TEXT NOT NULL
            );
        """)
        digest = hashlib.sha256(raw).hexdigest()
        body = "Abstract\nA substantive research passage about active mechanical metamaterials."
        db.execute("INSERT INTO documents VALUES (?, ?, ?)", (digest, digest, raw))
        db.execute(
            "INSERT INTO source_locations VALUES (?, ?, ?)",
            ("loc-1", digest, "file:///paper.pdf"),
        )
        db.execute(
            "INSERT INTO document_extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("ext-1", digest, media_type, "A test paper",
             json.dumps({"page_count": 1}), body, "complete", "pymupdf", "5", "[]"),
        )
        paragraph = "A substantive research passage about active mechanical metamaterials."
        start = body.index(paragraph)
        db.execute(
            "INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("span-1", "ext-1", 0, paragraph, start, start + len(paragraph), 1, 1, "[]"),
        )
    return digest


def test_audit_reports_integrity_hash_and_exact_offsets(tmp_path):
    database = tmp_path / "audit.sqlite3"
    make_database(database)

    report = audit_database(str(database))

    assert report["overall_status"] == "PASS"
    assert report["integrity_check"] == "ok"
    assert report["source_hash_errors"] == 0
    assert report["offset_errors"] == 0
    assert report["documents"][0]["passage_count"] == 1
    assert report["documents"][0]["source_uris"] == ["file:///paper.pdf"]


def test_audit_detects_passage_offset_corruption(tmp_path):
    database = tmp_path / "bad-offset.sqlite3"
    make_database(database)
    with sqlite3.connect(database) as db:
        db.execute("UPDATE passages SET char_start = char_start + 1")

    report = audit_database(str(database))

    assert report["overall_status"] == "REVIEW"
    assert report["offset_errors"] == 1
    assert report["documents"][0]["offset_errors"] == [0]


def test_audit_flags_browser_challenge_text_without_modifying_database(tmp_path):
    database = tmp_path / "challenge.sqlite3"
    make_database(database)
    with sqlite3.connect(database) as db:
        db.execute("UPDATE document_extractions SET extracted_text = 'Checking your browser'")
        db.execute("UPDATE passages SET text = 'Checking your browser', char_start = 0, char_end = 21")

    report = audit_database(str(database))

    assert report["overall_status"] == "REVIEW"
    assert report["integrity_status"] == "PASS"
    assert report["documents"][0]["boilerplate_markers"][0]["marker"] == "browser_challenge"
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT extracted_text FROM document_extractions").fetchone()[0] == "Checking your browser"


def test_audit_uses_latest_extraction_for_each_document(tmp_path):
    database = tmp_path / "versions.sqlite3"
    digest = make_database(database)
    with sqlite3.connect(database) as db:
        db.execute(
            "INSERT INTO document_extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("ext-2", digest, "application/pdf", "Updated extraction",
             "{}", "new text", "complete", "pymupdf", "6", "[]"),
        )

    report = audit_database(str(database))

    assert report["document_count"] == 1
    assert report["documents"][0]["extractor_version"] == "6"
    assert report["documents"][0]["passage_count"] == 0



def test_audit_reports_html_tag_counts_and_short_passages(tmp_path):
    database = tmp_path / "html-diagnostics.sqlite3"
    raw = (
        b"<html><body><p>tiny</p><p>another short item</p>"
        b"<li>list item</li><br><div><span>layout</span></div></body></html>"
    )
    make_database(database, raw=raw, media_type="text/html")

    report = audit_database(str(database))
    document = report["documents"][0]

    assert document["html_structure"]["tag_counts"]["p"] == 2
    assert document["html_structure"]["tag_counts"]["li"] == 1
    assert document["html_structure"]["tag_counts"]["br"] == 1
    assert document["html_structure"]["tag_counts"]["div"] == 1
    assert document["short_passage_samples"][0]["length"] == len(
        "A substantive research passage about active mechanical metamaterials."
    )



def test_html_list_diagnostics_identifies_nested_blocks_and_numeric_items():
    raw = b"""
    <ol>
      <li><p>1</p><p>First numbered item with enough descriptive text.</p></li>
      <li><p>2</p><p>Second numbered item.</p></li>
    </ol>
    <ul><li>tiny</li></ul>
    """

    report = _html_list_diagnostics(raw)

    assert report["list_item_count"] == 3
    assert report["short_list_item_count"] == 3
    assert report["numeric_only_count"] == 0
    assert report["items_with_nested_blocks"] == 2
    assert report["nested_block_tag_counts"] == {"p": 4}
    assert report["short_item_samples"][0]["text"] == "tiny"
