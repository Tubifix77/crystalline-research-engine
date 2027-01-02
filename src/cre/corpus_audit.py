"""Read-only quality audit for a local CRE research corpus."""
from __future__ import annotations

import argparse
from collections import Counter
from html.parser import HTMLParser
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from statistics import median
from typing import Any, Dict, List


_BOILERPLATE_PATTERNS = {
    "browser_challenge": re.compile(r"checking your browser|verify you are human|recaptcha", re.I),
    "navigation": re.compile(r"skip to main content|main navigation|menu\s+search", re.I),
    "cookie_banner": re.compile(r"accept all cookies|cookie preferences|cookie settings", re.I),
    "access_prompt": re.compile(r"sign in to continue|institutional access|purchase this article", re.I),
    "download_stamp": re.compile(r"downloaded from", re.I),
}



class _HTMLTagCounter(HTMLParser):
    """Count source markup tags without modifying or interpreting the document."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.counts = Counter()

    def handle_starttag(self, tag, attrs):
        self.counts[tag.lower()] += 1

    def handle_startendtag(self, tag, attrs):
        self.counts[tag.lower()] += 1


def _html_structure_diagnostics(raw: bytes) -> Dict[str, Any]:
    """Summarize source tag frequencies to diagnose HTML passage fragmentation."""
    parser = _HTMLTagCounter()
    parser.feed(raw.decode("utf-8", errors="replace"))
    counts = parser.counts
    relevant = (
        "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr",
        "blockquote", "br", "div", "section", "article", "span",
    )
    return {
        "tag_counts": {tag: counts[tag] for tag in relevant if counts[tag]},
        "total_start_tags": sum(counts.values()),
        "top_tags": dict(counts.most_common(15)),
    }

class _HTMLListDiagnostics(HTMLParser):
    """Measure list-item text and nested block markup in the original HTML."""

    BLOCK_TAGS = {
        "p", "div", "section", "article", "h1", "h2", "h3",
        "h4", "h5", "h6", "ul", "ol", "table", "tr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if self.stack and tag in self.BLOCK_TAGS:
            self.stack[-1]["nested_blocks"][tag] += 1
        if tag == "li":
            item = {"parts": [], "nested_blocks": Counter()}
            self.items.append(item)
            self.stack.append(item)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag.lower() == "li" and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.stack:
            self.stack[-1]["parts"].append(data)


def _html_list_diagnostics(raw: bytes) -> Dict[str, Any]:
    """Report whether short extracted passages correspond to short/nested list items."""
    parser = _HTMLListDiagnostics()
    parser.feed(raw.decode("utf-8", errors="replace"))
    rows = []
    nested_count = 0
    for ordinal, item in enumerate(parser.items):
        text = " ".join(" ".join(item["parts"]).split())
        nested = dict(item["nested_blocks"])
        nested_count += int(bool(nested))
        rows.append({
            "ordinal": ordinal,
            "length": len(text),
            "numeric_only": bool(text) and bool(re.fullmatch(r"[\\d.()\\[\\]-]+", text)),
            "nested_block_tags": nested,
            "text": text,
        })
    short = [row for row in rows if row["length"] < 80]
    return {
        "list_item_count": len(rows),
        "short_list_item_count": len(short),
        "numeric_only_count": sum(row["numeric_only"] for row in rows),
        "items_with_nested_blocks": nested_count,
        "nested_block_tag_counts": dict(Counter(
            tag for row in rows for tag, count in row["nested_block_tags"].items()
            for _ in range(count)
        )),
        "short_item_samples": sorted(
            short, key=lambda row: (row["length"], row["ordinal"])
        )[:20],
    }


def _connect_readonly(database: str) -> sqlite3.Connection:
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("Research database not found: " + str(path))
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def audit_database(database: str) -> Dict[str, Any]:
    """Inspect latest extraction per document without modifying the database."""
    db = _connect_readonly(database)
    db.row_factory = sqlite3.Row
    try:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = [dict(row) for row in db.execute("PRAGMA foreign_key_check")]
        latest = db.execute("""
            SELECT e.rowid AS extraction_rowid, e.extraction_id, e.document_id,
                   e.media_type, e.title, e.metadata_json, e.extracted_text,
                   e.extraction_status, e.extraction_method, e.extractor_version,
                   e.warnings_json, d.content_sha256, d.original_content
            FROM document_extractions e
            JOIN documents d ON d.document_id = e.document_id
            WHERE e.rowid = (
                SELECT MAX(e2.rowid) FROM document_extractions e2
                WHERE e2.document_id = e.document_id
            )
            ORDER BY e.rowid
        """).fetchall()

        documents: List[Dict[str, Any]] = []
        total_passages = total_offset_errors = total_hash_errors = 0

        for extraction in latest:
            passages = db.execute("""
                SELECT span_id, ordinal, text, char_start, char_end, page_number,
                       paragraph_number, section_path_json
                FROM passages WHERE extraction_id = ? ORDER BY ordinal
            """, (extraction["extraction_id"],)).fetchall()
            text = extraction["extracted_text"]
            lengths = [len(row["text"]) for row in passages]
            offset_errors, boilerplate = [], []
            figure_captions = 0

            for row in passages:
                start, end = row["char_start"], row["char_end"]
                if start < 0 or end < start or end > len(text) or text[start:end] != row["text"]:
                    offset_errors.append(row["ordinal"])
                for label, pattern in _BOILERPLATE_PATTERNS.items():
                    if pattern.search(row["text"]):
                        boilerplate.append({"passage": row["ordinal"], "marker": label})
                if re.match(r"^(figure|fig\.|table)\s+\d", row["text"].strip(), re.I):
                    figure_captions += 1

            actual_hash = hashlib.sha256(extraction["original_content"]).hexdigest()
            hash_ok = actual_hash == extraction["content_sha256"] == extraction["document_id"]
            source_rows = db.execute(
                "SELECT source_uri FROM source_locations WHERE document_id = ? ORDER BY source_uri",
                (extraction["document_id"],),
            ).fetchall()
            samples = []
            if passages:
                chosen = [passages[0]]
                if len(passages) > 2:
                    chosen.append(passages[len(passages) // 2])
                if len(passages) > 1:
                    chosen.append(passages[-1])
                for row in chosen:
                    samples.append({
                        "ordinal": row["ordinal"],
                        "page": row["page_number"],
                        "text": row["text"][:700],
                    })

            metadata = json.loads(extraction["metadata_json"] or "{}")
            warnings = json.loads(extraction["warnings_json"] or "[]")
            tiny_count = sum(length < 80 for length in lengths)
            short_samples = [
                {"ordinal": row["ordinal"], "length": len(row["text"]), "text": row["text"][:240]}
                for row in sorted(passages, key=lambda item: (len(item["text"]), item["ordinal"]))
                if len(row["text"]) < 80
            ][:20]
            html_diagnostics = (
                _html_structure_diagnostics(extraction["original_content"])
                if extraction["media_type"] == "text/html" else None
            )
            html_list_diagnostics = (
                _html_list_diagnostics(extraction["original_content"])
                if extraction["media_type"] == "text/html" else None
            )
            documents.append({
                "document_id": extraction["document_id"],
                "title": extraction["title"],
                "media_type": extraction["media_type"],
                "extractor_version": extraction["extractor_version"],
                "extraction_method": extraction["extraction_method"],
                "extraction_status": extraction["extraction_status"],
                "source_uris": [row["source_uri"] for row in source_rows],
                "original_bytes": len(extraction["original_content"]),
                "source_hash_ok": hash_ok,
                "extracted_characters": len(text),
                "passage_count": len(passages),
                "passage_length": {
                    "min": min(lengths) if lengths else 0,
                    "median": median(lengths) if lengths else 0,
                    "mean": round(sum(lengths) / len(lengths), 1) if lengths else 0,
                    "max": max(lengths) if lengths else 0,
                    "under_80_chars": tiny_count,
                },
                "page_count": metadata.get("page_count"),
                "pages_with_passages": len({row["page_number"] for row in passages if row["page_number"] is not None}),
                "figure_or_table_caption_passages": figure_captions,
                "boilerplate_markers": boilerplate,
                "html_structure": html_diagnostics,
                "html_list_structure": html_list_diagnostics,
                "short_passage_samples": short_samples,
                "offset_errors": offset_errors,
                "warnings": warnings,
                "samples": samples,
            })
            total_passages += len(passages)
            total_offset_errors += len(offset_errors)
            total_hash_errors += int(not hash_ok)

        quality_flags = []
        for document in documents:
            if document["passage_count"] == 0:
                quality_flags.append({
                    "document_id": document["document_id"],
                    "flag": "no_passages",
                })
            for marker in document["boilerplate_markers"]:
                quality_flags.append({
                    "document_id": document["document_id"],
                    "flag": marker["marker"],
                    "passage": marker["passage"],
                })
            lengths = document["passage_length"]
            if document["passage_count"] >= 10 and lengths["under_80_chars"] / document["passage_count"] > 0.5:
                quality_flags.append({
                    "document_id": document["document_id"],
                    "flag": "high_fraction_of_short_passages",
                    "under_80_chars": lengths["under_80_chars"],
                    "passage_count": document["passage_count"],
                })

        integrity_status = (
            "PASS" if integrity == "ok" and not foreign_key_errors
            and not total_offset_errors and not total_hash_errors
            and documents
            and all(d["extraction_status"] == "complete" for d in documents)
            else "REVIEW"
        )
        return {
            "database": str(Path(database).expanduser().resolve()),
            "integrity_check": integrity,
            "integrity_status": integrity_status,
            "quality_flags": quality_flags,
            "foreign_key_errors": foreign_key_errors,
            "document_count": len(documents),
            "total_passages": total_passages,
            "offset_errors": total_offset_errors,
            "source_hash_errors": total_hash_errors,
            "documents": documents,
            "overall_status": "REVIEW" if integrity_status != "PASS" or quality_flags else "PASS",
        }
    finally:
        db.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit of CRE source extraction quality and provenance."
    )
    parser.add_argument("--db", required=True, help="SQLite research workspace")
    parser.add_argument("--json-output", help="optional path to save the complete JSON report")
    args = parser.parse_args(argv)
    try:
        report = audit_database(args.db)
    except Exception as error:
        print(json.dumps({"status": "ERROR", "error": type(error).__name__, "message": str(error)}, indent=2))
        return 2

    output = json.dumps(report, ensure_ascii=False, indent=2)
    print(output)
    if args.json_output:
        Path(args.json_output).expanduser().write_text(output + "\n", encoding="utf-8")
    return 0 if report["integrity_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
