"""Command-line entry point for the source-grounded research assistant."""
from __future__ import annotations

import argparse
import json
import sys

from .assistant import ResearchAssistant
from .acquisition import ResearchAcquisition, discover_openalex
from .evaluation import (
    evaluate_citation_integrity, evaluate_retrieval, evaluate_synthesis,
    load_research_evaluation_dataset, load_gold_evaluation_dataset,
    evaluate_human_answer_assessments, validate_gold_source_provenance,
    evaluate_gold_run_metrics,
)
from .retrieval import ResearchRetriever
from .lattice_export import export_lattice


def _parser():
    parser = argparse.ArgumentParser(
        prog="cre-research",
        description="Ingest research sources, extract evidence, verify citations, and ask grounded questions.",
    )
    parser.add_argument(
        "--db", default="research.sqlite3",
        help="SQLite research workspace path (default: ./research.sqlite3)",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    ingest = commands.add_parser("ingest", help="ingest local files and public HTTP(S) URLs")
    ingest.add_argument("sources", nargs="+")
    ingest.add_argument("--ocr", action="store_true", help="OCR scanned PDF pages (requires the ocr extra)")
    ingest.add_argument("--timeout", type=float, default=15.0)
    ingest.add_argument("--max-bytes", type=int, default=20 * 1024 * 1024)
    ingest.add_argument("--max-pages", type=int, default=1000)
    ingest.add_argument("--ocr-language", default="eng")

    discover = commands.add_parser(
        "discover", help="search OpenAlex for scholarly works and save candidates locally"
    )
    discover.add_argument("query")
    discover.add_argument("--limit", type=int, default=10)
    discover.add_argument("--timeout", type=float, default=15.0)

    acquisition_list = commands.add_parser(
        "acquisition-list", help="list saved scholarly acquisition candidates"
    )
    acquisition_list.add_argument("--limit", type=int, default=50)

    acquisition_check = commands.add_parser(
        "acquisition-check", help="check whether a candidate URL exposes usable full text"
    )
    acquisition_check.add_argument("candidate_id")
    acquisition_check.add_argument("--timeout", type=float, default=15.0)
    acquisition_check.add_argument("--max-bytes", type=int, default=20 * 1024 * 1024)

    acquisition_open = commands.add_parser(
        "acquisition-open", help="open a candidate URL in the user's normal browser"
    )
    acquisition_open.add_argument("candidate_id")

    acquisition_import = commands.add_parser(
        "acquisition-import", help="import a user-selected local file for a candidate"
    )
    acquisition_import.add_argument("candidate_id")
    acquisition_import.add_argument("file")
    acquisition_import.add_argument("--max-bytes", type=int, default=20 * 1024 * 1024)
    acquisition_import.add_argument("--max-pages", type=int, default=1000)

    extract = commands.add_parser("extract", help="extract claims, evidence, methods, and citations from a document")
    extract.add_argument("document_id")
    extract.add_argument("--model", required=True, help="Ollama chat model")
    extract.add_argument("--model-version")
    extract.add_argument("--max-passage-chars", type=int, default=12000)
    extract.add_argument("--model-timeout", type=float, default=180.0, help="maximum seconds for each Ollama model request")

    resume = commands.add_parser(
        "resume-extraction",
        help="resume pending or failed passages in an existing claim extraction run",
    )
    resume.add_argument("run_id", help="existing extraction run ID")
    resume.add_argument(
        "--model-timeout", type=float, default=180.0,
        help="maximum seconds for each Ollama model request",
    )

    verify = commands.add_parser("verify", help="verify whether stored evidence passages support their claims")
    verify.add_argument("document_id")
    verify.add_argument("--model", required=True, help="Ollama chat model")
    verify.add_argument("--model-version")

    commands.add_parser("index", help="build or refresh the semantic evidence index")
    backup = commands.add_parser("backup", help="create a consistent SQLite workspace backup")
    backup.add_argument("--output", required=True)
    commands.add_parser("check", help="check SQLite page integrity and foreign-key consistency")

    lattice = commands.add_parser(
        "export-lattice", help="export persisted claims, evidence, and source relationships for the 3D visualizer"
    )
    lattice.add_argument("--output", default="research_lattice.json")
    lattice.add_argument("--document-id", action="append", default=[])

    ask = commands.add_parser("ask", help="answer a research question from the indexed evidence corpus")
    ask.add_argument("query")
    ask.add_argument("--model", required=True, help="Ollama chat model")
    ask.add_argument("--model-version")
    ask.add_argument("--top-k", type=int, default=10)
    ask.add_argument("--min-score", type=float, default=0.0)

    show = commands.add_parser("show", help="show a persisted synthesis and its source links")
    show.add_argument("synthesis_id")

    inspect = commands.add_parser("inspect-evidence", help="inspect an evidence record, claims, citations, and source locations")
    inspect.add_argument("evidence_id")

    listing = commands.add_parser("list", help="list recent persisted research syntheses")
    listing.add_argument("--limit", type=int, default=20)

    evaluate = commands.add_parser("evaluate", help="measure retrieval, citation, and synthesis traceability")
    evaluate.add_argument("--dataset", required=True, help="JSON evaluation dataset")
    evaluate.add_argument("--top-k", type=int, default=5)
    evaluate.add_argument("--min-score", type=float, default=0.0)
    evaluate.add_argument("--claim-id", action="append", default=[])
    evaluate.add_argument("--synthesis-id")
    evaluate.add_argument("--synthesis-case-id")

    evaluate_gold = commands.add_parser(
        "evaluate-gold", help="validate and summarize a frozen human-annotated gold set"
    )
    evaluate_gold.add_argument("--dataset", required=True, help="frozen human-annotated gold-set JSON")
    evaluate_gold.add_argument("--workspace", required=True, help="SQLite workspace containing the frozen source documents")

    workflow = commands.add_parser(
        "workflow",
        help="run ingestion, extraction, citation generation, optional verification, indexing, and synthesis",
    )
    workflow.add_argument("sources", nargs="+")
    workflow.add_argument("--query", required=True)
    workflow.add_argument("--extract-model", required=True)
    workflow.add_argument("--verify-model")
    workflow.add_argument("--synthesis-model", required=True)
    workflow.add_argument("--extract-model-version")
    workflow.add_argument("--verify-model-version")
    workflow.add_argument("--synthesis-model-version")
    workflow.add_argument("--top-k", type=int, default=10)
    workflow.add_argument("--min-score", type=float, default=0.0)
    workflow.add_argument("--ocr", action="store_true")
    workflow.add_argument("--timeout", type=float, default=15.0)
    workflow.add_argument("--model-timeout", type=float, default=180.0, help="maximum seconds for each Ollama model request")
    workflow.add_argument("--max-bytes", type=int, default=20 * 1024 * 1024)
    workflow.add_argument("--max-pages", type=int, default=1000)
    workflow.add_argument("--ocr-language", default="eng")

    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "evaluate-gold":
        try:
            dataset = load_gold_evaluation_dataset(args.dataset)
            provenance = validate_gold_source_provenance(dataset, args.workspace)
            result = evaluate_human_answer_assessments(dataset)
            result["run_metrics"] = evaluate_gold_run_metrics(dataset)
            result["provenance_validation"] = provenance
        except Exception as error:
            print(json.dumps({
                "error": type(error).__name__,
                "message": str(error),
            }, ensure_ascii=False), file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.command == "export-lattice":
        try:
            result = export_lattice(
                args.db, args.output, document_ids=args.document_id or None
            )
        except Exception as error:
            print(json.dumps({
                "error": type(error).__name__,
                "message": str(error),
            }, ensure_ascii=False), file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0

    try:
        if args.command == "discover":
            acquisition = ResearchAcquisition(args.db)
            candidates = discover_openalex(
                args.query, limit=args.limit, timeout=args.timeout
            )
            ids = acquisition.save_candidates(candidates)
            result = {
                "provider": "openalex",
                "query": args.query,
                "candidate_count": len(ids),
                "candidates": [
                    {"candidate_id": candidate_id, "title": candidate["title"],
                     "doi": candidate.get("doi"), "year": candidate.get("publication_year"),
                     "landing_url": candidate.get("landing_url"),
                     "fulltext_url": candidate.get("fulltext_url")}
                    for candidate_id, candidate in zip(ids, candidates)
                ],
            }
        elif args.command == "acquisition-list":
            result = ResearchAcquisition(args.db).list(limit=args.limit)
        elif args.command == "acquisition-check":
            result = ResearchAcquisition(args.db).check_access(
                args.candidate_id, timeout=args.timeout, max_bytes=args.max_bytes
            )
        elif args.command == "acquisition-open":
            result = ResearchAcquisition(args.db).open_in_browser(args.candidate_id)
        elif args.command == "acquisition-import":
            acquisition = ResearchAcquisition(args.db)
            candidate = acquisition.get(args.candidate_id)
            if candidate is None:
                raise ValueError("unknown acquisition candidate: " + args.candidate_id)
            print(json.dumps({
                "candidate_id": args.candidate_id,
                "candidate_title": candidate["title"],
                "candidate_doi": candidate.get("doi"),
                "selected_file": args.file,
                "notice": "The file-to-paper association will be recorded as user-asserted, not independently verified.",
            }, ensure_ascii=False, indent=2), file=sys.stderr)
            confirmation = input("Type IMPORT to approve this local file: ")
            if confirmation != "IMPORT":
                result = {"status": "cancelled", "candidate_id": args.candidate_id}
            else:
                result = acquisition.import_local_file(
                    args.candidate_id, args.file,
                    max_bytes=args.max_bytes, max_pages=args.max_pages,
                )
        else:
            assistant = ResearchAssistant(args.db)
            if args.command == "ingest":
                result = assistant.ingest_sources(
                    args.sources, ocr=args.ocr, timeout=args.timeout,
                    max_bytes=args.max_bytes, max_pages=args.max_pages,
                    ocr_language=args.ocr_language,
                )
            elif args.command == "extract":
                result = assistant.extract_document(
                    args.document_id, args.model,
                    model_version=args.model_version,
                    max_passage_chars=args.max_passage_chars,
                    request_timeout=args.model_timeout,
                    progress_callback=lambda event: print(
                        "[extract] {}/{} {}{}".format(
                            event["passage_index"], event["passage_total"], event["status"],
                            ": " + event["message"] if event.get("message") else "",
                        ), file=sys.stderr, flush=True
                    ),
                )
            elif args.command == "resume-extraction":
                result = assistant.resume_extraction(
                    args.run_id,
                    request_timeout=args.model_timeout,
                    progress_callback=lambda event: print(
                        "[resume] {}/{} {}{}".format(
                            event["passage_index"], event["passage_total"], event["status"],
                            ": " + event["message"] if event.get("message") else "",
                        ), file=sys.stderr, flush=True
                    ),
                )
            elif args.command == "verify":
                result = assistant.verify_document(
                    args.document_id, args.model, model_version=args.model_version
                )
            elif args.command == "index":
                result = assistant.build_index()
            elif args.command == "backup":
                result = {"backup_path": assistant.store.backup_to(args.output)}
            elif args.command == "check":
                result = assistant.store.integrity_check()
            elif args.command == "ask":
                result = assistant.ask(
                    args.query, args.model, top_k=args.top_k,
                    min_score=args.min_score, model_version=args.model_version,
                )
            elif args.command == "show":
                result = assistant.inspect_synthesis(args.synthesis_id)
                if result is None:
                    raise ValueError("unknown synthesis: %s" % args.synthesis_id)
            elif args.command == "inspect-evidence":
                result = assistant.inspect_evidence(args.evidence_id)
                if result is None:
                    raise ValueError("unknown evidence record: %s" % args.evidence_id)
            elif args.command == "list":
                result = assistant.list_syntheses(limit=args.limit)
            elif args.command == "evaluate":
                dataset = load_research_evaluation_dataset(args.dataset)
                result = {
                    "retrieval": evaluate_retrieval(
                        ResearchRetriever(assistant.store), dataset["retrieval_cases"],
                        k=args.top_k, min_score=args.min_score,
                    )
                }
                if args.claim_id:
                    result["citations"] = evaluate_citation_integrity(
                        assistant.store, args.claim_id
                    )
                if args.synthesis_id:
                    synthesis_case = None
                    if args.synthesis_case_id:
                        synthesis_case = next(
                            (case for case in dataset.get("synthesis_cases", [])
                             if case.get("case_id") == args.synthesis_case_id),
                            None,
                        )
                        if synthesis_case is None:
                            raise ValueError("unknown synthesis evaluation case: %s" % args.synthesis_case_id)
                    result["synthesis"] = evaluate_synthesis(
                        assistant.store,
                        args.synthesis_id,
                        expected_answer_evidence=(
                            synthesis_case.get("expected_answer_evidence")
                            if synthesis_case else None
                        ),
                        expected_finding_types=(
                            synthesis_case.get("expected_finding_types")
                            if synthesis_case else None
                        ),
                    )
            elif args.command == "workflow":
                result = assistant.run_workflow(
                    args.sources,
                    args.query,
                    extraction_model=args.extract_model,
                    synthesis_model=args.synthesis_model,
                    verification_model=args.verify_model,
                    extraction_model_version=args.extract_model_version,
                    verification_model_version=args.verify_model_version,
                    synthesis_model_version=args.synthesis_model_version,
                    top_k=args.top_k,
                    min_score=args.min_score,
                    ocr=args.ocr,
                    timeout=args.timeout,
                    max_bytes=args.max_bytes,
                    max_pages=args.max_pages,
                    ocr_language=args.ocr_language,
                    model_timeout=args.model_timeout,
                    progress_callback=lambda event: print(
                        "[extract] {}/{} {}{}".format(
                            event["passage_index"], event["passage_total"], event["status"],
                            ": " + event["message"] if event.get("message") else "",
                        ), file=sys.stderr, flush=True
                    ),
                )
            else:
                raise ValueError("unknown command")
    except Exception as error:
        print(json.dumps({
            "error": type(error).__name__,
            "message": str(error),
        }, ensure_ascii=False), file=sys.stderr)
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    if args.command in {"ask", "workflow"} and isinstance(result, dict):
        if result.get("status") == "failed":
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
