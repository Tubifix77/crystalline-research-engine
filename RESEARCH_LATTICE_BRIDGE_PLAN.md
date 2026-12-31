# Research Lattice Bridge Plan

Temporary working checklist for exporting CRE's real research graph into the 3D lattice visualizer. Work through the steps in order, keep later steps easy to integrate, and delete this document only after every item is complete.

## 1. Define the research-graph contract
- [x] Inspect the current database models, claim/evidence/citation relationships, support assessments, and visualizer input schema.
- [x] Define the initial versioned graph contract and node/edge semantics (below).
- [x] Preserve source IDs, passage IDs, exact offsets/text, citation metadata, assessment method/status, and available confidence in the concrete schema.
- [x] Define strict semantics: edges come only from persisted `claim_evidence` relations and citation records; never infer support or contradiction from embedding similarity.
- [x] Distinguish source-integrity checks from model support assessments; model verdicts are fallible and are not proof. There is currently no persisted claim-to-claim contradiction table.
- [x] Decide deterministic 3D positioning and layout metadata so exports are reproducible and usable by the existing visualizer.

### Contract decisions
- **Nodes:** `claim`, `evidence`, and `source`. A source node represents a stored source location and retains its content-addressed document ID and source URI. Evidence retains its exact quote, source passage ID, offsets, page/section, and parent document metadata.
- **Claim/evidence edges:** derive only from persisted `claim_evidence` rows (`supports`, `contradicts`, `qualifies`, `context`). Preserve extraction run, rationale, and extraction confidence. A contradiction is therefore a claim-to-evidence relation, not an invented claim-to-claim relation.
- **Assessment:** attach citation integrity and citation-verification records to the relevant claim/evidence relationship. A support/contradiction edge may receive the prominent green/red treatment only when source integrity is `stored_source_match` and a completed verifier verdict agrees. Label this as source-checked, model-assessed—not independently proven. Preserve failed, skipped, missing, conflicting, and unknown states without upgrading them.
- **Source provenance edges:** connect evidence to its stored source location through persisted citations; retain citation ID, locator, URI, content hash, integrity status, and verification details. Cyan indicates provenance, not support.
- **No inference:** embedding similarity may inform optional layout only; it never creates research relationships. No claim-pair contradiction edges until CRE persists an explicit, provenance-bearing claim-pair assessment.
- **Stable identity:** reuse persisted claim, evidence, source-location, and relation IDs. Repeated exports from an unchanged database must preserve IDs and graph semantics.
- **Layout:** export deterministic initial 3D positions derived from namespaced stable node IDs, plus a `signed-force-v1` layout descriptor. In research mode, support and provenance edges attract with different strengths; contradiction edges repel. A fixed solver seed and bounded iteration/time settings make the initial arrangement reproducible. Layout forces are visual encoding only, never evidence scores.

## 2. Implement the export command
- [x] Add `cre-research export-lattice` that reads the existing research database without modifying it.
- [x] Export claims, evidence, sources, and eligible typed relationships to a versioned JSON file.
- [x] Include export/corpus metadata and schema version; keep stable IDs across repeated exports.
- [x] Add document-level corpus filtering that retains linked evidence and provenance sources; preserve all relationship states by default.
- [x] Fail clearly on missing databases, unsupported database schemas, malformed stored JSON, and output/database collisions; preserve incomplete provenance as unassessed and never fabricate links.

## 3. Add a research-evidence visualizer mode
- [x] Preserve the current exploratory embedding-similarity mode unchanged.
- [x] Add a distinct research-evidence mode that loads the new export format.
- [x] Render claim, evidence, and source nodes distinctly.
- [x] Render support/citation relationships with documented colours and direction; render explicit contradictions as red repulsive edges.
- [x] Ensure repulsion affects layout only and does not imply stronger evidential certainty.
- [x] Make node/edge selection expose the underlying claim, passage, source, citation, assessment status, and provenance.

## 4. Validate graph semantics and behaviour
- [x] Add exporter unit tests for stable IDs, deterministic output, provenance, filtering, and malformed/incomplete records.
- [x] Add fixtures covering source-checked model support, model-assessed contradiction, unassessed, conflicting, and integrity-failed relationships; document that human-review status is not yet persisted by CRE.
- [x] Add visualizer browser tests for both modes, edge styling/repulsion, selection details, and legacy compatibility.
- [x] Test empty, disconnected, large, and mixed-status graphs; guard against unsafe text/HTML and pathological layouts.
- [x] Add an end-to-end CLI-to-visualizer smoke test using a small seeded research database.
- [x] Run the complete CI suite and fix all regressions.

## 5. Document, review, and close out
- [x] Document command syntax, export schema, relationship semantics, visualizer modes, and limitations in README and relevant package/docs files.
- [ ] State explicitly that model assessments are fallible and that visual edges are not independent proof of factual truth.
- [ ] Review compatibility, performance, accessibility, and export reproducibility.
- [ ] Merge completed work to `main`, verify post-merge CI, and remove temporary branches.
- [ ] Delete this temporary plan only after all preceding items are genuinely complete.
