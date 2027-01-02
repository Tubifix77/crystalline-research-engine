# Research evaluation data

The files in this directory provide a small, synthetic smoke evaluation for the retrieval and source-reference pipeline. They are intended to catch wiring and regression errors, not to measure research-grade accuracy.

## Dataset

research_smoke.json contains three synthetic source documents, retrieval questions with expected source/quote selectors, and one optional synthesis evaluation case. The expected selectors use source URIs and quote fragments rather than generated record IDs, so the seeder can create the evidence and citation IDs through the normal application code.

The dataset is not based on real papers, has not been independently reviewed by domain experts, and is too small to support statistical or generalization claims.

## Seed and run retrieval evaluation

Install an embedding backend and make sure it can produce semantic embeddings. For Ollama:

~~~bash
python -m pip install ".[ollama]"
ollama pull nomic-embed-text
~~~

Create a separate evaluation workspace, seed its records, and run retrieval evaluation:

~~~bash
python evals/seed_smoke_corpus.py --db research-eval.sqlite3
py -m cre.research_cli --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json --top-k 3
~~~

The seeder creates deterministic source text, claim/evidence records, and citations. It does not call an LLM to invent the expected data. Use a disposable evaluation database rather than mixing this synthetic corpus into a real research workspace.

## Citation integrity and support coverage

After seeding, the output includes stored claim IDs. Supply one or more claim IDs to measure source-integrity and support-verification status:

~~~bash
py -m cre.research_cli --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json \
  --claim-id CLAIM_ID
~~~

This reports properties such as stored-source integrity pass rate and citation support-verification coverage. A stored source hash check establishes whether the stored bytes match their recorded digest; it does not establish that the source is authoritative. A model support verdict is an assessment, not a proof that a claim is true.

## Synthesis traceability

To evaluate a persisted synthesis, provide its synthesis ID. To compare it with a case in the dataset, also supply that case ID:

~~~bash
py -m cre.research_cli --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json \
  --synthesis-id SYNTHESIS_ID \
  --synthesis-case-id photovoltaic-synthesis
~~~

Available synthesis checks include reference validity, finding-to-claim/evidence link validity, optional gold evidence precision/recall, and optional finding-type precision/recall. The answer source-support rate is a proxy derived from stored citation-verifier verdicts. It is not an independent judgment that an answer is correct, complete, or faithful to all relevant evidence.

## Metrics

Retrieval metrics:
- **Precision@k:** fraction of the top-k retrieved items that match expected evidence.
- **Recall@k:** fraction of expected evidence selectors found in the top-k results.
- **Mean reciprocal rank (MRR):** reciprocal rank of the first matching result, averaged across cases.
- **Hit rate:** fraction of cases with at least one expected match in the top-k results.

Citation and synthesis checks:
- **Source integrity:** whether stored source bytes still match the recorded content digest.
- **Support coverage:** how much of the cited material has a stored support-verification assessment.
- **Reference validity:** whether synthesis evidence aliases resolve to retrieved evidence.
- **Finding traceability:** whether finding links resolve to stored claims and evidence.
- **Optional gold comparisons:** evidence and finding-type precision/recall when the case supplies expected values.

Interpret all metrics in the context of this tiny synthetic dataset. In particular, do not treat a high score as evidence that the assistant can reliably answer real research questions.

## What is still needed

A meaningful evaluation programme requires:
- A larger, representative set of real research questions and source corpora.
- Human-annotated expected evidence and finding labels, with clear annotation guidance.
- Independent expert review of answer correctness, completeness, uncertainty, and citation faithfulness.
- Separate evaluation of retrieval, extraction, citation support, synthesis, and failure handling.
- Reproducible model/version records and repeated runs to characterize variability.

Until that work is complete, these scripts are smoke tests and diagnostics, not a research benchmark.


## Human-annotated gold set (research-grade evaluation)

The synthetic smoke dataset above is not a benchmark. The next evaluation stage uses the protocol and starter structure in:

- `GOLD_SET_ANNOTATION_GUIDE.md` — source freezing, evidence labels, answer rubric, independent annotation, adjudication, split discipline, and reporting criteria.
- `gold_set_template.json` — blank structural template. Replace every placeholder; it is intentionally rejected by the evaluator until it is complete and frozen.

