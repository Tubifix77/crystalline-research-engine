# Human-annotated research gold set

## Purpose and status

This protocol defines the next evaluation asset required by Step 5 of `RESEARCH_ENGINE_COMPLETION_PLAN.md`. It is deliberately separate from `research_smoke.json`.

- `research_smoke.json` is synthetic and checks that evaluation plumbing works.
- The gold set must use real, frozen source documents and questions representative of intended research use.
- Do not fill labels with model-generated answers or treat model-as-judge output as ground truth.
- Do not report benchmark accuracy until annotations have been completed, disagreements adjudicated, and the evaluation split frozen.

The accompanying `gold_set_template.json` is a structural starter, not a valid benchmark and not currently accepted by the `cre-research evaluate` CLI.

## Dataset construction

Build the first human-reviewed tranche from a deliberately mixed set of research tasks. A useful pilot is 30–50 questions; expand toward 100 or more after the annotation process is stable. These are planning targets, not a claim that a particular sample size guarantees statistical power.

Stratify across:
1. Single-source factual questions.
2. Multi-source synthesis and comparison.
3. Questions requiring identification of disagreement or contradiction.
4. Method, limitation, and boundary-condition questions.
5. Cross-disciplinary or relationship questions.
6. Evidence-gap, insufficient-evidence, and unanswerable questions.

Include both straightforward and difficult cases. Include negative/distractor passages and sources that appear relevant lexically but do not answer the question. Include contradictory and qualifying evidence where present. Avoid building a set from only one paper, publisher, discipline, or question template.

For every case, record:
- A stable case ID, question, task type, scope, and intended audience/level.
- For each system run, the ordered retrieved passage IDs and the passage IDs actually cited in the answer, so retrieval and citation precision/recall can be measured against the human relevance labels.
- The source corpus snapshot and immutable source identifiers/hashes.
- The gold evidence spans, exact quotations, and offsets into the frozen extracted text.
- The propositions/facets a sufficient answer must cover.
- Material contradictions, qualifications, limitations, and known evidence gaps.
- Whether the question is answerable from the supplied corpus, partially answerable, or unanswerable.

Do not infer a gold evidence span from a generated claim alone. Annotators must inspect the source text and confirm the exact quotation and offsets.

## Evidence annotation

Annotate each candidate evidence span independently of the system output.

### Relevance grade

| Grade | Meaning |
|---|---|
| 0 | Not relevant to answering the question. |
| 1 | Contextual/background only; does not materially answer it. |
| 2 | Directly useful for one part of the question or a necessary qualification. |
| 3 | Directly answers or materially establishes a required answer facet. |

### Relationship to the proposition

Use one label:
- `supports`: the passage supports the stated proposition.
- `contradicts`: the passage provides evidence against it.
- `qualifies`: the passage narrows, conditions, or limits it.
- `mentions`: the topic appears but the proposition is not established.
- `insufficient`: the passage is too weak, indirect, or ambiguous to decide.

Record the proposition being assessed. A passage is not intrinsically “supporting”; its relationship is relative to a specific proposition.

Also record the evidence role where useful: result, method, definition, assumption, limitation, prior-work statement, or other. Record source quality/context separately from relevance; a highly relevant passage can still be from a weak source.

## Answer rubric

Assess an actual CRE answer against the question and the gold annotations. Keep the dimensions separate; do not collapse them into one opaque score.

Use a 0–3 scale for each dimension:

| Score | Correctness | Completeness | Faithfulness | Uncertainty calibration |
|---|---|---|---|---|
| 0 | Materially wrong or unsupported central conclusion. | Omits the central answer or most required facets. | Material claims are not supported, citations misrepresent sources, or material contrary evidence is ignored. | Presents unsupported certainty or invents information despite clear evidence gaps. |
| 1 | Mixed: important errors or overstatements. | Covers only a minority of required facets. | Several claims are weakly grounded, citation links are misleading, or qualifications are lost. | Material uncertainty or limitations are poorly represented. |
| 2 | Substantially correct with minor errors. | Covers most required facets; minor omissions remain. | Main claims are traceable and accurately represented, with only minor grounding/qualification issues. | Generally calibrated; a minor uncertainty or limitation is missing. |
| 3 | Correct within the limits of the corpus. | Covers all material facets, including required caveats and conflicts. | Claims are faithfully grounded in the cited passages; relevant contrary/qualifying evidence is handled. | Clearly distinguishes established findings, uncertainty, limitations, and what the corpus cannot answer. |

