# Implementation status

## Phase 1

- Installed the signed CPython 3.13.17 runtime in ignored project storage and created an ignored virtual environment. Installed the three free dependencies in `requirements.txt`. `pip check` passed.
- Added the loopback dashboard, SQLite initialization, manual import, immutable snapshots, initial filters and exports, and isolated demo records. The Windows batch launcher started the server on `127.0.0.1:8765`.
- `python -m unittest discover -s tests -v` passed the first three tests covering imports, deduplication, restart, date boundaries, demo isolation, private-path denial, request origin and token checks, and redacted exports. A Chrome smoke test verified the dashboard and demo isolation.
- Verified the existing private directories and inputs with `git check-ignore` and checked index and reachable history. The existing starter-file deletion was retained.

## Phases 2 and 3

- Implemented manual and local alert import, date filters, evidence-backed sponsorship and match decisions, local UK sponsor CSV import, flags and bulk review. Confirmed sponsorship requires verified vacancy evidence. Register matches provide employer-level evidence. The targeted core and evaluation suite passed six tests.
- Reconciled the supplied DOCX and PDF pairs with the owner’s verified profile. Generated two private PDF previews in the application database. Both passed page count, text extraction, content and layout-bound checks. Owner factual and visual approval is pending and controls the manual handoff gate. Professional links are opt-in during review. PDF is the supported generated document format.
- Added fixed-template smart, default and always-tailor modes, a text-first cover letter with attachment support, and screening answer lookup from the confirmed local file. Expected salary uses owner-verified market and visa evidence when applicable. Screening revisions preserve the exact reviewed value for the archive. The targeted preparation suite passed four tests.

## Phases 4 and 5

- Implemented provider registry, manual discovery tasks, bounded runs, pause/resume/stop, checkpoint recovery, run reporting, and an opt-in read-only Lever adapter. Lever was tested using mocked responses and is disabled by default. No external employer board has been enabled. Setup for a separately reviewed public board is documented in [source policy](source-policy.md).
- Verified a dedicated headed Chrome session opened a synthetic localhost form, filled the synthetic preview, and closed on request. Local portal tests covered login, OTP, CAPTCHA, payment, closure, denial, rate limiting, and redirects. External form assistance and automated submission are pending documented provider and employer authorization. Manual handoff, confirmation evidence, duplicate protection, uncertain outcomes, redacted history, and interview preparation are available locally.

## Phase 6 verification

- Ran `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` on 1 December 2026. All 16 tests passed, including a Chrome test from synthetic import and dry-run discovery through package generation and the application archive. A Windows worker cleanup race surfaced in an earlier run and was corrected by joining provider workers on shutdown.
- Ran both `node --check` commands from the [setup guide](setup-guide.md), `pip check`, and `git diff --check`. All passed. The Windows launcher bound to `127.0.0.1:8765` and blocked a second instance. The local database migrated from v1 to v2 and passed SQLite integrity checks. The unapproved baseline previews survived the migration.
- Final Git audit found zero tracked or unignored files under the private, data, output, logs, reference checkout and virtual environment paths. All application testing used synthetic postings and local mock forms. The real job workspace was empty after testing. No real applications were submitted.
- A synthetic dashboard screenshot is saved at ignored `output/dashboard-demo.png`. Next owner step is the one-time profile and layout review, followed by a manual discovery run. Runtime Codex integration is deferred. The local application uses deterministic processing.
