"""Export a read-only corpus snapshot for human gold-set annotation.

The export contains source identifiers, hashes, extraction provenance, exact
passage text, and offsets. It does not create labels or a benchmark.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from statistics import median


_CHALLENGE = re.compile(
    r"checking your browser|verify you are human|recaptcha|access denied",
    re.IGNORECASE,
)


def export_annotation_packet(database: str) -> dict:
    """Read the latest extraction for each document without changing the DB."""
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("Research database not found: " + str(path))

    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError("SQLite integrity check failed: " + str(integrity))
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("SQLite foreign-key check failed")

        rows = db.execute("""
            SELECT e.extraction_id, e.document_id, e.media_type, e.title,
                   e.metadata_json, e.extracted_text, e.extraction_status,
                   e.extraction_method, e.extractor_version, e.warnings_json,
                   d.content_sha256, d.original_content
            FROM document_extractions e
            JOIN documents d ON d.document_id = e.document_id
            WHERE e.rowid = (
                SELECT MAX(e2.rowid) FROM document_extractions e2
                WHERE e2.document_id = e.document_id
            )
            ORDER BY e.document_id
        """).fetchall()

        documents = []
        manifest = []
        for row in rows:
            passages = db.execute("""
                SELECT span_id, ordinal, text, char_start, char_end,
                       page_number, paragraph_number, section_path_json
                FROM passages
                WHERE extraction_id = ?
                ORDER BY ordinal
            """, (row["extraction_id"],)).fetchall()
            extracted_text = row["extracted_text"]
            actual_source_hash = hashlib.sha256(row["original_content"]).hexdigest()
            if actual_source_hash != row["content_sha256"]:
                raise ValueError("Source-byte hash mismatch: " + row["document_id"])
            text_hash = hashlib.sha256(extracted_text.encode("utf-8")).hexdigest()
            source_rows = db.execute("""
                SELECT source_uri FROM source_locations
                WHERE document_id = ? ORDER BY source_uri
            """, (row["document_id"],)).fetchall()
            source_uris = [item["source_uri"] for item in source_rows]

            passage_rows = []
            offset_errors = []
            lengths = []
            for passage in passages:
                start, end = passage["char_start"], passage["char_end"]
                exact = (
                    start >= 0 and end >= start and end <= len(extracted_text)
                    and extracted_text[start:end] == passage["text"]
                )
                if not exact:
                    offset_errors.append(passage["ordinal"])
                lengths.append(len(passage["text"]))
                try:
                    section_path = json.loads(passage["section_path_json"] or "[]")
                except (TypeError, json.JSONDecodeError):
                    section_path = []
                passage_rows.append({
                    "passage_id": passage["span_id"],
                    "ordinal": passage["ordinal"],
                    "text": passage["text"],
                    "char_start": start,
                    "char_end": end,
                    "page_number": passage["page_number"],
                    "paragraph_number": passage["paragraph_number"],
                    "section_path": section_path,
                    "offset_valid": exact,
                })

            warnings = json.loads(row["warnings_json"] or "[]")
            review_flags = []
            if row["extraction_status"] != "complete":
                review_flags.append("extraction_not_complete")
            if offset_errors:
                review_flags.append("passage_offset_errors")
            if _CHALLENGE.search(extracted_text):
                review_flags.append("possible_browser_challenge")
            if lengths and len(lengths) >= 10 and sum(n < 80 for n in lengths) / len(lengths) > 0.5:
                review_flags.append("high_fraction_of_short_passages")
            if not source_uris:
                review_flags.append("missing_source_uri")

            metadata = json.loads(row["metadata_json"] or "{}")
            document = {
                "document_id": row["document_id"],
                "title": row["title"],
                "media_type": row["media_type"],
                "source_uris": source_uris,
                "source_sha256": actual_source_hash,
                "source_bytes": len(row["original_content"]),
                "extracted_text_sha256": text_hash,
                "extraction_version": row["extractor_version"],
                "extraction_method": row["extraction_method"],
                "extraction_status": row["extraction_status"],
                "extracted_characters": len(extracted_text),
                "passage_count": len(passage_rows),
                "passage_length": {
                    "min": min(lengths) if lengths else 0,
                    "median": median(lengths) if lengths else 0,
                    "max": max(lengths) if lengths else 0,
                    "under_80_chars": sum(n < 80 for n in lengths),
                },
                "warnings": warnings,
                "review_flags": review_flags,
                "extracted_text": extracted_text,
                "passages": passage_rows,
            }
            documents.append(document)
            for source_uri in source_uris:
                manifest.append({
                    "document_id": row["document_id"],
                    "source_uri": source_uri,
                    "source_sha256": actual_source_hash,
                    "extracted_text_sha256": text_hash,
                    "extraction_version": row["extractor_version"],
                    "extraction_method": row["extraction_method"],
                })

        manifest.sort(key=lambda item: (item["document_id"], item["source_uri"]))
        manifest_bytes = json.dumps(
            manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return {
            "schema_version": 1,
            "packet_type": "human_gold_annotation_source_inventory",
            "status": "source_inventory_only_not_a_benchmark",
            "database": str(path),
            "sqlite_integrity": integrity,
            "document_count": len(documents),
            "source_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "source_manifest": manifest,
            "documents": documents,
            "annotation_note": (
                "Review each document's review_flags and source identity before use. "
                "This packet contains no questions, relevance labels, answer labels, "
                "or adjudications. Do not treat it as a frozen gold set."
            ),
        }
    finally:
        db.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Export a read-only source/passage inventory for human gold-set annotation."
    )
    parser.add_argument("--database", required=True, help="CRE SQLite workspace")
    parser.add_argument("--output", required=True, help="JSON annotation packet output path")
    args = parser.parse_args(argv)
    packet = export_annotation_packet(args.database)
    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(packet, ensure_ascii=False, indent=2) + "\\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": "EXPORTED",
        "output": str(output),
        "document_count": packet["document_count"],
        "source_manifest_sha256": packet["source_manifest_sha256"],
        "documents_requiring_review": sum(
            bool(document["review_flags"]) for document in packet["documents"]
        ),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
