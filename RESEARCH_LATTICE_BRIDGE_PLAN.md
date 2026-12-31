# Research Lattice Bridge Plan

Temporary working checklist for exporting CRE's real research graph into the 3D lattice visualizer. Work through the steps in order, keep later steps easy to integrate, and delete this document only after every item is complete.

## 1. Define the research-graph contract
- [ ] Inspect the current database models, claim/evidence/citation relationships, support assessments, and visualizer input schema.
- [ ] Define a versioned export schema with stable IDs for claims, evidence passages, sources, and typed relationships.
- [ ] Preserve source IDs, passage IDs, exact offsets/text, citation metadata, assessment method/status, and available confidence.
- [ ] Define strict semantics: only explicitly recorded support assessments become support edges; only explicitly assessed claim pairs become contradiction edges. Never infer either from embedding similarity.
- [ ] Distinguish model-assessed, rule-checked, human-reviewed, rejected, and unknown states. Do not call a model verdict proof or label an edge verified without a documented verification standard.
- [ ] Decide deterministic 3D positioning and layout metadata so exports are reproducible and usable by the existing visualizer.

## 2. Implement the export command
- [ ] Add `cre-research export-lattice` that reads the existing research database without modifying it.
- [ ] Export claims, evidence, sources, and eligible typed relationships to a versioned JSON file.
- [ ] Include export/corpus metadata and schema version; keep stable IDs across repeated exports.
- [ ] Add filtering options for corpus, claim/evidence scope, and relationship status where supported.
- [ ] Fail clearly on missing databases, invalid relationships, unsupported schema versions, or incomplete provenance; never silently fabricate links.

## 3. Add a research-evidence visualizer mode
- [ ] Preserve the current exploratory embedding-similarity mode unchanged.
- [ ] Add a distinct research-evidence mode that loads the new export format.
- [ ] Render claim, evidence, and source nodes distinctly.
- [ ] Render support/citation relationships with documented colours and direction; render explicit contradictions as red repulsive edges.
- [ ] Ensure repulsion affects layout only and does not imply stronger evidential certainty.
- [ ] Make node/edge selection expose the underlying claim, passage, source, citation, assessment status, and provenance.

## 4. Validate graph semantics and behaviour
- [ ] Add exporter unit tests for stable IDs, deterministic output, provenance, filtering, and malformed/incomplete records.
- [ ] Add fixtures covering supported, unsupported, model-assessed, human-reviewed, contradictory, and unknown relationships.
- [ ] Add visualizer browser tests for both modes, edge styling/repulsion, selection details, and legacy compatibility.
- [ ] Test empty, disconnected, large, and mixed-status graphs; guard against unsafe text/HTML and pathological layouts.
- [ ] Add an end-to-end CLI-to-visualizer smoke test using a small seeded research database.
- [ ] Run the complete CI suite and fix all regressions.

## 5. Document, review, and close out
- [ ] Document command syntax, export schema, relationship semantics, visualizer modes, and limitations in README and relevant package/docs files.
- [ ] State explicitly that model assessments are fallible and that visual edges are not independent proof of factual truth.
- [ ] Review compatibility, performance, accessibility, and export reproducibility.
- [ ] Merge completed work to `main`, verify post-merge CI, and remove temporary branches.
- [ ] Delete this temporary plan only after all preceding items are genuinely complete.
