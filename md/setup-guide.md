# Windows setup and first run

## Launch

From the project folder, run `start.bat` and open `http://127.0.0.1:8765`. Keep the terminal open while using the dashboard. Press Ctrl+C in that terminal to shut down. `start.ps1` is also available where local PowerShell policy allows it.

The launcher uses the ignored project virtual environment when present. From a clean checkout with CPython 3.13 on PATH, install the free dependencies and start the application.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\start.bat
```

Cover letter PDF rendering and the demo browser assistant use locally installed Chrome on Windows. If needed, set `JOB_AGENT_CHROME` to a compatible Chrome executable. On a machine without Chrome, use Playwright Chromium and set `PLAYWRIGHT_BROWSERS_PATH` to a project-local directory under ignored `data/` before installing and running it.

## First run

1. In **Pipeline** with Demo mode off, check the boards shown next to **Start Agent**. Click it to start the 60-minute run. It opens one regular Chrome window with the dashboard as the first tab, then LinkedIn, Glassdoor, SEEK, EURES and Indeed. Discovery continues in the local server if you close Chrome. **Stop** ends discovery and leaves the tabs available.
2. To sign in before a run, use **Open session window**. Starting from the dashboard in that window reuses its tabs. The window uses an ignored local Chrome profile. The dashboard shows each approved board check, its result and the next scheduled check. The worker starts checking immediately and repeats every 15 minutes until the deadline. The job-site tabs are for manual use.
3. Use the pipeline's date field and sort direction, **Job site** checkboxes, and 10, 20, 50 or **All** rows. Open a posting or job detail for evidence. Check **Discovery** for source coverage and **Review** for missing facts or restrictions.
4. A qualifying job gets the current master resume and a JD-specific cover letter. Copy the letter into the portal text field. If only a PDF is accepted, select the cover letter PDF option when preparing the package. Verify the vacancy, submit manually, and record the format and evidence under **Applications**. See the [manual alert checklist](search-alerts.md) for more overseas sources.
5. To try the synthetic workflow, turn on **Demo mode** and choose **Load demo jobs**. Open a job and inspect the flags and package in the local mock form.

Real and demo records are isolated. The dashboard writes to ignored `data/`. Generated PDF copies and exact application archives remain local. General HTTP logs omit request bodies and screening values. CSV and JSON job exports omit job descriptions, confirmation receipts, and compensation. Keep exports and downloaded materials private.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
node --check assets/js/app.js
node --check assets/js/features.js
```

The automated tests use synthetic postings and disposable SQLite databases. Browser tests exercise the local dashboard and mock portal. See [implementation status](implementation-status.md) for live read checks and [source policy](source-policy.md) for approved coverage and extension instructions.
