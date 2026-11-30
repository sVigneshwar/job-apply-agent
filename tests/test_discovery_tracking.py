import json
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from urllib.error import HTTPError

from playwright.sync_api import sync_playwright

from agent.browser import configure_browser, inspect_and_fill
from agent.core import Conflict, InputError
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
