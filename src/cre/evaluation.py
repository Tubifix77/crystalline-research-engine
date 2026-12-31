"""Evaluation metrics for retrieval, citation integrity, and synthesis traceability."""
from __future__ import annotations

import json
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
