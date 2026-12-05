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

## Resume preview revision

- Replaced the sparse profile preview with a complete baseline based on the private profile and resume masters. It includes verified work bullets under both employers, the fuller summary, skills, selected projects, education and languages. The revised two-page design uses the reference’s compact headings, Garamond and employer date alignment. The private masters passed before-and-after hash checks.
- The example uses a labeled sample JD. Saved postings use the same tailoring logic to focus the summary, prioritize verified keywords and reorder relevant work bullets and projects. Default-only uses the complete baseline. Package details show the changed sections. The revision requires renewed owner approval.
- Ran `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` and passed all 18 tests. Separately tested both modes with the actual profile and a synthetic JD in a disposable database, validated the two-page PDFs and fixed facts, and checked the revised preview and package views in Chrome. JavaScript syntax and `git diff --check` passed.
- Saved the revised drafts to ignored `output/resume-review/`. Generated them in isolated storage while the existing dashboard instance was running. Restart the dashboard and generate the previews to review the new template there.

## Resume template v4

- Aligned employment names and titles with separate right-aligned date and location rows. Consolidated the earlier employer into one heading and moved its first three bullets onto page one. Page two continues the work and ends with Certifications. The owner-confirmed result is in the ignored profile content file.
- Verified both two-page review PDFs and a saved-JD tailored resume in a disposable database. Checked title uniqueness, employment spans, bullet placement, section order, matching header edges, page margins, and selectable text. Visually compared rasterized pages using a text-free layout image. The master file hashes were unchanged. Verified versioned filenames through the localhost download route.
- The preparation suite and the complete 18-test suite passed. Saved both v4 review PDFs under ignored `output/resume-review/`. Existing dashboard sessions load the revision after restart.

## Resume template v5

- Removed forced page breaks and moved the master-style grouped Skills below Work Experience. Added the confirmed agent and automation skills and corrected the PTE result in the ignored profile content.
- Verified both review PDFs and a saved-JD version. Checked print margins, section order, complete work text, selectable pages, master consistency, and Playwright prioritization within its skill group. Visually compared the rendered layouts using text-free page images. Both previews fill most of the first page and continue naturally onto the second.
- All 20 tests passed, including short and long print layouts and skill grouping. Saved both v5 review PDFs under ignored `output/resume-review/`. The profile page uses v5 after the dashboard is restarted.

## One-hour discovery agent

- **Start Agent** opens a fresh Playwright Chrome dashboard and starts a local worker with a 60-minute deadline. Public reads are due at start and at 15, 30 and 45 minutes. The worker keeps going after the dashboard closes. **Stop** ends the run and closes its dedicated Chrome session. The manual sign-in window uses a separate ignored local Chrome profile for LinkedIn, Indeed, Glassdoor, SEEK and EURES.
- The reviewed read scope defaults to Lodgify's published Lever board for selected Spain locations. A scoped live check completed successfully. It found one in-scope role and saved it as skipped after eligibility evaluation. The test used disposable SQLite storage and recorded zero submissions. [Reviewed source and scope](source-policy.md)
- Qualifying jobs with confirmed vacancy sponsorship, sufficient match score and no open flags receive a local package containing the exact original Senior Developer PDF. The dashboard shows job site, direct posting link, status and reason, with date sorting, site checkboxes and 10, 20, 50 or All rows. Manual application outcomes retain link, reason and evidence. Live submission awaits separately verified permissions and an employer-specific adapter.
- The full 22-test suite passed. The worker test verified unattended rechecks, deduplication, original PDF bytes, flags and deadline expiry. A headed Chrome smoke test verified that the Start and Stop buttons open and close the dedicated session and persist the stop. Dependency, syntax and Git whitespace checks passed.

## Master resume and tailored cover letters

- The current master PDF supplies all application resumes. Manual and unattended preparation archive its exact bytes. Resume generation and preview controls were retired. Existing application archives remain readable.
- Reconciled the private profile with the latest masters and preserved confirmed screening answers. The evaluator uses completed employment periods for experience checks and distinguishes professional workflow skills and the personal project. The search ranks Europe, Australia, Japan and South Korea first and excludes India-based vacancies. The dashboard has overseas search shortcuts and the [manual alert checklist](search-alerts.md).
- Validated three representative cover letters in an isolated database for senior frontend, AI-augmented frontend and CMS automation. All three matched the scoped role and availability facts. The text and PDF versions matched, each PDF had one selectable US Letter page, and all three application packages retained the original resume bytes. The six sample files are under ignored `output/cover-letter-review/`.
- All 21 current tests passed. The suite covers exact resume bytes, cover letter format and layout, experience calculation, geography, Python scope, archived materials and privacy. JavaScript syntax, dependency, and Git whitespace checks passed. The sample checks submitted zero applications and used no live portal sessions.

## Combined session window and live discovery

- Start Agent opens a regular Chrome window with the dashboard first and the five configured manual job sites in the same window. Starting from that tab reuses it. Runtime visibility uses the dashboard's board checkpoints and pipeline results.
- All 23 tests passed, including the window launch command, live scan progress, and Start and Stop from the dashboard. Applied the update between scans and verified that the active run resumed with the original deadline.
