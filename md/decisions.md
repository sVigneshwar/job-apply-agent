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

## Resume layout and tailoring revision

- Use a private reconciled content file for verified narrative details, with identity, dates, official roles, education and available links read from their existing sources. The complete baseline includes employer-specific bullets and safe project summaries. Keep the reference's compact Garamond style, section rules and employer headers. Balance the two-page profile layout around the employer groups.
- Use the same job tailoring logic for the labeled example and saved postings. Essential matching skills take priority. Tailoring can focus the summary, use verified keyword wording and reorder existing bullets within each employer or move a relevant project earlier. Employer order, facts, titles, dates and core profile details stay fixed. The template revision requires a fresh approval.

## Resume alignment revision

- Put the employer and latest confirmed title in the left column, and the full month-year employment span and verified location in the right column on separate rows. Retain the exact role history in the private profile. Start the earlier employer on page one and continue its bullets on page two.
- Replace the languages footer with certifications from the ignored resume content file. Use versioned preview filenames so revised drafts can be distinguished from prior downloads.

## Natural pagination and grouped skills

- Let the approved print template paginate by content. Keep grouped Skills after Work Experience as in the master. Use the master’s category labels and confirmed wording, retain the separate practice row, and prioritize verified JD terms within each group.
- Describe the automation work with terms for agent creation, reusable instructions, workflow automation and browser automation. Keep candidate-specific wording in the ignored resume profile. [Claude Code skills documentation](https://code.claude.com/docs/en/skills) · [Anthropic agent guide](https://www.anthropic.com/research/building-effective-agents) · [Playwright Library](https://playwright.dev/docs/library)

## Bounded discovery and original resume

- Keep the standalone local pipeline and the source permission registry. JobOps remains a read-only architectural reference. AIHawk's auto-apply workflow and Browser Use's general-purpose navigation offer less control over provider permissions and deterministic eligibility checks than the existing adapter. [JobOps](https://github.com/DaKheera47/job-ops) · [AIHawk](https://github.com/feder-cr/Auto_Jobs_Applier_AI_Agent) · [Browser Use](https://github.com/browser-use/browser-use)
- Start runs explicitly from the dashboard and persist the absolute one-hour deadline. Separate the temporary agent Chrome session, which is limited to localhost, from the ordinary Chrome profile used for manual login. The reviewed provider reads use the documented public endpoint and require no credentials.
- Use the owner-selected original Senior Developer PDF in unattended application packages. Verify the file hash against the run's selected revision and persist the exact bytes locally. Keep future form assistance and submission authorization specific to the employer and provider. Current external application submission is manual.

## Current master and cover-letter workflow

- Use the latest master resume PDF byte for byte in both manual and unattended preparation. Preserve historical packages and archives. Cover letters are the only newly rendered documents. Keep text by default and render a one-page attachment when requested.
- Separate rounded resume experience from completed employment duration. Keep secondary workflow matching grounded in CMS and browser work and distinguish the personal project from professional experience.
- Put priority overseas markets first and exclude domestic roles at evaluation. Use provider-native alerts and local alert intake for manual sources, with reviewed public boards for unattended reads. [Overseas job alerts](search-alerts.md)

## One regular Chrome session window

- Open the dashboard first and manual job sites alongside it in the existing dedicated project profile. Starting from that dashboard reuses the window. The background worker reads approved public boards independently of Chrome. Playwright remains available for the local demo portal.
- Show source checkpoints, the current or next scheduled board check, and provider errors on the dashboard. Stop ends discovery and leaves the browser session available for manual use.
