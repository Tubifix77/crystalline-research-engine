# CRE deployment security threat model

**Status:** preliminary design review; not an independent security assessment.  
**Scope:** current local-first research ingestion, acquisition, extraction, retrieval, synthesis, SQLite storage, and the controls needed before any hosted deployment.  
**Last reviewed against:** PR #38 branch, 2027-01-02.

This document records the current trust boundaries, material threats, implemented controls, residual risks, and verification required by Step 5 of `RESEARCH_ENGINE_COMPLETION_PLAN.md`. It must not be read as a certification or proof of security.

## System and trust boundaries

### Current operating model

CRE is a local Python application with a command-line interface and a SQLite workspace. It can ingest local files and public HTTP(S) sources, extract text, call a configured model provider (currently tested with local Ollama), persist claims/evidence/citations, build a semantic index, and synthesize answers.

The current design is not a multi-user hosted service. It does not provide application-level user authentication, tenant isolation, role-based authorization, or managed secret storage.

### Assets to protect

- Original source bytes, extracted text, source metadata, and source-location provenance.
- Research questions, claims, evidence links, citations, synthesis outputs, and evaluation annotations.
- SQLite workspace integrity, backups, and model/extraction audit records.
- Local filesystem access, network reachability, model endpoints, and any credentials configured by a future deployment.
- Reproducibility metadata: source hashes, extraction versions, model/prompt versions, and run records.

### Trust boundaries

1. **User/local machine → CRE CLI:** local file paths, database paths, command arguments, and configuration are user-controlled.
2. **Public network → URL ingestion/acquisition:** remote servers, DNS, redirects, headers, response bodies, and metadata are untrusted.
3. **Source content → model prompts:** extracted documents may contain malicious instructions, misleading text, malformed markup, or adversarial content.
4. **CRE → model provider:** prompts and retrieved source content leave the process if a remote provider is configured. Local Ollama avoids this external transfer only when it is actually hosted locally and configured accordingly.
5. **CRE process → SQLite/filesystem:** database files, WAL files, backups, and exported reports inherit the permissions and protections of the host filesystem.
6. **Local prototype → future hosted deployment:** adding an API, workers, shared storage, or multiple users creates new trust boundaries not covered by current local tests.

## Threat register

| Threat | Impact | Existing controls | Residual risk / required work |
|---|---|---|---|
| SSRF to loopback, private, link-local, or metadata services | Access to internal services or cloud credentials | HTTP(S)-only URLs, standard-port restriction, rejection of non-global DNS answers, redirect revalidation, DNS validation at connection time, pinned socket destination, original-host TLS verification, environment proxies disabled | Deployment egress isolation is not implemented. Independent SSRF and network-boundary review is outstanding. |
| DNS rebinding or malicious redirects | Bypass of hostname checks and access to internal destinations | Resolve and validate at connection time; connect to the validated IP; revalidate redirect targets and final URL | Independent tests should cover resolver races, IPv4/IPv6 edge cases, unusual address representations, redirect chains, and runtime/network stack behavior. |
| Malicious or oversized remote responses | Memory, CPU, or disk exhaustion | Request timeout, response-size limit, PDF page limit, content-length validation, bounded read | Representative load tests, slow-stream behavior, decompression/parser limits, and deployment-level resource quotas remain outstanding. |
| Malformed or adversarial PDF/HTML content | Parser faults, resource exhaustion, misleading extraction | Format-specific parsing, explicit extraction warnings/errors, size/page limits, OCR opt-in, corpus audit | Fuzzing and resource-boundary testing for parsers/OCR are incomplete. Keep parsers patched and isolate risky processing in a constrained worker before hosting. |
| Prompt injection embedded in papers or web pages | Model follows source instructions, leaks context, or fabricates actions | Source passages are treated as untrusted data in extraction, verification, and synthesis prompts; no browser automation or tool execution is delegated to source text | Prompt-injection evaluations and model/provider-specific testing remain necessary. Prompt instructions are not a security sandbox. |
| Unsupported or misleading source-to-paper association | Wrong paper attributed to imported local content | Candidate/file association is recorded as user-asserted and not independently verified; import requires explicit local approval | UI/reporting must preserve this warning and avoid presenting the association as verified bibliographic identity. |
| Research data sent to an external model provider | Confidential documents or queries disclosed to a third party | Local Ollama is supported and has been tested; provider/model provenance is recorded | No central policy or enforcement prevents remote-provider use. Hosted deployments need data classification, provider allowlists, contractual review, and explicit disclosure/consent. |
| Unauthorized local access or shared-workspace access | Exposure or modification of research corpus and findings | Current assumption is a single-user local workspace protected by host OS permissions | No CRE authentication, authorization, tenant isolation, or database-level access control. Do not expose the current CLI/database through a network service as-is. |
| Database corruption, concurrent writes, or unsafe backup | Loss or inconsistency of research records | SQLite WAL, busy timeout, foreign keys, integrity checks, consistent backup API, and basic concurrent-write/restore tests | Monitored backup jobs, retention, off-host protection, restore drills, and production concurrency/load testing are outstanding. |
| Secrets exposed in configuration, logs, or backups | Account compromise or provider misuse | Current local workflow primarily uses local Ollama; no managed secret facility is provided | Managed secret storage, rotation, least-privilege credentials, redaction, and incident response are required before hosted use. |
| Weak observability and delayed incident detection | Security/reliability failures go unnoticed | CLI progress and persisted extraction/verification audit records | Structured logs, metrics, tracing, alerting, retention policy, and security-event monitoring are not complete. |
| Dependency compromise or unrepeatable environment | Code execution or inconsistent outputs | Dependencies are declared in project metadata; CI installs and tests the project | No complete lock/SBOM/signing policy or automated dependency vulnerability gate is established. Add supply-chain controls for deployment. |