The gold set must contain real source documents, immutable source and extracted-text SHA-256 hashes, exact evidence quotations and offsets, required answer facets, answerability labels, recorded system runs, human annotations, and a non-overlapping development/test split. Do not copy synthetic smoke examples into the gold set and call them human-reviewed.

Once a completed dataset has `"status": "frozen"`, run the human-score summary with read-only verification against the frozen SQLite workspace:

~~~bash
py -m cre.research_cli evaluate-gold --dataset evals/research_gold.json --workspace PATH_TO_FROZEN_WORKSPACE.sqlite3
~~~

This command validates the frozen dataset structure and reports gold retrieval and citation passage precision/recall/MRR, human correctness/completeness/faithfulness/uncertainty scores, and answer-level plus claim-level citation-entailment assessments by task type/answerability. It does not calculate inter-annotator agreement; that must be reported separately from the preserved independent annotations. It also does not replace retrieval/evidence matching or the existing synthesis traceability checks.

Do not freeze a dataset until the source snapshot and test split are stable. Keep the held-out test cases out of prompt/model tuning. A one-annotator dataset is provisional and must be described as such; independent review and adjudication are required for stronger claims.


The canonical source-manifest hash is SHA-256 over UTF-8 JSON for the unique source-document entries, sorted by `(document_id, source_uri)`, serialized with `ensure_ascii=False`, `sort_keys=True`, and separators `(",", ":")`. Each entry contains `document_id`, `source_uri`, `source_sha256`, `extracted_text_sha256`, `extraction_version`, and `extraction_method`.


## Export a real corpus for annotation

Before drafting questions or labels, export a read-only inventory of the current workspace:

~~~powershell
py scripts/export_gold_annotation_packet.py --database "$env:USERPROFILE\Documents\CRE-Research\Active-Metamaterials\active_metamaterials.sqlite3" --output "$env:USERPROFILE\Documents\CRE-Research\Active-Metamaterials\gold_annotation_packet.json"
~~~

The exporter does not modify the SQLite workspace. It records the latest extraction per document, source-byte and extracted-text hashes, source URIs, extraction provenance, exact passage IDs/text/offsets, and review flags. It deliberately retains suspicious documents (for example browser challenges) but flags them for exclusion/review rather than silently dropping them. The packet is a source inventory only: it contains no generated questions or labels and is not a benchmark. Inspect source identity and review flags before selecting sources for the gold set.

## Human-gold calibration batch and pull-and-run checks

`gold_calibration_batch.json` contains 12 draft questions across the three selected review papers, including single-source, limitations/methods, and cross-paper comparison tasks. Its 15 candidate passage anchors are navigation aids only. They are **not** gold evidence labels: relevance grades, proposition relationships, answerability, answer facets, system runs, and answer assessments remain unfilled for human review.

The calibration file stores only source identifiers, hashes, short exact quote anchors, passage IDs, and offsets. It does not copy full source articles into the repository. The source inventory JSON remains in the user's research workspace.

After pulling the branch, run the complete Python test suite and read-only calibration checks in PowerShell:

~~~powershell
cd C:\Users\tuebo\OneDrive\repos\2
git pull --ff-only origin feat/human-assisted-research-acquisition
.\scripts\run_gold_calibration_checks.ps1
~~~

To use a packet in another location:

~~~powershell
.\scripts\run_gold_calibration_checks.ps1 -Packet "D:\path\to\gold_annotation_packet.json"
~~~

The script runs `py -m pytest -q`, then validates the calibration batch against the supplied source inventory. The validator checks the canonical inventory and calibration manifest hashes, source-document/extraction provenance, passage membership, and exact quote offsets. It is read-only. It does not connect to a model, generate answers, decide relevance, or freeze a benchmark.

The 12 questions are a **calibration draft**, not a representative held-out test set. Reviewers must inspect the original papers, revise or reject questions and anchors, add distractors/negative evidence where appropriate, and independently annotate the accepted cases using `GOLD_SET_ANNOTATION_GUIDE.md`. Expand the corpus beyond these three review papers before claiming representative Step 5.2 results.
