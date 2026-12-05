import json
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from agent.browser import configure_browser, inspect_and_fill, open_session_window
from agent.core import Conflict, InputError, digest
from agent.discovery import LeverReader, ProviderStop, Runs, board_permission
from agent.documents import chrome_options
from agent.features import Features
from agent.profile import Profile
from agent.server import LocalServer
from agent.store import Store
from test_core import JOB, NOW, disposable_workspace
from test_preparation import ANSWER_FIXTURE


BOARD = {
    "site": "example", "employer": "Example Birch", "country": "United Kingdom", "region": "global",
    "employer_careers_url": "https://example.com/careers", "permission_url": "https://example.com/terms",
    "checked_on": "2026-12-01", "public_read_approved": True,
}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = disposable_workspace()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = NOW
        self.store = Store(self.root / "jobs.sqlite3", clock=lambda: self.now)
        self.profile = Profile(self.root)
        self.features = Features(self.store, self.profile)

    def test_run_lifecycle_restart_and_report(self):
        runs = Runs(self.store, self.root / "permissions.json")
        scope = {"country": "United Kingdom", "countries": ["United Kingdom"], "minutes": 1,
                 "providers": ["linkedin", "indeed"], "roles": runs.keywords["roles"][:1]}
        with self.assertRaises(InputError):
            runs.start(False, scope)
        scope["approved"] = True
        run = runs.start(False, scope)["id"]
        with self.assertRaises(Conflict):
            runs.start(True, scope)
        first = runs.get(False)["runs"][0]["next_task"]
        self.assertEqual(first["task"]["provider"], "linkedin")
        self.store.import_job(JOB)
        runs.action(False, {"id": run, "action": "checked", "position": first["position"]})
        response = runs.get(False)["runs"][0]
        self.assertEqual(response["counts"]["CHECKED"], 1)
        self.assertEqual(sum(response["jobs"].values()), 1)
        runs = Runs(Store(self.store.path, clock=lambda: self.now), self.root / "missing")
        self.assertEqual(runs.get(False)["runs"][0]["status"], "PAUSED")
        runs.action(False, {"id": run, "action": "resume"})
        self.assertTrue(runs.active(run))
        self.now += timedelta(minutes=2)
        self.assertEqual(runs.get(False)["runs"][0]["status"], "TIMED_OUT")

    def test_lever_blocks_denial_without_retry_and_validates_urls(self):
        calls = []

        def denied(request, timeout):
            calls.append(request.full_url)
            raise HTTPError(request.full_url, 429, "limited", {}, None)

        reader = LeverReader(denied)
        board = board_permission(BOARD, NOW.date())
        with self.assertRaises(ProviderStop):
            list(reader.read(board, lambda: True))
        self.assertEqual(calls, ["https://api.lever.co/v0/postings/example?mode=json"])
        record = {"id": "A-1", "text": "Frontend Developer", "descriptionPlain": "Build interfaces",
                  "hostedUrl": "https://jobs.lever.co/example/A-1",
                  "lists": [{"text": "Requirements", "content": "<li>CSS</li><script>injected</script>"}]}
        self.assertIn("CSS", reader.posting(board, record)["description"])
        self.assertNotIn("injected", reader.posting(board, record)["description"])
        self.assertIsNone(reader.posting(board, record | {"hostedUrl": "https://evil.example/A-1"}))

    def test_provider_worker_stops_source_and_preserves_manual_queue(self):
        perm = self.root / "permissions.json"
        perm.write_text(json.dumps([BOARD, BOARD | {"site": "another", "employer": "Example Cedar"}]),
                        encoding="utf-8")
        checked = []

        class BlockedReader:
            def read(self, board, active):
                checked.append(board["site"])
                if active():
                    raise ProviderStop("The provider denied or rate-limited access.")
                return []

        runs = Runs(self.store, perm, BlockedReader())
        self.addCleanup(runs.close)
        runs.start(False, {"providers": ["lever"], "boards": ["global:example", "global:another"],
                           "countries": ["United Kingdom"], "roles": runs.keywords["roles"][:1], "approved": True})
        deadline = time.monotonic() + 5
        while True:
            status = runs.get(False)["runs"][0]
            if status["counts"].get("BLOCKED") == 2:
                break
            if time.monotonic() > deadline:
                self.fail("Worker did not checkpoint the provider stop.")
            time.sleep(.025)
        self.assertEqual(checked, ["example"])
        self.assertEqual(status["next_task"]["task"]["kind"], "manual")

    def test_agent_run_checkpoints_prepares_original_and_expires_without_dashboard(self):
        (self.root / "candidate-profile.md").write_text(
            "- Professional production experience: JavaScript, CSS, HTML, and accessibility.", encoding="utf-8")
        (self.root / "application-answers.json").write_text(json.dumps(ANSWER_FIXTURE), encoding="utf-8")
        resume = b"%PDF-1.4\nSynthetic resume fixture\n%%EOF"
        (self.root / "Senior Developer.pdf").write_bytes(resume)
        parser = patch("agent.documents.pdf_text", return_value=["Example Candidate", "Page two"])
        parser.start()
        self.addCleanup(parser.stop)
        permission = self.root / "permissions.json"
        permission.write_text(json.dumps([BOARD]), encoding="utf-8")
        match = JOB | {"provider": "lever", "employer_verified": True,
                       "description": "We provide visa sponsorship. Build accessible interfaces using JavaScript, CSS and HTML.",
                       "url": "https://jobs.lever.co/example/FE-1"}
        uncertain = match | {"requisition": "FE-2", "url": "https://jobs.lever.co/example/FE-2",
                             "description": "We provide visa sponsorship. Build interfaces using JavaScript.", "posted_date": ""}

        class Reader:
            def read(self, board, active):
                return [match, uncertain]

        runs = Runs(self.store, permission, Reader(), self.features.documents.prepare_original)
        self.addCleanup(runs.close)
        self.assertEqual(runs.agent_scope()["minutes"], 60)
        self.assertEqual(runs.agent_scope()["submission_cap"], 0)
        with self.assertRaises(Conflict):
            runs.start(False, {"approved": True, "boards": []}, resume_hash=digest(resume))
        run = runs.start(False, {"approved": True, "boards": ["global:example"]}, resume_hash=digest(resume))["id"]

        def checkpoint(sql, value):
            limit = time.monotonic() + 5
            while time.monotonic() < limit:
                with self.store.connection() as db:
                    if db.execute(sql, (run,)).fetchone()[0] == value:
                        return
                time.sleep(.025)
            self.fail(f"Worker did not record {value!r}.")

        checked = "SELECT count(*) FROM run_tasks WHERE run_id=? AND status='CHECKED'"
        checkpoint(checked, 1)
        progress = runs.get(False)["runs"][0]
        self.assertEqual(progress["last_scan"]["employer"], BOARD["employer"])
        self.assertIn("2 postings read", progress["last_scan"]["detail"])
        self.assertEqual(progress["next_task"]["task"]["not_before"], "2026-12-01T20:15:00Z")
        results = {job["requisition"]: job for job in self.store.list_jobs({}, False)["jobs"]}
        self.assertEqual(results["FE-1"]["status"], "READY_FOR_REVIEW")
        self.assertIn("I am interested in joining", self.features.documents.package(
            results["FE-1"]["id"], False)["content"]["cover_letter"])
        self.assertEqual(results["FE-2"]["status"], "FLAGGED")
        self.assertIn("sponsorship is confirmed", results["FE-1"]["reason"])
        self.assertEqual(results["FE-2"]["flag"], "JOB_DATE_UNKNOWN")
        with self.store.connection() as db:
            artifact = db.execute("SELECT a.bytes,p.id FROM artifacts a JOIN packages p ON p.id=a.package_id").fetchone()
            self.assertEqual(artifact["bytes"], resume)
        handoff = self.features.tracking.handoff(results["FE-1"]["id"], False,
                                                 {"rechecked": True, "package_id": artifact["id"]})
        self.assertEqual(handoff["url"], match["url"])
        self.now += timedelta(minutes=15)
        runs.wake.set()
        checkpoint(checked, 2)
        self.assertEqual(self.store.list_jobs({}, False)["total"], 2)
        self.assertEqual(self.store.list_jobs({}, False)["counts"]["prepared"], 1)
        self.assertEqual(self.store.list_jobs({}, False)["counts"]["submitted"], 0)
        self.now += timedelta(minutes=45)
        runs.wake.set()
        checkpoint("SELECT status FROM runs WHERE id=?", "TIMED_OUT")

    def test_one_regular_chrome_window_opens_dashboard_tab_first(self):
        providers = self.store.providers.values()
        with patch("agent.browser.chrome_options", return_value={"executable_path": "chrome.exe"}), \
                patch("agent.browser.subprocess.Popen") as launch:
            result = open_session_window(self.root, "http://127.0.0.1:8765", providers)
        self.assertEqual(result["opened"], 5)
        launch.assert_called_once()
        command = launch.call_args.args[0]
        self.assertEqual(command.count("--new-window"), 1)
        self.assertNotIn("--no-sandbox", command)
        self.assertEqual(command[command.index("--new-window") + 1], "http://127.0.0.1:8765/?session=1")
        self.assertEqual(command[-5:], [provider["home"] for provider in providers if provider["home"]])

    def test_manual_outcome_requires_evidence_and_redacts_salary(self):
        (self.root / "candidate-profile.md").write_text(
            "- Professional production experience: JavaScript, CSS.", encoding="utf-8")
        (self.root / "application-answers.json").write_text(json.dumps(ANSWER_FIXTURE), encoding="utf-8")
        job_id = self.store.import_job(JOB)["id"]
        track = self.features.tracking
        notice = self.features.screening(job_id, False, {"field": "notice"})
        salary = self.features.screening(job_id, False, {"field": "current_ctc", "required": True, "currency": "INR",
                                                        "unit": "annual", "lawful_verified": True})
        (self.root / "application-answers.json").write_text(json.dumps(ANSWER_FIXTURE | {"notice_period_days": 5}),
                                                           encoding="utf-8")
        details = {"action": "unconfirmed", "evidence": "Synthetic: confirmation did not appear.",
                   "external_package": True, "confirmed": True,
                   "screening": [notice["revision"], salary["revision"]]}
        with self.assertRaises(InputError):
            track.application(job_id, False, details | {"confirmed": False})
        track.application(job_id, False, details)
        self.assertEqual(self.store.list_jobs({}, False)["counts"]["submitted"], 0)
        with self.assertRaises(Conflict):
            track.application(job_id, False, details)
        track.application(job_id, False, {"action": "submitted", "evidence": "Synthetic receipt REFERENCE-123",
                                          "confirmed": True})
        track.application(job_id, False, {"action": "interview", "date": "2026-12-20"})
        self.assertEqual(self.store.list_jobs({}, False)["counts"]["submitted"], 1)
        saved = track.summary(job_id, False)
        self.assertEqual(saved["answers"][0]["value"], 0)
        self.assertEqual(saved["answers"][1]["value"], "Compensation disclosed")
        self.assertEqual(self.store.detail(job_id, False)["status"], "INTERVIEW")
        with self.assertRaises(InputError):
            track.delete(job_id, False, {})
        track.delete(job_id, False, {"confirmed": True})
        self.assertEqual(self.store.list_jobs({}, False)["total"], 0)

    def test_browser_local_mock_stops_and_prefills(self):
        with LocalServer(self.store, 0) as server:
            server.features = self.features
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(headless=True, **chrome_options())
                    try:
                        cases = {
                            "open": "PREVIEW_FILLED", "login": "LOGIN_REQUIRED", "otp": "CAPTCHA_OR_OTP",
                            "challenge": "CAPTCHA_OR_OTP", "payment": "PAYMENT_REQUEST", "closed": "JOB_CLOSED",
                            "denied": "SITE_ACCESS_DENIED", "limited": "SITE_ACCESS_DENIED",
                            "redirect": "SITE_REDIRECT_BLOCKED",
                        }
                        for scenario, expected in cases.items():
                            with self.subTest(scenario=scenario):
                                context = browser.new_context(service_workers="block")
                                destination = server.origin + "/mock/application?scenario=" + scenario
                                configure_browser(context, destination)
                                page = context.new_page()
                                self.assertEqual(inspect_and_fill(page, destination, "Synthetic example."), expected)
                                if scenario == "open":
                                    self.assertEqual(page.get_by_role("textbox").input_value(), "Synthetic example.")
                                    self.assertTrue(page.get_by_role("button", name="Submit disabled").is_disabled())
                                context.close()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
