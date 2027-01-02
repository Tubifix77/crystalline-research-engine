"""Evaluation metrics for retrieval, citation integrity, and synthesis traceability."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Dict, Iterable, List, Optional


class EvaluationDatasetError(ValueError):
    """Raised when an evaluation dataset is malformed."""


def load_research_evaluation_dataset(path) -> dict:
    with Path(path).open("r", encoding="utf-8") as handle:
        dataset = json.load(handle)
    if not isinstance(dataset, dict) or dataset.get("schema_version") != 1:
        raise EvaluationDatasetError("evaluation dataset must be an object with schema_version 1")
    documents = dataset.get("documents", [])
    if not isinstance(documents, list):
        raise EvaluationDatasetError("documents must be an array")
    for document in documents:
        if not isinstance(document, dict) or any(
            not isinstance(document.get(key), str) or not document[key]
            for key in ("source_uri", "filename", "text")
        ):
            raise EvaluationDatasetError("each document requires source_uri, filename, and text")
    cases = dataset.get("retrieval_cases")
    if not isinstance(cases, list):
        raise EvaluationDatasetError("retrieval_cases must be an array")
    for case in cases:
        if (
            not isinstance(case, dict)
            or not isinstance(case.get("query"), str)
            or not case["query"].strip()
        ):
            raise EvaluationDatasetError("each retrieval case requires a query")
        expected = case.get("expected_evidence")
        if not isinstance(expected, list) or not expected:
            raise EvaluationDatasetError("each retrieval case requires expected_evidence selectors")
        for selector in expected:
            if not isinstance(selector, dict) or not any(
                isinstance(selector.get(key), str) and selector[key]
                for key in ("source_uri", "quote_contains")
            ):
                raise EvaluationDatasetError(
                    "each expected evidence selector needs source_uri or quote_contains"
                )
    synthesis_cases = dataset.get("synthesis_cases", [])
    if not isinstance(synthesis_cases, list):
        raise EvaluationDatasetError("synthesis_cases must be an array")
    for case in synthesis_cases:
        if not isinstance(case, dict) or not isinstance(case.get("case_id"), str):
            raise EvaluationDatasetError("each synthesis case requires a case_id")
        if not isinstance(case.get("expected_answer_evidence", []), list):
            raise EvaluationDatasetError("expected_answer_evidence must be an array")
        if not isinstance(case.get("expected_finding_types", []), list):
            raise EvaluationDatasetError("expected_finding_types must be an array")
    return dataset


def _matches_selector(item: dict, selector: dict) -> bool:
    source_uri = selector.get("source_uri")
    quote_contains = selector.get("quote_contains")
    if source_uri:
        locations = item.get("source_locations", [])
        if source_uri not in {location.get("source_uri") for location in locations}:
            return False
    if quote_contains:
        quote = item.get("quote_text", "")
        if quote_contains.casefold() not in quote.casefold():
            return False
    return True


def evaluate_retrieval(retriever, cases: Iterable[dict], *, k: int = 5, min_score: float = 0.0) -> dict:
    if type(k) is not int or k <= 0:
        raise ValueError("k must be a positive integer")
    case_reports = []
    for case in cases:
        expected = case["expected_evidence"]
        results = retriever.search(case["query"], top_k=k, min_score=min_score)
        matched_expected = set()
        relevant_ranks = []
        for rank, result in enumerate(results, start=1):
            item = {
                "quote_text": result.quote_text,
                "source_locations": result.source_locations,
            }
            for index, selector in enumerate(expected):
                if index not in matched_expected and _matches_selector(item, selector):
                    matched_expected.add(index)
                    relevant_ranks.append(rank)
                    break
        relevant_count = len(relevant_ranks)
        precision = relevant_count / float(k)
        recall = relevant_count / float(len(expected))
        reciprocal_rank = 1.0 / min(relevant_ranks) if relevant_ranks else 0.0
        case_reports.append({
            "case_id": case.get("case_id"),
            "query": case["query"],
            "expected_count": len(expected),
            "retrieved_count": len(results),
            "relevant_count": relevant_count,
            "precision_at_k": precision,
            "recall_at_k": recall,
            "reciprocal_rank": reciprocal_rank,
            "hit": bool(relevant_ranks),
        })

    if not case_reports:
        raise ValueError("at least one retrieval evaluation case is required")
    count = float(len(case_reports))
    return {
        "case_count": len(case_reports),
        "k": k,
        "precision_at_k": sum(item["precision_at_k"] for item in case_reports) / count,
        "recall_at_k": sum(item["recall_at_k"] for item in case_reports) / count,
        "mean_reciprocal_rank": sum(item["reciprocal_rank"] for item in case_reports) / count,
        "hit_rate": sum(1.0 for item in case_reports if item["hit"]) / count,
        "cases": case_reports,
    }


def evaluate_citation_integrity(store, claim_ids: Iterable[str]) -> dict:
    claim_ids = list(claim_ids)
    citations = []
    claims_without_citations = []
    for claim_id in claim_ids:
        rows = store.list_citations_for_claim(claim_id)
        if not rows:
            claims_without_citations.append(claim_id)
        citations.extend(rows)
    total = len(citations)
    integrity_passed = sum(
        1 for row in citations if row["integrity_status"] == "stored_source_match"
    )
    verified = sum(
        1 for row in citations if row["verification_status"] != "unverified"
    )
    statuses = {
        status: sum(1 for row in citations if row["verification_status"] == status)
        for status in ("supported", "contradicted", "qualified", "insufficient", "unrelated", "unverified")
    }
    return {
        "claim_count": len(claim_ids),
        "claims_without_citations": claims_without_citations,
        "citation_count": total,
        "integrity_pass_rate": integrity_passed / float(total) if total else 0.0,
        "support_verification_coverage": verified / float(total) if total else 0.0,
        "verification_status_counts": statuses,
    }


def evaluate_synthesis(
    store,
    synthesis_id: str,
    *,
    expected_answer_evidence: Optional[List[dict]] = None,
    expected_finding_types: Optional[List[str]] = None,
) -> dict:
    synthesis = store.get_research_synthesis(synthesis_id)
    if synthesis is None:
        raise ValueError("unknown synthesis: %s" % synthesis_id)

    aliases = synthesis["evidence_aliases"]
    answer_refs = synthesis["answer_evidence_refs"]
    retrieved_ids = {row["evidence_id"] for row in synthesis["evidence"]}
    answer_ids = [aliases[ref] for ref in answer_refs if ref in aliases]
    valid_answer_refs = sum(1 for ref in answer_refs if ref in aliases)
    answer_reference_validity = (
        valid_answer_refs / float(len(answer_refs)) if answer_refs else 0.0
    )

    evidence_by_id = {row["evidence_id"]: row for row in synthesis["evidence"]}
    supported = contradicted = qualified = insufficient = unrelated = unverified = 0
    conflicting = 0
    for evidence_id in answer_ids:
        citations = store.list_citations_for_evidence(evidence_id)
        statuses = {row["verification_status"] for row in citations}
        if "supported" in statuses and "contradicted" in statuses:
            conflicting += 1
            contradicted += 1
        elif "contradicted" in statuses:
            contradicted += 1
        elif "supported" in statuses:
            supported += 1
        elif "qualified" in statuses:
            qualified += 1
        elif "insufficient" in statuses:
            insufficient += 1
        elif "unrelated" in statuses:
            unrelated += 1
        else:
            unverified += 1

    link_pairs = valid_link_pairs = 0
    for finding in synthesis["findings"]:
        finding_evidence_ids = set(finding["evidence_ids"])
        if not finding_evidence_ids.issubset(retrieved_ids):
            link_pairs += 1
            continue
        for claim_id in finding["claim_ids"]:
            link_pairs += 1
            linked = any(
                any(claim["claim_id"] == claim_id for claim in store.list_claims_for_evidence(evidence_id))
                for evidence_id in finding_evidence_ids
            )
            if linked:
                valid_link_pairs += 1
    finding_link_validity = (
        valid_link_pairs / float(link_pairs) if link_pairs else 1.0
    )

    answer_precision = answer_recall = None
    if expected_answer_evidence is not None:
        matched = sum(
            1 for selector in expected_answer_evidence
            if any(
                _matches_selector(evidence_by_id[evidence_id], selector)
                for evidence_id in answer_ids if evidence_id in evidence_by_id
            )
        )
        answer_precision = matched / float(len(answer_ids)) if answer_ids else 0.0
        answer_recall = (
            matched / float(len(expected_answer_evidence))
            if expected_answer_evidence else 0.0
        )

    finding_precision = finding_recall = None
    if expected_finding_types is not None:
        actual = [finding["finding_type"] for finding in synthesis["findings"]]
        expected = list(expected_finding_types)
        matched_types = set(actual).intersection(expected)
        finding_precision = len(matched_types) / float(len(actual)) if actual else 0.0
        finding_recall = len(matched_types) / float(len(set(expected))) if expected else 0.0

    return {
        "synthesis_id": synthesis_id,
        "status": synthesis["status"],
        "answer_reference_validity": answer_reference_validity,
        "answer_source_support_rate": supported / float(len(answer_ids)) if answer_ids else 0.0,
        "answer_supported_evidence_count": supported,
        "answer_contradicted_evidence_count": contradicted,
        "answer_conflicting_evidence_count": conflicting,
        "answer_qualified_evidence_count": qualified,
        "answer_insufficient_evidence_count": insufficient,
        "answer_unrelated_evidence_count": unrelated,
        "answer_unverified_evidence_count": unverified,
        "finding_link_validity": finding_link_validity,
        "answer_evidence_precision": answer_precision,
        "answer_evidence_recall": answer_recall,
        "finding_type_precision": finding_precision,
        "finding_type_recall": finding_recall,
        "faithfulness_note": (
            "Source-support coverage is a proxy based on stored citation verdicts, not an independent "
            "judgment of answer truth. Gold evidence/finding metrics require human-annotated evaluation cases."
        ),
    }


_GOLD_RELATIONSHIPS = {"supports", "contradicts", "qualifies", "mentions", "insufficient"}
_GOLD_ANSWERABILITY = {"answerable", "partially_answerable", "unanswerable"}
_GOLD_ENTAILMENT = {"supports", "mixed", "contradicts", "not_established", "not_assessable"}
_GOLD_SCORE_FIELDS = (
    "correctness", "completeness", "faithfulness", "uncertainty_calibration"
)


def load_gold_evaluation_dataset(path, *, require_frozen=True) -> dict:
    """Load a completed human-annotated gold set; reject the blank template."""
    with Path(path).open("r", encoding="utf-8") as handle:
        dataset = json.load(handle)
    if not isinstance(dataset, dict) or dataset.get("schema_version") != 1:
        raise EvaluationDatasetError("gold dataset must be an object with schema_version 1")
    if not isinstance(dataset.get("dataset_id"), str) or not dataset["dataset_id"].strip():
        raise EvaluationDatasetError("gold dataset requires dataset_id")
    if not isinstance(dataset.get("dataset_version"), str) or not dataset["dataset_version"].strip():
        raise EvaluationDatasetError("gold dataset requires dataset_version")
    if require_frozen and dataset.get("status") != "frozen":
        raise EvaluationDatasetError("gold dataset must have status 'frozen'; templates and drafts are not evaluable")
    snapshot = dataset.get("corpus_snapshot")
    if not isinstance(snapshot, dict) or not snapshot.get("snapshot_id"):
        raise EvaluationDatasetError("gold dataset requires a frozen corpus_snapshot")
    if (
        not isinstance(snapshot.get("source_manifest_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", snapshot["source_manifest_sha256"])
        or not isinstance(snapshot.get("extraction_version"), str)
        or not snapshot["extraction_version"]
    ):
        raise EvaluationDatasetError("corpus_snapshot requires a SHA-256 source manifest and extraction_version")
    split_policy = dataset.get("split_policy")
    if not isinstance(split_policy, dict):
        raise EvaluationDatasetError("gold dataset requires split_policy")
    development = split_policy.get("development_case_ids", [])
    test = split_policy.get("test_case_ids", [])
    if not isinstance(development, list) or not isinstance(test, list):
        raise EvaluationDatasetError("split case IDs must be arrays")
    if (
        any(not isinstance(value, str) or not value for value in development + test)
        or len(development) != len(set(development))
        or len(test) != len(set(test))
    ):
        raise EvaluationDatasetError("split case IDs must be unique non-empty strings")
    if set(development).intersection(test):
        raise EvaluationDatasetError("development and test splits must not overlap")
    cases = dataset.get("cases")
    if not isinstance(cases, list) or not cases:
        raise EvaluationDatasetError("gold dataset requires at least one case")
    case_ids = []
    for case in cases:
        if not isinstance(case, dict):
            raise EvaluationDatasetError("each gold case must be an object")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise EvaluationDatasetError("each gold case requires case_id")
        case_ids.append(case_id)
        if not isinstance(case.get("question"), str) or not case["question"].strip():
            raise EvaluationDatasetError("case %s requires question" % case_id)
        if case.get("answerability") not in _GOLD_ANSWERABILITY:
            raise EvaluationDatasetError("case %s has invalid answerability" % case_id)
        documents = case.get("source_documents")
        if not isinstance(documents, list) or not documents:
            raise EvaluationDatasetError("case %s requires source_documents" % case_id)
        document_ids = set()
        for document in documents:
            if not isinstance(document, dict) or not all(
                isinstance(document.get(key), str) and document[key]
                for key in ("source_uri", "document_id", "source_sha256", "extracted_text_sha256")
            ):
                raise EvaluationDatasetError("case %s has incomplete source provenance" % case_id)
            if (
                not re.fullmatch(r"[0-9a-f]{64}", document["source_sha256"])
                or not re.fullmatch(r"[0-9a-f]{64}", document["extracted_text_sha256"])
                or not isinstance(document.get("extraction_version"), str)
                or not document["extraction_version"]
                or not isinstance(document.get("extraction_method"), str)
                or not document["extraction_method"]
            ):
                raise EvaluationDatasetError("case %s source hashes/version are invalid" % case_id)
            document_ids.add(document["document_id"])
        evidence = case.get("gold_evidence")
        if not isinstance(evidence, list):
            raise EvaluationDatasetError("case %s requires gold_evidence array" % case_id)
        evidence_ids = set()
        for item in evidence:
            if not isinstance(item, dict):
                raise EvaluationDatasetError("case %s has an invalid evidence item" % case_id)
            required = ("evidence_id", "source_uri", "document_id", "passage_id", "exact_quote", "proposition")
            if not all(isinstance(item.get(key), str) and item[key] for key in required):
                raise EvaluationDatasetError("case %s has incomplete gold evidence provenance" % case_id)
            if item["document_id"] not in document_ids or not any(
                document["document_id"] == item["document_id"]
                and document["source_uri"] == item["source_uri"]
                for document in documents
            ):
                raise EvaluationDatasetError("case %s evidence references an unknown source document" % case_id)
            start, end = item.get("char_start"), item.get("char_end")
            if type(start) is not int or type(end) is not int or start < 0 or end <= start:
                raise EvaluationDatasetError("case %s has invalid evidence offsets" % case_id)
            if end - start != len(item["exact_quote"]):
                raise EvaluationDatasetError("case %s quote length does not match its offsets" % case_id)
            if type(item.get("relevance_grade")) is not int or item["relevance_grade"] not in (0, 1, 2, 3):
                raise EvaluationDatasetError("case %s has invalid relevance_grade" % case_id)
            if item.get("relationship") not in _GOLD_RELATIONSHIPS:
                raise EvaluationDatasetError("case %s has invalid evidence relationship" % case_id)
            if item["evidence_id"] in evidence_ids:
                raise EvaluationDatasetError("case %s has duplicate evidence_id" % case_id)
            evidence_ids.add(item["evidence_id"])
        has_relevant_gold_evidence = any(
            item["relevance_grade"] >= 2 for item in evidence
        )
        if case["answerability"] == "unanswerable" and has_relevant_gold_evidence:
            raise EvaluationDatasetError(
                "case %s is unanswerable but includes directly relevant gold evidence" % case_id
            )
        if case["answerability"] != "unanswerable" and not has_relevant_gold_evidence:
            raise EvaluationDatasetError(
                "case %s is answerable/partially answerable but has no directly relevant gold evidence" % case_id
            )
        runs = case.get("system_runs")
        if not isinstance(runs, list) or not runs:
            raise EvaluationDatasetError("case %s requires at least one recorded system_run" % case_id)
        run_ids = set()
        run_evidence_by_id = {}
        for run in runs:
            if not isinstance(run, dict) or not isinstance(run.get("run_id"), str) or not run["run_id"]:
                raise EvaluationDatasetError("case %s has an invalid system_run" % case_id)
            cited_ids = run.get("cited_evidence_ids")
            if not isinstance(cited_ids, list) or any(
                not isinstance(value, str) or not value for value in cited_ids
            ):
                raise EvaluationDatasetError("case %s has invalid system-run cited_evidence_ids" % case_id)
            for field in ("retrieved_passage_ids", "cited_passage_ids"):
                values = run.get(field)
                if (
                    not isinstance(values, list)
                    or any(not isinstance(value, str) or not value for value in values)
                    or len(values) != len(set(values))
                ):
                    raise EvaluationDatasetError("case %s has invalid system-run %s" % (case_id, field))
            if run["run_id"] in run_ids:
                raise EvaluationDatasetError("case %s has duplicate system_run ID" % case_id)
            run_ids.add(run["run_id"])
            run_evidence_by_id[run["run_id"]] = set(cited_ids)
        annotations = case.get("annotations")
        if not isinstance(annotations, list) or not annotations:
            raise EvaluationDatasetError("case %s requires human annotations" % case_id)
        annotators = set()
        for annotation in annotations:
            if not isinstance(annotation, dict) or not isinstance(annotation.get("annotator_id"), str) or not annotation["annotator_id"]:
                raise EvaluationDatasetError("case %s has an annotation without annotator_id" % case_id)
            if annotation["annotator_id"] in annotators:
                raise EvaluationDatasetError("case %s has duplicate annotator_id" % case_id)
            annotators.add(annotation["annotator_id"])
            labels = annotation.get("evidence_labels", [])
            if not isinstance(labels, list):
                raise EvaluationDatasetError("case %s evidence_labels must be an array" % case_id)
            for label in labels:
                if label.get("evidence_id") not in evidence_ids:
                    raise EvaluationDatasetError("case %s annotation references unknown gold evidence" % case_id)
                if type(label.get("relevance_grade")) is not int or label["relevance_grade"] not in (0, 1, 2, 3):
                    raise EvaluationDatasetError("case %s annotation has invalid relevance_grade" % case_id)
                if label.get("relationship") not in _GOLD_RELATIONSHIPS:
                    raise EvaluationDatasetError("case %s annotation has invalid relationship" % case_id)
            assessments = annotation.get("answer_assessments", [])
            if not isinstance(assessments, list):
                raise EvaluationDatasetError("case %s answer_assessments must be an array" % case_id)
            for assessment in assessments:
                if assessment.get("run_id") not in run_ids:
                    raise EvaluationDatasetError("case %s assessment references unknown run_id" % case_id)
                if assessment.get("citation_entailment") not in _GOLD_ENTAILMENT:
                    raise EvaluationDatasetError("case %s has invalid citation_entailment" % case_id)
                claim_assessments = assessment.get("claim_assessments")
                if not isinstance(claim_assessments, list):
                    raise EvaluationDatasetError("case %s claim_assessments must be an array" % case_id)
                assessed_claim_ids = set()
                for claim_assessment in claim_assessments:
                    if not isinstance(claim_assessment, dict) or not all(
                        isinstance(claim_assessment.get(key), str) and claim_assessment[key]
                        for key in ("answer_claim_id", "claim_text")
                    ):
                        raise EvaluationDatasetError("case %s has an incomplete claim assessment" % case_id)
                    if claim_assessment["answer_claim_id"] in assessed_claim_ids:
                        raise EvaluationDatasetError("case %s has duplicate answer_claim_id" % case_id)
                    assessed_claim_ids.add(claim_assessment["answer_claim_id"])
                    if not isinstance(claim_assessment.get("cited_evidence_ids"), list) or any(
                        not isinstance(value, str) or not value
                        for value in claim_assessment["cited_evidence_ids"]
                    ):
                        raise EvaluationDatasetError("case %s has invalid claim cited_evidence_ids" % case_id)
                    if claim_assessment.get("entailment") not in _GOLD_ENTAILMENT:
                        raise EvaluationDatasetError("case %s has invalid claim entailment" % case_id)
                    if not set(claim_assessment["cited_evidence_ids"]).issubset(
                        run_evidence_by_id[assessment["run_id"]]
                    ):
                        raise EvaluationDatasetError("case %s claim assessment cites evidence absent from its system run" % case_id)
                for field in _GOLD_SCORE_FIELDS:
                    value = assessment.get(field)
                    if type(value) is not int or value not in (0, 1, 2, 3):
                        raise EvaluationDatasetError("case %s has invalid %s score" % (case_id, field))
        adjudication = case.get("adjudication", {})
        if not isinstance(adjudication, dict) or adjudication.get("status") not in ("not_started", "resolved", "unresolved"):
            raise EvaluationDatasetError("case %s has invalid adjudication status" % case_id)
    if len(set(case_ids)) != len(case_ids):
        raise EvaluationDatasetError("gold case IDs must be unique")
    if set(case_ids) != set(development).union(test):
        raise EvaluationDatasetError("every case must appear in exactly one development or test split")
    return dataset


def validate_gold_source_provenance(dataset: dict, database: str) -> dict:
    """Verify frozen gold-source hashes, extraction versions, passages, and exact offsets."""
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise EvaluationDatasetError("gold-set workspace does not exist: %s" % path)
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    manifest = {}
    extraction_cache = {}
    checked_evidence = 0
    try:
        for case in dataset["cases"]:
            for document in case["source_documents"]:
                document_id = document["document_id"]
                source_uri = document["source_uri"]
                source = db.execute(
                    "SELECT content_sha256, original_content FROM documents WHERE document_id = ?",
                    (document_id,),
                ).fetchone()
                if source is None:
                    raise EvaluationDatasetError("source document not found in workspace: %s" % document_id)
                actual_source_hash = hashlib.sha256(source["original_content"]).hexdigest()
                if actual_source_hash != document["source_sha256"] or source["content_sha256"] != actual_source_hash:
                    raise EvaluationDatasetError("source-byte hash mismatch for document %s" % document_id)
                location = db.execute(
                    "SELECT 1 FROM source_locations WHERE document_id = ? AND source_uri = ?",
                    (document_id, source_uri),
                ).fetchone()
                if location is None:
                    raise EvaluationDatasetError("source URI is not recorded for document %s" % document_id)
                key = (document_id, document["extraction_version"], document["extraction_method"])
                if key not in extraction_cache:
                    extraction = db.execute("""
                        SELECT extraction_id, extracted_text, extractor_version, extraction_status
                        FROM document_extractions
                        WHERE document_id = ? AND extractor_version = ? AND extraction_method = ?
                        ORDER BY rowid DESC LIMIT 1
                    """, key).fetchone()
                    if extraction is None or extraction["extraction_status"] != "complete":
                        raise EvaluationDatasetError(
                            "completed extraction version not found for document %s" % document_id
                        )
                    actual_text_hash = hashlib.sha256(
                        extraction["extracted_text"].encode("utf-8")
                    ).hexdigest()
                    extraction_cache[key] = {
                        "extraction_id": extraction["extraction_id"],
                        "text": extraction["extracted_text"],
                        "text_hash": actual_text_hash,
                    }
                extraction_info = extraction_cache[key]
                if extraction_info["text_hash"] != document["extracted_text_sha256"]:
                    raise EvaluationDatasetError("extracted-text hash mismatch for document %s" % document_id)
                manifest_entry = {
                    "document_id": document_id,
                    "source_uri": source_uri,
                    "source_sha256": actual_source_hash,
                    "extracted_text_sha256": extraction_info["text_hash"],
                    "extraction_version": document["extraction_version"],
                    "extraction_method": document["extraction_method"],
                }
                manifest_key = (document_id, source_uri)
                if manifest_key in manifest and manifest[manifest_key] != manifest_entry:
                    raise EvaluationDatasetError(
                        "source document has inconsistent frozen extraction provenance: %s"
                        % document_id
                    )
                manifest[manifest_key] = manifest_entry

            for evidence in case["gold_evidence"]:
                document = next(
                    item for item in case["source_documents"]
                    if item["document_id"] == evidence["document_id"]
                    and item["source_uri"] == evidence["source_uri"]
                )
                extraction_info = extraction_cache[
                    (document["document_id"], document["extraction_version"], document["extraction_method"])
                ]
                text = extraction_info["text"]
                start, end = evidence["char_start"], evidence["char_end"]
                if end > len(text) or text[start:end] != evidence["exact_quote"]:
                    raise EvaluationDatasetError(
                        "gold quote/offset mismatch for evidence %s" % evidence["evidence_id"]
                    )
                passage = db.execute("""
                    SELECT text, char_start, char_end FROM passages
                    WHERE span_id = ? AND extraction_id = ?
                """, (evidence["passage_id"], extraction_info["extraction_id"])).fetchone()
                if passage is None:
                    raise EvaluationDatasetError(
                        "gold passage does not belong to the frozen extraction: %s" % evidence["passage_id"]
                    )
                passage_start, passage_end = passage["char_start"], passage["char_end"]
                if (
                    passage_start < 0 or passage_end < passage_start
                    or passage_end > len(text)
                    or text[passage_start:passage_end] != passage["text"]
                    or start < passage_start or end > passage_end
                ):
                    raise EvaluationDatasetError(
                        "gold quote offsets or stored passage text are inconsistent for %s"
                        % evidence["passage_id"]
                    )
                checked_evidence += 1
        manifest_rows = [manifest[key] for key in sorted(manifest)]
        manifest_bytes = json.dumps(
            manifest_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
        expected_manifest_hash = dataset["corpus_snapshot"]["source_manifest_sha256"]
        if manifest_hash != expected_manifest_hash:
            raise EvaluationDatasetError("corpus source-manifest hash mismatch")
        return {
            "status": "PASS",
            "source_document_count": len(manifest),
            "evidence_span_count": checked_evidence,
            "source_manifest_sha256": manifest_hash,
        }
    finally:
        db.close()


def evaluate_gold_run_metrics(dataset: dict) -> dict:
    """Compare recorded retrieval/citation passage IDs with human-relevant gold spans."""
    reports = []
    grouped = {}
    for case in dataset["cases"]:
        relevant = {
            item["passage_id"] for item in case["gold_evidence"]
            if item["relevance_grade"] >= 2
        }
        for run in case["system_runs"]:
            retrieved = run["retrieved_passage_ids"]
            cited = run["cited_passage_ids"]
            if relevant:
                retrieved_hits = [value for value in retrieved if value in relevant]
                cited_hits = [value for value in cited if value in relevant]
                retrieval_precision = len(retrieved_hits) / float(len(retrieved)) if retrieved else 0.0
                retrieval_recall = len(set(retrieved_hits)) / float(len(relevant))
                first_rank = next(
                    (rank for rank, value in enumerate(retrieved, start=1) if value in relevant),
                    None,
                )
                reciprocal_rank = 1.0 / first_rank if first_rank else 0.0
                citation_precision = len(cited_hits) / float(len(cited)) if cited else 0.0
                citation_recall = len(set(cited_hits)) / float(len(relevant))
            else:
                retrieved_hits = []
                cited_hits = []
                retrieval_precision = retrieval_recall = reciprocal_rank = None
                citation_precision = citation_recall = None
            report = {
                "case_id": case["case_id"],
                "task_type": case.get("task_type"),
                "answerability": case["answerability"],
                "run_id": run["run_id"],
                "gold_relevant_passage_count": len(relevant),
                "retrieved_passage_count": len(retrieved),
                "retrieved_relevant_count": len(set(retrieved_hits)),
                "retrieval_precision": retrieval_precision,
                "retrieval_recall": retrieval_recall,
                "mean_reciprocal_rank": reciprocal_rank,
                "cited_passage_count": len(cited),
                "cited_relevant_count": len(set(cited_hits)),
                "citation_precision": citation_precision,
                "citation_recall": citation_recall,
                "unanswerable_retrieval_count": len(retrieved) if not relevant else 0,
                "unanswerable_citation_count": len(cited) if not relevant else 0,
            }
            reports.append(report)
            bucket = grouped.setdefault(case["answerability"], [])
            bucket.append(report)

    def average(items, field):
        values = [item[field] for item in items if item[field] is not None]
        return sum(values) / float(len(values)) if values else None

    answerable_reports = [item for item in reports if item["gold_relevant_passage_count"] > 0]
    by_answerability = []
    for answerability, items in sorted(grouped.items()):
        by_answerability.append({
            "answerability": answerability,
            "run_count": len(items),
            "retrieval_precision": average(items, "retrieval_precision"),
            "retrieval_recall": average(items, "retrieval_recall"),
            "mean_reciprocal_rank": average(items, "mean_reciprocal_rank"),
            "citation_precision": average(items, "citation_precision"),
            "citation_recall": average(items, "citation_recall"),
            "unanswerable_retrieval_count": sum(item["unanswerable_retrieval_count"] for item in items),
            "unanswerable_citation_count": sum(item["unanswerable_citation_count"] for item in items),
        })
    return {
        "case_run_count": len(reports),
        "case_run_count_with_relevant_gold_evidence": len(answerable_reports),
        "macro_retrieval_precision": average(answerable_reports, "retrieval_precision"),
        "macro_retrieval_recall": average(answerable_reports, "retrieval_recall"),
        "macro_mean_reciprocal_rank": average(answerable_reports, "mean_reciprocal_rank"),
        "macro_citation_precision": average(answerable_reports, "citation_precision"),
        "macro_citation_recall": average(answerable_reports, "citation_recall"),
        "unanswerable_retrieval_count": sum(item["unanswerable_retrieval_count"] for item in reports),
        "unanswerable_citation_count": sum(item["unanswerable_citation_count"] for item in reports),
        "by_answerability": by_answerability,
        "cases": reports,
        "interpretation": (
            "Passage-ID matching measures whether recorded retrieval and citations hit human-labelled "
            "grade-2/3 evidence. It does not by itself assess answer correctness or entailment; use the "
            "independent human answer and claim-level citation assessments for those dimensions."
        ),
    }


def evaluate_human_answer_assessments(dataset: dict) -> dict:
    """Aggregate human answer ratings without treating them as model-generated truth."""
    scores = {field: [] for field in _GOLD_SCORE_FIELDS}
    entailment_counts = {label: 0 for label in sorted(_GOLD_ENTAILMENT)}
    claim_entailment_counts = {label: 0 for label in sorted(_GOLD_ENTAILMENT)}
    claim_assessment_count = 0
    per_case = []
    grouped = {}
    assessment_count = 0
    independently_annotated_cases = 0
    unresolved_cases = 0
    for case in dataset["cases"]:
        annotations = case.get("annotations", [])
        if len(annotations) >= 2:
            independently_annotated_cases += 1
        if case.get("adjudication", {}).get("status") == "unresolved":
            unresolved_cases += 1
        case_values = {field: [] for field in _GOLD_SCORE_FIELDS}
        case_assessments = 0
        for annotation in annotations:
            for assessment in annotation.get("answer_assessments", []):
                assessment_count += 1
                case_assessments += 1
                entailment_counts[assessment["citation_entailment"]] += 1
                for claim_assessment in assessment["claim_assessments"]:
                    claim_assessment_count += 1
                    claim_entailment_counts[claim_assessment["entailment"]] += 1
                for field in _GOLD_SCORE_FIELDS:
                    value = assessment[field]
                    scores[field].append(value)
                    case_values[field].append(value)
        means = {
            field: (sum(values) / float(len(values)) if values else None)
            for field, values in case_values.items()
        }
        per_case.append({
            "case_id": case["case_id"],
            "task_type": case.get("task_type"),
            "answerability": case["answerability"],
            "annotation_count": len(annotations),
            "answer_assessment_count": case_assessments,
            "mean_scores": means,
        })
        key = (case.get("task_type", "unspecified"), case["answerability"])
        bucket = grouped.setdefault(key, {field: [] for field in _GOLD_SCORE_FIELDS})
        for field in _GOLD_SCORE_FIELDS:
            bucket[field].extend(case_values[field])
    overall = {
        field: (sum(values) / float(len(values)) if values else None)
        for field, values in scores.items()
    }
    by_group = [
        {
            "task_type": key[0],
            "answerability": key[1],
            "assessment_count": len(next(iter(values.values()))) if values else 0,
            "mean_scores": {
                field: (sum(items) / float(len(items)) if items else None)
                for field, items in values.items()
            },
        }
        for key, values in sorted(grouped.items())
    ]
    return {
        "dataset_id": dataset["dataset_id"],
        "dataset_version": dataset["dataset_version"],
        "case_count": len(dataset["cases"]),
        "answer_assessment_count": assessment_count,
        "independently_annotated_case_count": independently_annotated_cases,
        "unresolved_adjudication_case_count": unresolved_cases,
        "mean_human_scores": overall,
        "citation_entailment_counts": entailment_counts,
        "claim_assessment_count": claim_assessment_count,
        "claim_citation_entailment_counts": claim_entailment_counts,
        "by_task_and_answerability": by_group,
        "cases": per_case,
        "interpretation": "Human annotation aggregates, not an automated proof of answer quality. Report annotator agreement and adjudication separately.",
    }
