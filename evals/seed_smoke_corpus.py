"""Seed the small synthetic retrieval smoke corpus for evaluation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from cre import (
    ClaimEvidenceLink,
    ClaimRecord,
    EvidenceRecord,
    ExtractionRun,
    ResearchRetriever,
    SQLiteSourceStore,
    generate_citations_for_claim,
    ingest_bytes,
)
from cre.evaluation import load_research_evaluation_dataset


def seed(database_path: str, dataset_path: str):
    dataset = load_research_evaluation_dataset(dataset_path)
    store = SQLiteSourceStore(database_path)
    seeded = []
    for item in dataset.get("documents", []):
        document = ingest_bytes(
            item["text"].encode("utf-8"),
            item["source_uri"],
            filename=item["filename"],
        )
        if store.get_document(document.document_id) is None:
            store.save(document)
        existing = [
            row for row in store.list_all_evidence()
            if row["document_id"] == document.document_id
        ]
        if existing:
            seeded.append({"document_id": document.document_id, "status": "already_seeded"})
            continue
        if not document.spans:
            seeded.append({"document_id": document.document_id, "status": "no_text"})
            continue
        span = document.spans[0]
        run = ExtractionRun.create("evaluation_fixture", "human-authored-smoke-fixture")
        store.save_extraction_run(run)
        claim = ClaimRecord.from_text(
            item["text"], span.span_id, run.run_id, claim_type="empirical"
        )
        evidence = EvidenceRecord.from_span(
            span, run.run_id, evidence_type="result"
        )
        store.save_claim(claim)
        store.save_evidence(evidence)
        store.link_claim_evidence(ClaimEvidenceLink.create(
            claim.claim_id, evidence.evidence_id, run.run_id, stance="supports"
        ))
        generate_citations_for_claim(store, claim.claim_id)
        seeded.append({
            "document_id": document.document_id,
            "claim_id": claim.claim_id,
            "evidence_id": evidence.evidence_id,
            "status": "seeded",
        })

    index = ResearchRetriever(store).build_index()
    return {"seeded": seeded, "index": {
        "evidence_indexed": index.evidence_indexed,
        "backend": index.backend,
        "model": index.model,
        "semantic": index.semantic,
    }}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="research-eval.sqlite3")
    parser.add_argument(
        "--dataset", default=str(Path(__file__).with_name("research_smoke.json"))
    )
    args = parser.parse_args(argv)
    print(json.dumps(seed(args.db, args.dataset), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
