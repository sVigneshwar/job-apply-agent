# Decisions

Local-first; zero additional paid services; manual runs; smart resume tailoring; one-time corrected baseline/template approval; text-first tailored cover letters; provider permission gates; private facts ignored by Git. Record changes and tests here without private details.

Final profile answers supplied by owner; kept in ignored private files. Salary expectations research-driven, mandatory-only current pay disclosure; compensation basis ambiguity retained rather than inferred.

## Runtime and reference review

- Use CPython, standard-library HTTP and SQLite, and a plain web dashboard. Install Playwright and pypdf for browser and document capabilities. Store dependencies and runtime data locally in ignored paths. The Windows Store alias did not launch. The project-local runtime came from the Python Software Foundation NuGet package and its executable signature verified successfully.
- Reviewed JobOps v0.14.0 (`7fac74f`) read-only. Its pipeline stages and review queue inform the architectural separation. The project implements its workflows independently. Its AGPLv3 with Commons Clause license, Docker deployment, board scraping, Apify integration, analytics, Gmail, and external inference options do not fit this deployment. No reference code was downloaded or executed. [Release](https://github.com/DaKheera47/job-ops/releases/tag/v0.14.0) · [License](https://raw.githubusercontent.com/DaKheera47/job-ops/v0.14.0/LICENSE) · [Orchestrator](https://jobops.dakheera47.com/docs/features/orchestrator/)
- Provider registry records separately scoped permissions. Lever documents third-party reads of public postings. Start with disabled network adapters and manual handoff. [Lever](https://github.com/lever/postings-api) · [LinkedIn](https://www.linkedin.com/help/linkedin/answer/a1341387/prohibited-software-and-extensions) · [Indeed](https://in.indeed.com/legal)

## Local v1 implementation

- Partition demo and real jobs in SQLite. Use immutable JD snapshots and match records by requisition or canonical URL. Surface potential duplicates for an explicit owner decision. Acknowledging a flag leaves its safety consequences in place.
- Use deterministic evaluation with scores and independent eligibility decisions. Date filters follow Asia/Kolkata. Runs use a wall-clock deadline that continues while paused, and interrupted runs wait for explicit resume.
- Build the PDF template around the supplied two-page, single-column Garamond layout. Use only verified profile material, save the approval fingerprint and export hashes, and preserve old application artifacts as archived. PDF is the generated attachment format. Owner review is required when baseline facts or the layout change.
- Keep exact screening revisions and used artifacts in local SQLite. General job exports omit descriptions, receipt evidence, artifacts and screening values. Archive views redact compensation values. Current compensation uses mandatory-only, exact-basis disclosure and salary expectations require reviewed evidence.
- Ship manual handoff and a tested synthetic browser assistant. Leave external browser assistance and submission gated pending reviewed permissions and adapters. Enable Lever public reads per run only for a separately reviewed board. Keep optional Codex runtime behind future subscription and data-scope verification.
