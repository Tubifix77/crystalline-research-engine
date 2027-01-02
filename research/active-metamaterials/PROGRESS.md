# Active and Programmable Metamaterials — Research Progress

Updated: 2027-01-02

## Research question

Can CRE surface useful, testable connections between active mechanical metamaterials and adjacent fields—especially soft robotics, biological adaptation, acoustic/wave control, shape-morphing structures, and physical information processing—that are obscured by different vocabularies or modelling traditions?

This is an exploratory literature-mapping exercise. A connection is not novel merely because CRE links two topics. Any candidate connection must be checked against prior art, original experiments, limitations, and counter-evidence.

## Corpus status

### Sources already ingested in the Active-Metamaterials workspace

| Source | Role | Current status |
|---|---|---|
| [Programmable mechanical metamaterials: basic concepts, types, construction strategies—a review](https://doi.org/10.3389/fmats.2024.1361408) | Core mechanical design vocabulary; origami/kirigami, stiffness programming, external stimuli | Ingested with extractor v4; separate extractor v6 validation completed but did not improve passage fragmentation |
| [Tunable, reconfigurable, and programmable acoustic metasurfaces: A review](https://doi.org/10.3389/fmats.2023.1132585) | Adjacent wave-control field; active and reconfigurable acoustic mechanisms | Ingested with extractor v4; separate extractor v6 validation completed but did not improve passage fragmentation |

The earlier Frontiers v3 extractions are superseded by v4; the separate PMC v3 full-page capture is retained for review, while the PMC v4 challenge is excluded. Extractor v6 changed HTML passage boundaries so layout-only div/section/article wrappers no longer create passage boundaries. A separate v6 validation database showed no meaningful quality improvement, so v6 is not accepted as a better extraction. The main workspace retains the v4 Frontiers records. Do not promote v6 or run claim extraction on the fragmented Frontiers v3/v4/v6 passages until the list/reference diagnostics identify a defensible correction.

### Source acquired separately, not yet in the main experiment workspace

| Source | Role | Current status |
|---|---|---|
| [Electro-Thermally Controlled Active Mechanical Metamaterials with Programmable Stiffness and Nonreciprocity](https://doi.org/10.1002/advs.202511669) | Concrete 2025 experimental/computational active mechanical metamaterial; conductive smart polymer, thermal softening, buckling-mode switching, nonreciprocity | Manually saved and imported into `acquisition_test.sqlite3`; PDF extraction v5 passed the practical readability/Unicode check. File-to-paper association remains user-asserted, not independently verified. |

### Excluded source

The database contains two distinct captures for the same PMC URL. The earlier v3 capture is a 395 KB HTML document with 118,705 extracted characters and 627 passages; it appears to be a full article capture but includes navigation/footer material and needs content-quality review before use. The later v4 capture is a 21 KB reCAPTCHA challenge with only 152 extracted characters; exclude that challenge record from research extraction. The Nature publisher page remains an alternative route if the v3 article capture proves unsuitable.

## Curated candidate pool

This is a screening pool, not a claim that every paper is already downloaded or verified. Priority is to obtain a balanced first corpus of approximately 15–25 sources, including reviews for vocabulary and primary studies for actual mechanisms and evidence.

### Core mechanical metamaterials and shape morphing

1. **Mechanical metamaterials and beyond** — Jiao et al., *Nature Communications* (2023), perspective. Broad map of mechanical metamaterials, multifunctionality, sensing, actuation, information processing, and data-driven design. Open-access publisher route: https://www.nature.com/articles/s41467-023-41679-8. This is the preferred replacement for the blocked PMC route.
2. **Shape-morphing metamaterials** — Dudek et al., *Nature Reviews Materials* (2025), review. A current synthesis of mechanisms and design principles for shape-morphing structures. https://doi.org/10.1038/s41578-025-00828-9
3. **Diffusive kinks turn kirigami into machines** — Janbaz and Coulais, *Nature Communications* (2024), primary study. Viscoelastic/dissipative kirigami, rate-dependent texture switching and propagating kinks. Open access. https://doi.org/10.1038/s41467-024-45602-7
4. **Inverse design of programmable shape-morphing kirigami structures** — Ying, Fernando and Dias (2025), primary study. Couples kirigami kinematics, finite-element analysis, genetic algorithms and energy-based design; reports simulation and experimental validation. https://doi.org/10.1016/j.ijmecsci.2024.109840
5. **A unified cut topology that endows programmable bistability in modular kirigami morphing structures** — Yin et al. (2024), primary study. Modular bistable cells and coupled tension, bending and shear modes. Open-access article. https://doi.org/10.1016/j.xcrp.2024.102335
6. **Origami engineering** — *Nature Reviews Methods Primers* (2024), primer. Shared design, simulation, manufacturing and testing vocabulary across deployable structures, metamaterials, robotics and programmable matter. https://doi.org/10.1038/s43586-024-00313-7

### Active materials, actuation and soft robotics

7. **Mechanics of hard-magnetic soft materials: A review** — *Mechanics of Materials* (2024), review. Constitutive models and magneto-mechanical structures, including shape morphing, soft robotics and active metamaterials. https://doi.org/10.1016/j.mechmat.2023.104874
8. **Nature's Blueprint in Bioinspired Materials for Robotics** — *Advanced Functional Materials* (2023), review. Biological structures and functions translated into soft-robotic materials and applications. https://doi.org/10.1002/adfm.202306079
9. **Soft Actuators and Robots Enabled by Additive Manufacturing** — *Annual Review of Control, Robotics, and Autonomous Systems* (2023), review. Pneumatic, electrical, magnetic and 4D-printed actuation, multimaterial fabrication and integrated sensing. https://doi.org/10.1146/annurev-control-061022-012035
10. **Advancements in Soft Robotics: A Comprehensive Review on Actuation Methods, Materials, and Applications** — *Polymers* (2024), review. Broad comparison of soft-robot actuation and materials; open access. https://doi.org/10.3390/polym16081087
11. **Bioinspired Stimuli-Responsive Materials for Soft Actuators** — *Biomimetics* (2024), review. Biological actuation principles and stimuli-responsive material systems; open access. https://doi.org/10.3390/biomimetics9030128
12. **Design of mechanically intelligent structures: Review of modelling stimuli-responsive materials for adaptive structures** — *Heliyon* (2024), review. Modelling approaches for responsive materials and adaptive structures; a useful bridge between materials and structural mechanics. https://doi.org/10.1016/j.heliyon.2024.e34026

### Cross-domain wave control and physical information processing

13. **Tunable, reconfigurable, and programmable acoustic metasurfaces: A review** — already ingested. Retain as the acoustic/wave-control anchor.
14. **Physical reservoir computing with emerging electronics** — *Nature Electronics* (2024), review. Uses material dynamics for computation; an adjacent comparison for physical information processing, not automatically a mechanical metamaterial. https://doi.org/10.1038/s41928-024-01133-z
15. **Programmable metamaterials** — *Programmable Materials* (2023), review. Electromagnetic programmable metamaterials and space/time coding; include as a vocabulary/control-architecture comparison, not as direct mechanical evidence. https://doi.org/10.1017/pma.2023.1

### Current active-metamaterials roadmap and direct experimental anchor

16. **The 2026 active metamaterials roadmap** — *Journal of Physics D: Applied Physics* (2026), roadmap. Use to map current subfields and identify terminology and open problems. https://doi.org/10.1088/1361-6463/ae11c1
17. **Electro-Thermally Controlled Active Mechanical Metamaterials with Programmable Stiffness and Nonreciprocity** — already acquired separately; direct experimental/computational anchor.
18. **Programmable mechanical metamaterials: basic concepts, types, construction strategies—a review** — already ingested; core mechanical review anchor.

## Initial acquisition order

1. Acquire **The 2026 active metamaterials roadmap** first. Its open-access taxonomy spans mechanical, acoustic, RF and photonic domains and distinguishes active, tuneable, adaptive, reconfigurable and programmable designs. It also explicitly identifies shared engineering bottlenecks in actuation, energy, multi-material design, manufacturing and modelling.
2. Try the publisher-hosted Nature Communications page for *Mechanical metamaterials and beyond* (not the blocked PMC endpoint).
3. Acquire the open-access primary kirigami papers: *Diffusive kinks turn kirigami into machines*, *Inverse design of programmable shape-morphing kirigami structures*, and *A unified cut topology...*.
4. Acquire the open-access soft-actuation reviews: *Bioinspired Stimuli-Responsive Materials for Soft Actuators* and *Advancements in Soft Robotics...*.
5. Acquire the Heliyon adaptive-structures review.
6. Add the hard-magnetic and additive-manufacturing reviews, then selected adjacent information-processing sources.
7. Keep the 2025 shape-morphing review and other publisher-restricted candidates in the queue; use the browser handoff only where access is legitimate and permitted.

Use the acquisition queue to discover and track candidate metadata. A candidate's OpenAlex record is not proof of identity or access. After manual download, CRE records the file association as user-asserted. Verify DOI/title/authors against the paper itself before treating the association as confirmed.

## Extraction acceptance before model work

Run the repository's one-command checks:

```powershell
.\scripts\run_research_checks.ps1
```

The report is written to `research_corpus_audit.json` beside the database. Review:

- `integrity_status` must be `PASS`.
- `source_hash_ok` must be true for each source.
- `offset_errors` must be empty.
- No CAPTCHA/challenge page may be used for claim extraction.
- Review passage-length distribution and the representative samples for each HTML source. Short passages are a diagnostic, not automatically an ingestion failure.
- The main experiment workspace currently retains v4 for the two Frontiers reviews; v6 is only in the separate validation database and is not accepted. Do not re-ingest or promote v6 until the diagnostics justify a quality improvement. The separately acquired Wiley PDF in acquisition_test.sqlite3 was checked with v5; its practical extraction baseline was accepted.

Do not run extraction across the entire corpus in one long workflow. First accept each source's extraction, then extract in small batches with bounded request timeouts and retain each run ID for safe resumption.

## Research hypotheses to test, not assume

- **Adaptive structure ↔ biological control:** do biological adaptation strategies map to passive mechanical feedback, active sensing/control, or both?
- **Acoustic control ↔ mechanical reconfiguration:** can mechanical state changes provide useful wave-control functions, and what are the trade-offs in bandwidth, loss, tuning speed and energy?
- **Kirigami/origami ↔ programmable stiffness/nonreciprocity:** are there transferable design rules for multistability, buckling-mode selection and direction-dependent response?
- **Material dynamics ↔ physical information processing:** when does a material's memory/nonlinearity become useful computation, and what evidence exists beyond analogy?
- **Actuation ↔ energy autonomy:** which mechanisms require continuous power, which latch or retain states, and which can harvest environmental energy?

For every apparent connection, CRE's synthesis must distinguish demonstrated results, numerical/theoretical proposals, analogies, and speculation. The output should identify counter-evidence, untested assumptions, prior art, and a concrete experiment.


## HTML passage quality investigation

The first audit found excessive short passages in both Frontiers reviews (median 14 characters). Extractor v6 removed layout-only div/section/article boundaries, but a separate validation run showed no meaningful improvement:

- Mechanical review: v4 had 1,261 passages (median 14 chars; 877 under 80 chars); v6 had 1,277 (median 14; 893 under 80).
- Acoustic review: v4 had 600 passages (median 14 chars; 461 under 80); v6 had 597 (median 14; 458 under 80).

Therefore v6 is not accepted as a passage-quality improvement. Do not run claim extraction on the fragmented Frontiers passages yet. Existing v3/v4 records and the separate v6 validation database remain preserved.

The next diagnostic step is read-only: the corpus audit now reports raw HTML tag frequencies and up to 20 shortest passages for each HTML source. Run:

```powershell
.\scripts\run_research_checks.ps1 -DiagnoseFrontiers
```

This reuses the existing `frontiers_v6_validation.sqlite3` and writes `frontiers_html_diagnostics.json`; it does not re-ingest, alter, or delete source data. Use the tag counts and short-passage examples to identify whether the fragmentation comes from real short paragraphs, list/table structures, or another markup pattern before changing extraction logic again.


### Follow-up diagnostics (2027-01-02)

The local check run after the v6 diagnostics change completed with 188 tests passing (one upstream PyMuPDF deprecation warning). The original workspace audit reported SQLite integrity PASS, no foreign-key/offset/source-hash errors, six documents, and 4,997 passages. Overall quality remains REVIEW because of challenge-page and short-passage flags; do not treat integrity PASS as extraction-quality PASS.

The raw HTML counters show the two Frontiers pages are list-heavy (mechanical review: 1,052 `li`, 744 `p`; acoustic review: 641 `li`, 331 `p`). The shortest extracted samples include isolated numeric labels and tiny reference/UI labels. This makes nested list/paragraph markup and reference-page content plausible contributors, but does not yet prove which pattern creates the fragments.

The latest branch adds read-only per-list diagnostics: list-item text lengths, numeric-only items, nested block-tag counts, and representative short list items. Re-run `-DiagnoseFrontiers` after pulling the latest branch and inspect `html_list_structure` in the output before changing passage-boundary behavior. No further HTML extraction change is accepted yet.

## Gold-set calibration progress (2027-01-02)

The read-only source inventory exported from the Active-Metamaterials workspace was inspected. It contains three usable review-paper records for a first calibration tranche (one PMC v3 extraction and two Frontiers v4 extractions), plus duplicate older Frontiers v3 snapshots and one reCAPTCHA challenge capture. The challenge record is excluded from research evidence. The older Frontiers v3 snapshots are retained as extraction-regression material, not separate scholarly works.

A 12-question calibration draft is now checked in at `evals/gold_calibration_batch.json`:

- 3 questions anchored in *Mechanical metamaterials and beyond*.
- 3 questions anchored in *Programmable mechanical metamaterials: basic concepts, types, construction strategies—a review*.
- 3 questions anchored in *Tunable, reconfigurable, and programmable acoustic metasurfaces: A review*.
- 3 cross-paper comparison questions.
- 15 candidate passage anchors with exact extracted-text offsets and source/passage provenance.

The anchors are deliberately marked `candidate_anchor_not_human_verified`; all questions remain `draft_question_requires_human_review`, and answerability remains `not_assessed`. No relevance grades, proposition relationships, answer facets, system answers, answer-quality scores, or adjudications have been generated. The draft must not be used as a frozen gold set or reported as benchmark performance.

The branch now includes `scripts/validate_gold_calibration.py`, `tests/test_gold_calibration.py`, and `scripts/run_gold_calibration_checks.ps1`. The validator checks the source inventory and calibration manifest hashes, source/extraction provenance, exact quote offsets, passage membership, and draft-only annotation boundaries. It opens no database and makes no changes. The focused tests passed locally (7 passed); the validator passed against the exported six-record inventory (12 cases, 3 selected source documents, 15 anchors).

**Next evaluation work:** manually review the 12 questions and each candidate anchor against the original papers; add or reject evidence and distractors; then independently annotate the accepted calibration cases using `GOLD_SET_ANNOTATION_GUIDE.md`. Expand beyond the three review papers with primary studies and disciplinary breadth before the 30–50-question pilot and held-out evaluation. Agreement statistics, adjudication, held-out retrieval/citation/answer-quality reporting, and Step 5.2 completion remain outstanding.