For citation entailment, record each material answer claim in `claim_assessments`, its exact cited evidence IDs from the recorded system run, and whether those citations support, contradict, qualify, or fail to establish the claim. An abstention may have an empty claim-assessment array. A syntactically valid reference is not proof of entailment.

For unanswerable or partially answerable questions, reward an explicit, well-scoped abstention or partial answer. Penalize fabricated detail and confident extrapolation. Do not penalize the system for refusing to infer facts absent from the corpus.

Annotators must be able to mark `not_assessable` and explain why. Do not silently convert missing information into a zero.

## Annotation workflow and quality control

1. Freeze the source corpus, extraction version, and question wording before annotation. Record SHA-256 hashes for source bytes and extracted text. The CLI must verify these hashes against the read-only SQLite workspace, as well as each quote's offsets and passage membership, before accepting the benchmark.
2. Prepare a short calibration batch and discuss the rubric. Update the guide before production annotation; version every change.
3. Have two annotators independently label every case where feasible. If resources are limited, independently double-annotate at least 20–25% of cases, including all difficult/negative cases.
4. Keep annotators blind to system identity and model configuration when assessing answers, where practical.
5. Preserve each annotator's original labels. Never overwrite disagreements with the adjudicated result.
6. Adjudicate disagreements with a recorded rationale and adjudicator identity/role. Unresolved disagreements remain explicit.
7. Report agreement before adjudication, by dimension and label. Use an appropriate statistic for the label scale (for example weighted Cohen's kappa for two annotators on ordinal scores); also report raw agreement and class distributions. Do not calculate agreement on adjudicated labels.
8. Keep development/calibration cases separate from the held-out test set. Freeze test labels and do not tune prompts, thresholds, or models against test feedback.
9. Re-run the frozen test set with recorded software commit, model/provider/version, prompt version, embedding model, retrieval settings, and run timestamp. Repeat stochastic runs where practical.

A single annotator can create a useful provisional set, but it must be reported as single-annotator and should not be described as independently validated.

## Reporting

Report at least:
- Retrieval: passage-ID precision, recall, MRR, plus per-task-type and answerability results.
- Citation selection: passage-ID precision/recall for passages cited in answers, separately from claim-level entailment labels.
- Evidence identification: recall of grade-2/3 spans and false-positive rate on grade-0/1 spans.
- Citation entailment: proportion of material answer claims whose cited passages support them, with contradiction and qualification handling reported separately.
- Answer assessment: correctness, completeness, faithfulness, and uncertainty scores separately, with distributions and case-level failures.
- Answerability: performance on answerable, partially answerable, and unanswerable cases.
- Annotation quality: annotator agreement, adjudication rate, unresolved disagreements, and annotation coverage.
- Reproducibility: dataset version/hash, corpus snapshot, commit, model/prompt/configuration, and run identifiers.

Always publish per-case failures and representative examples alongside aggregate metrics. State the benchmark's domain and limitations. Do not generalize a narrow domain-specific set to all research domains.

## Frozen source manifest

The manifest is the unique set of `(document_id, source_uri)` entries used by all cases. Each entry contains `document_id`, `source_uri`, `source_sha256`, `extracted_text_sha256`, `extraction_version`, and `extraction_method`. Sort entries by `(document_id, source_uri)`, serialize as UTF-8 JSON with `ensure_ascii=False`, `sort_keys=True`, and separators `(',', ':')`, then record the SHA-256 digest in `corpus_snapshot.source_manifest_sha256`. The `evaluate-gold` command requires `--workspace PATH` and verifies the manifest against that workspace in read-only mode.

## Acceptance criteria for Step 5 evaluation

The evaluation subtask is not complete until:
- A representative real-source gold set exists, with provenance and frozen source/text hashes.
- Evidence spans and answer rubrics have human labels, with independent annotation and adjudication documented where possible.
- A held-out test split is frozen and protected from tuning.
- The evaluation harness reports retrieval, citation entailment, correctness, completeness, faithfulness, uncertainty, and answerability results separately.
- A reproducible report includes per-case failures, annotation agreement/limitations, and model/configuration provenance.
- The synthetic smoke suite remains a plumbing test and is not presented as benchmark evidence.
