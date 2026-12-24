# Delivery handoff

## Delivered scope

The copilot runs a FastAPI web UI and a LangGraph workflow for direct conversation,
private knowledge retrieval, web fallback and insufficient-evidence responses.
OpenAI supplies embeddings and model calls, Pinecone stores private chunks, Tavily
provides web excerpts and SQLite records chat questions, selected sources and traces.
The [component diagram](images/architecture.png) follows these implemented paths.

The three delivery segments preserve existing Pinecone indexes, initialize audit
state on startup, reject empty evidence and unsupported web citations, and isolate
bounded upload staging. Ingestion is disabled until an admin key is configured.
Uploaded documents use stable basename labels. Repeated names no longer overwrite
local parser inputs. Staging files are removed on normal success and exceptions.

## Verification

- 30 offline tests on the delivery workstation, including actual text, Markdown and
  DOCX parsing, boundary sizes, concurrent same-name uploads and failure cleanup.
  Provider adapters are controlled; this does not validate remote writes.
- Existing graph tests run the compiled workflow through controlled model/search/
  retrieval adapters. Existing index tests cover reuse, mismatch preservation and
  readiness bounds.
- The HTTP probe runs against an actual Uvicorn listener and checks health, rendered
  HTML, CSS and unconfigured ingestion rejection. SQLite startup schema is checked
  separately. `/api/health` reports liveness, not provider readiness.
- Hosted CI runs the test suite on Python 3.11 and 3.13. Its container job builds
  the actual image and runs HTTP, UID, schema and payload checks with a read-only
  root filesystem, no capabilities and temporary writable state.
- Dependency compatibility, compilation and whitespace checks accompany the suite.
  The local Docker daemon is unavailable; actual image validation runs in hosted CI.

See the repository Actions runs for the current commit's results. No live provider,
cloud deployment, browser interaction or end-to-end remote retrieval is established
by these checks. PDF parsing is retained but not covered with a real PDF regression
fixture in this segment.

## Runtime and data limits

- Chat has no user authentication, tenant isolation, rate limiting or outbound query
  privacy policy. Weak private evidence can send the current question to Tavily;
  model prompts and embeddings go to OpenAI. Obtain a suitable data policy before
  entering private company questions or documents.
- Citations are attached to retrieved inputs. Final factual support and answer-level
  grounding are not independently verified. Model routing and grading are fallible.
- File byte limits apply after framework multipart parsing. Configure ingress request
  size, timeout and concurrency limits. Extracted document size, decompression,
  parser CPU and aggregate storage/concurrency remain unbounded by that byte limit.
- Index writes can be partial on failure; there is no rollback, stable vector ID or
  idempotency policy. Upload success does not imply later model answer quality.
  Equal basename labels can identify different documents; they are display labels,
  not unique document identities. Abrupt process termination can leave staging
  directories; operational cleanup is still needed for durable upload volumes.
- Chat error responses still expose exception messages. Audit writes happen after
  generation and are not atomic with the response or provider operations. SQLite
  records raw questions and traces; apply retention and access controls externally.
- Retry settings and provider deadlines are not comprehensively validated. The
  application's graph limit and SDK timeouts can end requests before a useful reply.
- Runtime state in the CI/README tmpfs example is ephemeral. A durable deployment
  needs a writable state volume owned by UID/GID 10001 and a recovery plan.

## Attribution and stage boundary

Original Apache 2.0 license and course attribution remain in LICENSE and NOTICE.
Configured secrets, runtime data, course PDFs, archives and notebooks are excluded
from the working repository. The three-day delivery stage ends after the third
substantive PR is merged and its exact main CI passes. The fourth PR slot is unused.
Further product or deployment work requires a separate scope.