## Existing technical controls verified in code

The URL ingestion path currently:
- accepts only HTTP and HTTPS and rejects URL-embedded credentials;
- restricts ports to the scheme's standard port;
- rejects local/internal hostnames and any DNS answer that is not globally routable;
- resolves and validates again when establishing the socket connection;
- connects to the validated IP while preserving the original hostname for the HTTP Host header and HTTPS SNI/certificate verification;
- revalidates redirect destinations and the final response URL;
- disables environment-configured proxies;
- enforces request timeouts, declared content-length checks, bounded response reads, and PDF page limits.

These are application-layer defenses. They do not replace operating-system or cloud-network egress policy.

The SQLite source store currently enables WAL, foreign keys, a busy timeout, and synchronous durability settings; it exposes integrity checks and a consistent backup method. Automated tests cover basic concurrent writes and backup restoration. These tests are not a substitute for deployment-scale load and recovery exercises.

## Required deployment controls before hosting

1. **Network isolation:** run ingestion in a worker/container with default-deny egress. Permit only required public HTTP(S) destinations through a controlled egress proxy or policy enforcement point. Block metadata, private, loopback, link-local, and internal ranges at the network layer for IPv4 and IPv6.
2. **Identity and authorization:** add authenticated users, least-privilege roles, tenant/workspace isolation, and authorization checks for every document, query, export, backup, and administrative action.
3. **Secrets:** use a managed secret store, scoped credentials, rotation, and log/configuration redaction. Never store provider secrets in SQLite or source documents.
4. **Data protection:** define data classification, retention/deletion, encryption at rest and in transit, backup access control, and provider data-handling rules.
5. **Observability:** structured logs with correlation/run IDs, metrics for ingestion/model/retrieval/storage, redacted security events, alerting, and auditable administrative actions.
6. **Reliability:** scheduled backups with monitoring, documented RPO/RTO, off-host backup protection, periodic restore drills, and representative concurrency/load/soak tests.
7. **Parser isolation:** resource limits and process/container isolation for PDF parsing, OCR, and other complex untrusted formats.
8. **Supply chain:** dependency pinning/lockfiles, vulnerability scanning, SBOM generation, and controlled build/release provenance.
9. **Incident response:** documented triage, containment, credential rotation, data-breach assessment, and recovery procedures.

## Independent review and test plan

The following work is required before marking the threat-modelling/SSRF review item complete:

- Have an independent reviewer inspect the URL parser, DNS resolution, socket pinning, TLS hostname verification, redirects, proxy handling, and all outbound network call sites.
- Test IPv4 and IPv6 loopback/private/link-local/multicast/reserved addresses, IPv4-mapped IPv6, trailing-dot and mixed-case hostnames, IDNA, credentials, unusual ports, redirects to blocked destinations, multi-answer DNS, and DNS answer changes between validation and connection.
- Verify that the actual deployment network blocks internal and metadata destinations even if application checks regress.
- Exercise slow responses, oversized chunked responses, malformed content lengths, redirect loops, parser timeouts, and resource exhaustion under enforced CPU/memory/time limits.
- Perform threat-led prompt-injection tests using hostile instructions embedded in source text; verify that no source text can authorize tools, network access, filesystem access, or changes to configuration.
- Test authentication/authorization and tenant isolation once a hosted API exists; those controls cannot be validated in the current local-only architecture.
- Run backup/restore drills and realistic concurrent ingestion/retrieval workloads; record results, failures, recovery time, and capacity limits.

## Readiness decision

**Current decision: local prototype only; not production-ready or suitable for direct exposure as a shared hosted service.**

The code has meaningful URL-ingestion and SQLite safeguards, but deployment egress isolation, identity/authorization, managed secrets, observability, monitored recovery, representative load testing, and independent SSRF/network review remain open. Update this document with reviewer identity, test evidence, findings, remediations, and a new review date before changing this decision.
