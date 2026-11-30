# Windows setup and first run

## Launch

From the project folder, run `start.bat` and open `http://127.0.0.1:8765`. Keep the terminal open while using the dashboard. Press Ctrl+C in that terminal to shut down. `start.ps1` is also available where local PowerShell policy allows it.

The launcher uses the ignored project virtual environment when present. From a clean checkout with CPython 3.13 on PATH, install the free dependencies and start the application.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\start.bat
```

Document rendering and the demo browser assistant use locally installed Chrome on Windows. If needed, set `JOB_AGENT_CHROME` to a compatible Chrome executable. On a machine without Chrome, use Playwright Chromium and set `PLAYWRIGHT_BROWSERS_PATH` to a project-local directory under ignored `data/` before installing and running it.

## First run

1. Turn on **Demo mode** and choose **Load demo jobs**. Open a job, inspect its flags and evidence, and prepare a package to try the workflow with synthetic data.
2. Turn off demo mode. Open **Profile & documents**, review the reconciled facts, and download the baseline and tailoring PDFs. Regenerate them if you want to include verified professional links. Approve the facts and both layouts once you have reviewed them. The original masters stay in the private profile directory.
3. Use **Discovery** to review and start a manual dry run. Search using the displayed query, import a posting with **Import job**, and work through the **Review** queue. A downloaded official UK sponsor register can be imported from Discovery. A register match supports employer capability. Verify sponsorship for the individual vacancy.
4. Prepare documents for a reviewed job, verify the employer portal and current vacancy status, then use the manual handoff. Only select screening answers for the archive when you actually disclosed them. Save confirmation evidence or record an uncertain outcome under **Applications**.

Real and demo records are isolated. The dashboard writes to ignored `data/`. Generated PDF copies and exact application archives remain local. General HTTP logs omit request bodies and screening values. CSV and JSON job exports omit job descriptions, confirmation receipts, and compensation. Keep exports and downloaded materials private.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
node --check assets/js/app.js
node --check assets/js/features.js
```

The tests use synthetic postings and disposable SQLite databases. Browser tests exercise the local dashboard and mock portal. Provider tests use mocked responses. The live workspace requires your own board review, explicit run approval and manual application submission. Provider extension instructions are in [source policy](source-policy.md).
