import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from agent.core import ROOT
from agent.documents import chrome_options
from agent.features import Features
from agent.server import LocalServer
from agent.store import Store
from test_core import NOW
from test_discovery_tracking import BOARD


class DashboardTest(unittest.TestCase):
    def test_live_check_status_and_starting_from_session_tab(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "data") as directory:
            store = Store(Path(directory) / "jobs.sqlite3", clock=lambda: NOW)
            with LocalServer(store, 0) as server:
                server.features = app = Features(store)
                app.runs.permission_file = Path(directory) / "permissions.json"
                app.runs.use_reviewed_defaults = False
                app.runs.permission_file.write_text(json.dumps([BOARD]), encoding="utf-8")
                server_thread = threading.Thread(target=server.serve_forever)
                server_thread.start()
                try:
                    with (patch.object(app.runs.reader, "read", return_value=[]),
                          patch.object(app.documents, "selected_resume", return_value=b"fixture"),
                          patch.object(app, "open_session", return_value={"opened": 5}) as launch,
                          sync_playwright() as playwright):
                        browser = playwright.chromium.launch(headless=True, **chrome_options())
                        try:
                            page = browser.new_page()
                            page.goto(server.origin + "/?session=1")
                            expect(page.get_by_role("button", name="Open session window")).to_be_hidden()
                            page.get_by_role("button", name="Start Agent").click()
                            activity = page.locator("#agent-activity")
                            expect(activity).to_contain_text("1 of 4 board checks completed")
                            expect(activity).to_contain_text("0 postings read")
                            expect(activity).to_contain_text("Next check")
                            launch.assert_not_called()
                            page.get_by_role("button", name="Stop run").click()
                            expect(activity).to_contain_text("Stopped")
                            page.goto(server.origin)
                            with page.expect_response(lambda response: response.url.endswith("/api/agent/start")
                                                      and response.ok):
                                page.get_by_role("button", name="Start Agent").click()
                            expect(activity).to_contain_text("Running")
                            expect(activity).to_contain_text("1 of 4 board checks completed")
                            launch.assert_called_once_with(server.origin)
                        finally:
                            browser.close()
                finally:
                    app.runs.close()
                    server.shutdown()
                    server_thread.join()

    def test_dashboard_import_to_archive(self):
        data = ROOT / "data"
        data.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=data) as directory:
            store = Store(Path(directory) / "jobs.sqlite3", clock=lambda: NOW)
            with LocalServer(store, 0) as server:
                server.features = Features(store)
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.launch(headless=True, **chrome_options())
                        try:
                            self.exercise(browser, server.origin)
                        finally:
                            browser.close()
                finally:
                    server.shutdown()
                    thread.join()

    def exercise(self, browser, origin):
        context = browser.new_context(service_workers="block")
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
        page = context.new_page()
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)
        expect(page.get_by_text("No jobs to show")).to_be_visible()
        page.get_by_label("Demo mode").check()
        page.get_by_role("button", name="Discovery", exact=True).click()
        page.get_by_label("Country scope").select_option("United Kingdom")
        page.get_by_label("Role scope").select_option("Senior Frontend Engineer")
        page.get_by_role("button", name="Review run scope").click()
        page.get_by_role("button", name="Start dry run").click()
        page.get_by_role("button", name="Mark checked").click()
        expect(page.get_by_text("1 search tasks checked", exact=False)).to_be_visible()
        page.get_by_role("button", name="Pipeline", exact=True).click()
        page.get_by_role("button", name="+ Import job").click()
        form = page.locator("#import-dialog")
        form.get_by_label("Employer", exact=True).fill("Example Studio")
        form.get_by_label("Job title", exact=True).fill("Frontend Developer")
        form.get_by_label("Country", exact=True).fill("United Kingdom")
        form.get_by_label("Posted date", exact=True).fill("2026-12-01")
        form.get_by_label("Original URL").fill("https://example.com/jobs/123")
        form.get_by_label("Job description").fill(
            "We provide visa sponsorship. Build interfaces with JavaScript, HTML, and CSS.\n"
            "<script>throw new Error('untrusted text')</script>")
        form.get_by_label("I verified the employer and posting source").check()
        form.get_by_label("I verified any vacancy-specific sponsorship evidence").check()
        form.get_by_role("button", name="Import job", exact=True).click()
        dialog = page.locator("#detail-dialog")
        expect(dialog.get_by_role("heading", name="Frontend Developer")).to_be_visible()
        expect(dialog.get_by_text("Confirmed", exact=True)).to_be_visible()
        expect(dialog.locator("pre").filter(has_text="<script>")).to_be_visible()
        dialog.get_by_text("Prepare application documents", exact=True).click()
        dialog.get_by_role("button", name="Prepare package").click()
        dialog.get_by_text("Package 1", exact=False).first.click()
        dialog.get_by_role("button", name="View package").click()
        expect(dialog.get_by_role("button", name="Copy cover letter")).to_be_visible()
        expect(dialog.get_by_role("link", name="Download cover letter PDF")).to_have_count(0)
        dialog.get_by_text("Record manual application outcome").click()
        dialog.get_by_label("Confirmation, reference ID, or observed outcome").fill("Synthetic receipt A1")
        dialog.get_by_label("Materials used").select_option("1")
        dialog.get_by_label("Cover letter format used").select_option("text")
        dialog.get_by_label("I verified and recorded this outcome myself").check()
        dialog.get_by_role("button", name="Record outcome").click()
        dialog.get_by_text("Application archive").click()
        dialog.get_by_role("button", name="View recorded package and answers").click()
        expect(dialog.get_by_text("Synthetic receipt A1")).to_be_visible()
        expect(dialog.get_by_text("Kind regards,", exact=False)).to_be_visible()
        dialog.get_by_role("button", name="Close job details").click()
        page.get_by_role("button", name="Applications", exact=True).click()
        expect(page.get_by_role("button", name="Frontend Developer", exact=True)).to_be_visible()
        page.get_by_label("Demo mode").uncheck()
        expect(page.get_by_text("No jobs to show")).to_be_visible()
        self.assertFalse(errors)
