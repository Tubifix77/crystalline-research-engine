import hashlib
import json

import pytest

from scripts.validate_gold_calibration import (
    CalibrationValidationError,
    validate_calibration,
)


def _manifest_hash(entries):
    fields = (
        "document_id", "source_uri", "source_sha256",
        "extracted_text_sha256", "extraction_version", "extraction_method",
    )
    rows = [{key: item[key] for key in fields} for item in entries]
    rows.sort(key=lambda item: (item["document_id"], item["source_uri"]))
    payload = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def _fixture():
    extracted = "A metamaterial uses a designed microstructure to control its response."
    quote = "designed microstructure to control its response"
    start = extracted.index(quote)
    doc = {
        "document_id": "doc-1",
        "title": "Synthetic test source",
        "source_uris": ["https://example.test/source"],
        "source_sha256": "a" * 64,
        "extracted_text_sha256": hashlib.sha256(extracted.encode()).hexdigest(),
        "extraction_version": "test-v1",
        "extraction_method": "test",
        "extracted_text": extracted,
        "passages": [{
            "passage_id": "passage-1",
            "char_start": 0,
            "char_end": len(extracted),
            "text": extracted,
        }],
    }
    manifest = [{
        "document_id": doc["document_id"],
        "source_uri": doc["source_uris"][0],
        "source_sha256": doc["source_sha256"],
        "extracted_text_sha256": doc["extracted_text_sha256"],
        "extraction_version": doc["extraction_version"],
        "extraction_method": doc["extraction_method"],
    }]
    packet = {
        "packet_type": "human_gold_annotation_source_inventory",
        "status": "source_inventory_only_not_a_benchmark",
        "source_manifest": manifest,
        "source_manifest_sha256": _manifest_hash(manifest),
        "documents": [doc],
    }
    source = dict(manifest[0], title=doc["title"])
    calibration = {
        "schema_version": 1,
        "dataset_id": "test-calibration",
        "dataset_version": "0.1.0-draft",
        "status": "draft_calibration_not_gold",
        "source_inventory_manifest_sha256": packet["source_manifest_sha256"],
        "calibration_source_manifest_sha256": _manifest_hash(manifest),
        "source_documents": [source],
        "annotation_boundary": {
            "candidate_evidence_are_not_gold": True,
            "no_relevance_or_relationship_labels_supplied": True,
            "no_answerability_labels_supplied": True,
            "no_system_runs_or_model_answers_supplied": True,
            "human_review_required_before_annotation": True,
        },
        "cases": [{
            "case_id": "cal-1",
            "question": "What controls the material response?",
            "task_type": "single_source",
            "scope": "test",
            "review_status": "draft_question_requires_human_review",
            "annotation_status": "not_annotated",
            "answerability": "not_assessed",
            "candidate_evidence": [{
                "anchor_id": "cal-1-anchor-1",
                "document_id": "doc-1",
                "source_uri": "https://example.test/source",
                "passage_id": "passage-1",
                "char_start": start,
                "char_end": start + len(quote),
                "exact_quote": quote,
                "review_status": "candidate_anchor_not_human_verified",
                "annotation_status": "not_annotated",
            }],
        }],
    }
    return calibration, packet


def test_calibration_validates_source_manifest_and_exact_passage_anchor():
    calibration, packet = _fixture()
    report = validate_calibration(calibration, packet)
    assert report["status"] == "PASS"
    assert report["case_count"] == 1
    assert report["candidate_anchor_count"] == 1


def test_calibration_rejects_tampered_quote_or_offset():
    calibration, packet = _fixture()
    calibration["cases"][0]["candidate_evidence"][0]["exact_quote"] = "different quote"
    with pytest.raises(CalibrationValidationError, match="exact extracted-text offsets"):
        validate_calibration(calibration, packet)


def test_calibration_rejects_stale_source_manifest():
    calibration, packet = _fixture()
    calibration["source_inventory_manifest_sha256"] = "0" * 64
    with pytest.raises(CalibrationValidationError, match="different source inventory"):
        validate_calibration(calibration, packet)


def test_calibration_rejects_gold_labels_in_draft():
    calibration, packet = _fixture()
    calibration["cases"][0]["candidate_evidence"][0]["relevance_grade"] = 3
    with pytest.raises(CalibrationValidationError, match="must not contain gold evidence labels"):
        validate_calibration(calibration, packet)


def test_calibration_rejects_anchor_outside_passage():
    calibration, packet = _fixture()
    anchor = calibration["cases"][0]["candidate_evidence"][0]
    anchor["char_start"] = 0
    anchor["char_end"] = 12
    anchor["exact_quote"] = "not matching"
    with pytest.raises(CalibrationValidationError):
        validate_calibration(calibration, packet)


def test_calibration_rejects_non_exported_or_challenge_inventory():
    calibration, packet = _fixture()
    packet["status"] = "INCOMPLETE"
    with pytest.raises(CalibrationValidationError, match="not marked source_inventory_only_not_a_benchmark"):
        validate_calibration(calibration, packet)


def test_checked_in_calibration_batch_has_twelve_unannotated_questions():
    from pathlib import Path

    data = json.loads(
        (Path(__file__).parents[1] / "evals" / "gold_calibration_batch.json").read_text(encoding="utf-8")
    )
    assert data["status"] == "draft_calibration_not_gold"
    assert len(data["cases"]) == 12
    assert len({case["case_id"] for case in data["cases"]}) == 12
    assert all(case["annotation_status"] == "not_annotated" for case in data["cases"])
    assert all(case["answerability"] == "not_assessed" for case in data["cases"])
