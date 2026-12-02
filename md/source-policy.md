# Provider permissions

The source registry records read, assistance and submission permissions independently. LinkedIn and Indeed are manual only without platform authorization. The manual Chrome window opens the Australian Indeed homepage and the European EURES vacancy search alongside the other configured job sites. [LinkedIn policy](https://www.linkedin.com/help/linkedin/answer/a1341387/prohibited-software-and-extensions) · [Indeed terms](https://au.indeed.com/legal) · [Overseas job alerts](search-alerts.md)

Lever documents third-party reads of published postings. The local adapter can read an individually reviewed public employer board by GET for one approved run. Check the employer’s own terms, confirm the jurisdiction and board identity, and keep a dated permission record. The adapter checks the board permission again before connecting and stops after access denial, rate limiting, unexpected redirects or challenges. It uses the documented public endpoints. [Lever Postings API](https://github.com/lever/postings-api)

Start Agent includes Lodgify's reviewed public Lever board for Spain. The bundled scope in `config/agent-boards.json` limits reads to that employer's published API records with designated Spain location labels. Listings without an original publication date keep that field unknown. [Employer careers](https://www.lodgify.com/careers/) · [Official board](https://jobs.lever.co/lodgify) · [Lever Postings API](https://github.com/lever/postings-api#sites)

After verifying an employer board and public read permission, record it under ignored `private/provider-permissions.local.json`. This file replaces the bundled board list when present. Use `locations` with exact provider labels when a board covers several countries. The example uses an illustrative employer.

```json
[
  {
    "site": "example",
    "region": "global",
    "employer": "Example Employer",
    "country": "United Kingdom",
    "employer_careers_url": "https://example.com/careers",
    "permission_url": "https://example.com/terms",
    "checked_on": "2026-12-01",
    "public_read_approved": true
  }
]
```

The **Start Agent** panel shows the reviewed boards and one-hour scope. For a manual dry run in **Discovery**, select **Lever**, the reviewed board and a matching country scope, then review the domains and actions. The government-register workflow uses an owner-downloaded CSV. [UK sponsor register](https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers)

Dedicated headed browser assistance is available against the synthetic localhost form. External browser assistance and submission require separate employer and provider permission and a reviewed adapter. Manual handoff is the application workflow for this release. Use normal browser navigation for your manual work, and record the outcome in the dashboard once you have evidence.
