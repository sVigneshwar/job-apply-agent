# Provider permissions

All providers begin with manual workflows and zero enabled network adapters. The source registry records read, assistance and submission permissions independently. A documented right to read a listing only covers that action. LinkedIn and Indeed are manual only without platform authorization. Other sources stay manual until their specific permissions are established. [LinkedIn policy](https://www.linkedin.com/help/linkedin/answer/a1341387/prohibited-software-and-extensions) · [Indeed terms](https://in.indeed.com/legal)

Lever documents third-party reads of published postings. The local adapter can read an individually reviewed public employer board by GET for one approved run. Check the employer’s own terms, confirm the jurisdiction and board identity, and keep a dated permission record. The adapter checks the board permission again before connecting and stops after access denial, rate limiting, unexpected redirects or challenges. It uses the documented public endpoints. [Lever Postings API](https://github.com/lever/postings-api)

After verifying the employer and public read permission, add the board to the ignored `private/provider-permissions.local.json` file. The following format uses an illustrative employer, which should be replaced with the reviewed board.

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

In Discovery, select **Lever**, the reviewed board and a matching country scope. Review the domains and actions in the run summary before starting. The government-register workflow uses an owner-downloaded CSV. [UK sponsor register](https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers)

Dedicated headed browser assistance is available against the synthetic localhost form. External browser assistance and submission require separate employer and provider permission and a reviewed adapter. Manual handoff is the application workflow for this release. Use normal browser navigation for your manual work, and record the outcome in the dashboard once you have evidence.
