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
cre-research --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json --top-k 3
~~~

The seeder creates deterministic source text, claim/evidence records, and citations. It does not call an LLM to invent the expected data. Use a disposable evaluation database rather than mixing this synthetic corpus into a real research workspace.

## Citation integrity and support coverage

After seeding, the output includes stored claim IDs. Supply one or more claim IDs to measure source-integrity and support-verification status:

~~~bash
cre-research --db research-eval.sqlite3 evaluate \
  --dataset evals/research_smoke.json \
  --claim-id CLAIM_ID
~~~

This reports properties such as stored-source integrity pass rate and citation support-verification coverage. A stored source hash check establishes whether the stored bytes match their recorded digest; it does not establish that the source is authoritative. A model support verdict is an assessment, not a proof that a claim is true.

## Synthesis traceability

To evaluate a persisted synthesis, provide its synthesis ID. To compare it with a case in the dataset, also supply that case ID:

~~~bash
cre-research --db research-eval.sqlite3 evaluate \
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
