# Implementation roadmap

Use README section 11 as acceptance criteria. Record actual commands and results.

1. Inspect environment and git status. Verify private paths ignored with git check-ignore; create skeleton and local server. Read-only evaluate JobOps if network allowed, no executing reference code. No live providers.
2. Build dashboard, SQLite migrations, manual JD import, exact snapshots and date filters, source/country/run/status filters, deduplication, sponsorship evidence, scoring, flags. Use synthetic fixtures explicitly marked demo.
3. Reconcile the private profile with the current masters. Use the original resume PDF in application packages. Generate JD-specific cover letter text with a one-page PDF fallback. Validate three representative letters and confirm master PDF byte equality.
4. Add permitted discovery adapters, policy registry, alert/manual imports, dedicated headed session for permitted providers only, checkpoints, bounded runs, pause/stop. Test failures using local mocks. No paid APIs.
5. Add application prep and manual handoff; optional live submission only if documented provider permission and all preconditions satisfied, with owner run approval. Never live-test real submissions.
6. Add interview-prep view, archives, exports, reports, restart/resume, privacy and failure tests. Verify launcher from clean local environment. Report limitations and next actions.

Start phases 1 and 2 immediately. Other phases may continue when tests pass and their prerequisites are met; do not wait for noncritical questions. Never fabricate confirmation or skip safety gates.

Additional acceptance tests: known answers load without repeated prompts; zero notice is distinct from overseas joining date; overseas work rights are false; optional current salary left blank; unknown fixed pay flagged; no guessed CTC/variable relationship; expected salary requires source, unit and currency; no private data staged or logged.
