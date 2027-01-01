# CRE Human-Assisted Research Acquisition Plan

## Goal

Add a safe, local-first, semi-automatic workflow for discovering research papers, checking whether their full text is directly retrievable, handing interactive access to the user when it is not, and importing user-approved files into the existing research pipeline with provenance intact.

The workflow must never attempt to solve, bypass, outsource, or automate CAPTCHA challenges or publisher access controls. A browser hand-off is only a way for the user to complete an access step manually.

## Product workflow

1. **Discover** candidate scholarly works from a public bibliographic search service. Return useful metadata (title, authors, year, DOI, venue, abstract where available, and landing-page/full-text links) and retain the provider/source of each field.
2. **Review and queue** candidates in the local SQLite research workspace. Avoid silently downloading or extracting full text during discovery. Deduplicate by DOI where available and by normalized title/provider identifier otherwise.
3. **Check accessibility** using CRE's existing bounded, SSRF-hardened HTTP retrieval. Distinguish accessible full text, metadata-only/landing pages, CAPTCHA or access-denied responses, unsupported formats, and transient errors. Do not treat a challenge page as a research document.
4. **Hand off interactive access** by opening the selected landing/full-text URL in the user's default browser. CRE must not inspect, click, submit, solve, or otherwise automate the CAPTCHA. The user completes the interaction and independently saves or exports a permitted copy.
5. **Approve and import** the user-selected local PDF/HTML/text file. Show the candidate metadata and the selected file before import; require an explicit confirmation. Preserve the candidate landing URL, DOI, bibliographic metadata, local file path as an acquisition event, and content hash. Never infer that a downloaded file is authentic merely because the user associated it with a candidate.
6. **Resume research** through existing ingestion, extraction, citation, indexing, and synthesis commands. Queue states and failures must remain inspectable and retryable.

## Implementation phases

### Phase 1 — Data model and persistence
- Add a versioned SQLite schema for acquisition candidates / acquisition events, following existing migration conventions.
- Store stable candidate IDs, provider identifiers, bibliographic metadata, source URLs, discovery timestamp, status, accessibility outcome, associated document ID when imported, and structured error details.
- Enforce safe status transitions and deduplication without overwriting existing research documents or provenance.
- Add store APIs and migration/round-trip tests.

### Phase 2 — Scholarly discovery
- Integrate one public bibliographic search API (prefer OpenAlex or Crossref; no API key or user account required for the initial implementation).
- Bound timeouts, result counts, response sizes, and validate returned URLs.
- Parse provider responses defensively; preserve provider IDs and metadata provenance.
- Add deterministic tests using mocked HTTP responses. No live network dependency in the unit suite.

### Phase 3 — Accessibility assessment and browser hand-off
- Add bounded access checks that classify full-text availability separately from metadata/landing pages and challenge/access-denied pages.
- Detect common CAPTCHA/access-denied markers conservatively; uncertain cases must be classified as unknown/review-required, never as successful full text.
- Add an explicit CLI command to open a candidate URL with the system browser using Python's standard browser integration.
- Never automate browser interaction or CAPTCHA completion. Avoid browser cookies/session scraping and avoid weakening current URL-fetch security.

### Phase 4 — Human approval and local-file import
- Add a CLI flow to select a queued candidate, display metadata and expected file details, request explicit user confirmation, and import a user-selected local file through the existing ingestion API.
- Validate file existence, supported extension, size/page limits, and non-empty extraction.
- Associate the imported document with the candidate through a separate acquisition record; preserve the original document/source records and avoid changing their content-addressed identity.
- Record that the file was user-supplied and that its relationship to the candidate is user-asserted, not cryptographically verified.

### Phase 5 — CLI, reporting, and documentation
- Provide clear commands for search, listing/status, accessibility check, browser open, import, and retry/recheck.
- Emit machine-readable JSON summaries and useful human-readable errors; keep the existing ingest and workflow commands compatible.
- Document the complete semi-automatic workflow, safety boundaries, supported source formats, and limitations.

### Phase 6 — Verification and cleanup
- Add unit/integration tests for discovery parsing, persistence/migrations, duplicate handling, challenge-page rejection, browser launch injection, user cancellation, import provenance, invalid files, and retry behaviour.
- Run the full Python suite and existing CLI/package/browser CI checks.
- Review security properties: SSRF protections remain in force; no CAPTCHA bypass; no hidden browser automation; bounded network operations; no accidental source replacement.
- Update README and relevant installation/API documentation.
- Delete this plan file only after all implementation phases and review are complete. The final implementation PR must not contain this temporary plan.

## Acceptance criteria

- A user can discover and persist a set of scholarly candidates from a topic query.
- Candidate metadata and provenance survive closing and reopening CRE.
- CRE can distinguish a full-text response from a landing page or CAPTCHA/access-denied response without ingesting challenge HTML as a paper.
- The user can open a candidate in their normal browser and complete any interactive access manually.
- The user can explicitly select and approve a local paper file for import.
- The resulting document remains in the existing source store and can be processed by the current extraction/resume/index/synthesis pipeline.
- The database records the candidate-to-document association and clearly labels it as user-supplied/user-asserted.
- Tests cover normal, failure, cancellation, duplicate, and security-sensitive cases without relying on live publisher sites.
- Existing ingestion and research workflows remain backward compatible.
- All automated CI checks pass before local testing hand-off.

## Explicit non-goals

- CAPTCHA solving, bypass, outsourcing, or automated challenge interaction.
- Circumventing publisher paywalls, login requirements, robots policies, or licensing restrictions.
- Scraping browser profiles, cookies, passwords, or authenticated sessions.
- Claiming that a user-supplied file is authentic or legally reusable based solely on metadata association.
- Replacing the existing ingestion/extraction/research pipeline.
- Building a general-purpose autonomous web crawler or downloading arbitrary search-result pages at scale.

## Delivery approach

Implement on one focused feature branch with phase-appropriate commits and tests. Prefer standard-library components and the existing architecture. Keep the user-facing interface CLI-first and Windows PowerShell friendly. Review every phase before proceeding, run CI, remove this plan, then provide the user with exact local pull and test commands.