#!/usr/bin/env python3
"""Validate a human-review calibration batch against a read-only source inventory."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


class CalibrationValidationError(ValueError):
    """Raised when a calibration batch is stale, malformed, or overstates its status."""


_MANIFEST_FIELDS = (
    "document_id", "source_uri", "source_sha256",
    "extracted_text_sha256", "extraction_version", "extraction_method",
)


def _manifest_hash(entries):
    rows = [{key: entry[key] for key in _MANIFEST_FIELDS} for entry in entries]
    rows.sort(key=lambda item: (item["document_id"], item["source_uri"]))
    payload = json.dumps(
        rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_calibration(calibration, packet):
    """Check draft-only status, source provenance, passage membership, and exact offsets."""
    if not isinstance(packet, dict) or packet.get("packet_type") != "human_gold_annotation_source_inventory":
        raise CalibrationValidationError("input packet is not a source-inventory packet")
    if packet.get("status") != "source_inventory_only_not_a_benchmark":
        raise CalibrationValidationError("source inventory packet is not marked source_inventory_only_not_a_benchmark")
    if not isinstance(calibration, dict) or calibration.get("schema_version") != 1:
        raise CalibrationValidationError("calibration must be an object with schema_version 1")
    if calibration.get("status") != "draft_calibration_not_gold":
        raise CalibrationValidationError("calibration status must remain draft_calibration_not_gold")
    boundary = calibration.get("annotation_boundary")
    if not isinstance(boundary, dict) or not all(boundary.get(key) is True for key in (
        "candidate_evidence_are_not_gold",
        "no_relevance_or_relationship_labels_supplied",
        "no_answerability_labels_supplied",
        "no_system_runs_or_model_answers_supplied",
        "human_review_required_before_annotation",
    )):
        raise CalibrationValidationError("calibration annotation boundary is missing or unsafe")

    inventory_manifest = packet.get("source_manifest")
    if not isinstance(inventory_manifest, list):
        raise CalibrationValidationError("source inventory is missing source_manifest")
    actual_inventory_hash = _manifest_hash(inventory_manifest)
    if actual_inventory_hash != packet.get("source_manifest_sha256"):
        raise CalibrationValidationError("source inventory manifest hash is invalid")
    if calibration.get("source_inventory_manifest_sha256") != actual_inventory_hash:
        raise CalibrationValidationError("calibration was prepared from a different source inventory")

    packet_docs = {item.get("document_id"): item for item in packet.get("documents", [])}
    source_docs = calibration.get("source_documents")
    if not isinstance(source_docs, list) or not source_docs:
        raise CalibrationValidationError("calibration requires source_documents")
    source_doc_by_id = {}
    manifest_entries = []
    for source in source_docs:
        if not isinstance(source, dict) or any(
            not isinstance(source.get(key), str) or not source[key]
            for key in _MANIFEST_FIELDS
        ):
            raise CalibrationValidationError("calibration source document has incomplete provenance")
        if not re.fullmatch(r"[0-9a-f]{64}", source["source_sha256"]) or not re.fullmatch(
            r"[0-9a-f]{64}", source["extracted_text_sha256"]
        ):
            raise CalibrationValidationError("calibration source document has an invalid SHA-256")
        doc_id = source["document_id"]
        if doc_id in source_doc_by_id:
            raise CalibrationValidationError("duplicate calibration source document: " + doc_id)
        inventory_doc = packet_docs.get(doc_id)
        if inventory_doc is None:
            raise CalibrationValidationError("calibration source document is absent from inventory: " + doc_id)
        expected = {
            "document_id": inventory_doc["document_id"],
            "source_uri": (inventory_doc.get("source_uris") or [None])[0],
            "source_sha256": inventory_doc["source_sha256"],
            "extracted_text_sha256": inventory_doc["extracted_text_sha256"],
            "extraction_version": inventory_doc["extraction_version"],
            "extraction_method": inventory_doc["extraction_method"],
        }
        if any(source.get(key) != value for key, value in expected.items()):
            raise CalibrationValidationError("calibration source provenance differs from inventory: " + doc_id)
        if hashlib.sha256(inventory_doc["extracted_text"].encode("utf-8")).hexdigest() != source["extracted_text_sha256"]:
            raise CalibrationValidationError("inventory extracted-text hash is invalid: " + doc_id)
        source_doc_by_id[doc_id] = (source, inventory_doc)
        manifest_entries.append(source)

    actual_calibration_hash = _manifest_hash(manifest_entries)
    if calibration.get("calibration_source_manifest_sha256") != actual_calibration_hash:
        raise CalibrationValidationError("calibration source-manifest hash is invalid")

    cases = calibration.get("cases")
    if not isinstance(cases, list) or not cases:
        raise CalibrationValidationError("calibration requires at least one draft question")
    case_ids = set()
    anchor_ids = set()
    checked_anchors = 0
    used_doc_ids = set()
    for case in cases:
        if not isinstance(case, dict):
            raise CalibrationValidationError("each calibration case must be an object")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in case_ids:
            raise CalibrationValidationError("case IDs must be unique non-empty strings")
        case_ids.add(case_id)
        if not isinstance(case.get("question"), str) or not case["question"].strip():
            raise CalibrationValidationError("case %s has no question" % case_id)
        if case.get("review_status") != "draft_question_requires_human_review":
            raise CalibrationValidationError("case %s is not explicitly marked for human review" % case_id)
        if case.get("annotation_status") != "not_annotated" or case.get("answerability") != "not_assessed":
            raise CalibrationValidationError("case %s contains an annotation/answerability status" % case_id)
        for forbidden in ("gold_evidence", "annotations", "adjudication", "system_runs", "answer"):
            if forbidden in case:
                raise CalibrationValidationError("draft case %s must not contain %s" % (case_id, forbidden))
        anchors = case.get("candidate_evidence")
        if not isinstance(anchors, list) or not anchors:
            raise CalibrationValidationError("case %s requires candidate evidence navigation anchors" % case_id)
        for anchor in anchors:
            if not isinstance(anchor, dict):
                raise CalibrationValidationError("case %s has an invalid candidate anchor" % case_id)
            anchor_id = anchor.get("anchor_id")
            if not isinstance(anchor_id, str) or not anchor_id or anchor_id in anchor_ids:
                raise CalibrationValidationError("candidate anchor IDs must be unique non-empty strings")
            anchor_ids.add(anchor_id)
            if anchor.get("review_status") != "candidate_anchor_not_human_verified":
                raise CalibrationValidationError("candidate anchor must remain unverified")
            if anchor.get("annotation_status") != "not_annotated":
                raise CalibrationValidationError("candidate anchor must remain unannotated")
            if any(key in anchor for key in ("relevance_grade", "relationship", "proposition")):
                raise CalibrationValidationError("candidate anchor must not contain gold evidence labels")
            doc_id = anchor.get("document_id")
            if doc_id not in source_doc_by_id:
                raise CalibrationValidationError("anchor references a source outside the calibration manifest")
            source, inventory_doc = source_doc_by_id[doc_id]
            if anchor.get("source_uri") != source["source_uri"]:
                raise CalibrationValidationError("anchor source URI does not match its document")
            passage_id = anchor.get("passage_id")
            passage = next(
                (item for item in inventory_doc.get("passages", []) if item.get("passage_id") == passage_id),
                None,
            )
            if passage is None:
                raise CalibrationValidationError("anchor passage does not belong to its source document")
            quote = anchor.get("exact_quote")
            start, end = anchor.get("char_start"), anchor.get("char_end")
            if not isinstance(quote, str) or not quote or len(quote.split()) > 25:
                raise CalibrationValidationError("anchor quote must be non-empty and at most 25 words")
            if type(start) is not int or type(end) is not int or start < 0 or end <= start:
                raise CalibrationValidationError("anchor has invalid character offsets")
            pstart, pend = passage.get("char_start"), passage.get("char_end")
            extracted = inventory_doc["extracted_text"]
            if type(pstart) is not int or type(pend) is not int or pstart < 0 or pend <= pstart:
                raise CalibrationValidationError("inventory passage has invalid character offsets")
            if end > len(extracted) or start < pstart or end > pend:
                raise CalibrationValidationError("anchor offsets fall outside the inventory passage")
            if extracted[start:end] != quote or passage["text"][start - pstart:end - pstart] != quote:
                raise CalibrationValidationError("anchor quote does not match exact extracted-text offsets")
            used_doc_ids.add(doc_id)
            checked_anchors += 1

    if used_doc_ids != set(source_doc_by_id):
        raise CalibrationValidationError("calibration source manifest contains unused source documents")
    return {
        "status": "PASS",
        "calibration_status": calibration["status"],
        "case_count": len(cases),
        "source_document_count": len(source_docs),
        "candidate_anchor_count": checked_anchors,
        "source_inventory_manifest_sha256": actual_inventory_hash,
        "calibration_source_manifest_sha256": actual_calibration_hash,
        "note": "Validation checks provenance and exact anchors only; it does not validate questions or create gold labels.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", required=True, help="gold_annotation_packet.json source inventory")
    parser.add_argument("--calibration", default="evals/gold_calibration_batch.json")
    args = parser.parse_args(argv)
    try:
        packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
        calibration = json.loads(Path(args.calibration).read_text(encoding="utf-8"))
        result = validate_calibration(calibration, packet)
    except Exception as error:
        print(json.dumps({"status": "FAIL", "error": type(error).__name__, "message": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
