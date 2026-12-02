import html
import re
import subprocess
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .core import Conflict, InputError, web_url
from .documents import chrome_options


SCENARIOS = {
    "open": (200, "Application preview"),
    "login": (200, "Sign in to continue"),
    "otp": (200, "Enter verification code"),
    "payment": (200, "Payment required to apply"),
    "closed": (410, "This job is closed"),
    "challenge": (200, "Complete the CAPTCHA"),
    "denied": (403, "Access denied"),
    "limited": (429, "Rate limit reached"),
    "redirect": (302, "Redirecting"),
}
SAFETY = {
    "PAYMENT_REQUEST": r"\b(?:payment required|card number|pay to apply|application fee)\b",
    "CAPTCHA_OR_OTP": r"\b(?:captcha|verification code|one.time password|otp)\b",
    "LOGIN_REQUIRED": r"\b(?:sign in to continue|login required|session expired)\b",
    "JOB_CLOSED": r"\b(?:job is closed|position has been filled|no longer accepting)\b",
    "CONSENT_REQUIRED": r"\b(?:legal declaration|accept the terms|i certify|required consent)\b",
    "SENSITIVE_DOCUMENT_REQUEST": r"\b(?:upload (?:your )?(?:passport|identity|payslip)|bank account number)\b",
}


def browser_directory(data_path, name):
    path = Path(data_path) / name
    if path.is_symlink() or path.is_junction():
        raise InputError("Use a dedicated project browser profile.")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def open_manual_sites(data_path, providers):
    urls = [web_url(provider["home"]) for provider in providers if provider.get("home") and not provider.get("assist")]
    executable = chrome_options().get("executable_path")
    if not executable:
        raise InputError("Manual sign-in requires an installed Chrome executable.")
    directory = browser_directory(data_path, "manual-browser-profile")
    try:
        subprocess.Popen([executable, f"--user-data-dir={directory}", "--no-first-run", "--disable-sync",
                          "--new-window", *urls], cwd=data_path, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise InputError("Chrome could not open the sign-in window.") from exc
    return {"opened": len(urls)}


class RunChrome:
    def __init__(self, data_path):
        self.data_path = data_path
        self.run_id = None
        self.state = "idle"
        self.lock = threading.Lock()
        self.stop_signal = threading.Event()

    def start(self, run_id, origin, attached):
        with self.lock:
            previous_stop = self.stop_signal
            previous_stop.set()
            stop = threading.Event()
            self.stop_signal = stop
            self.run_id = run_id
            self.state = "opening"
        threading.Thread(target=self._open, args=(run_id, origin, attached, stop), daemon=True).start()

    def _state(self, run_id, state):
        with self.lock:
            if self.run_id == run_id:
                self.state = state

    def _open(self, run_id, origin, attached, stop):
        from playwright.sync_api import sync_playwright

        state = "closed"
        try:
            if stop.is_set() or not attached():
                return
            directory = browser_directory(self.data_path, "browser-profile")
            with tempfile.TemporaryDirectory(dir=directory, prefix="agent-") as profile, sync_playwright() as pw:
                context = pw.chromium.launch_persistent_context(
                    profile, headless=False, service_workers="block", **chrome_options()
                )
                try:
                    context.route("**/*", lambda route: route.continue_()
                                  if route.request.url.startswith(origin + "/") else route.abort())
                    page = context.pages[0] if context.pages else context.new_page()
                    page.goto(origin + "/", wait_until="domcontentloaded", timeout=8000)
                    self._state(run_id, "open")
                    while not stop.is_set() and attached() and not page.is_closed():
                        page.wait_for_timeout(350)
                finally:
                    context.close()
        except Exception:
            state = "failed" if not stop.is_set() else "closed"
        finally:
            self._state(run_id, state)

    def status(self, run_id):
        with self.lock:
            return self.state if run_id == self.run_id else "idle"

    def stop(self):
        with self.lock:
            self.stop_signal.set()


def portal(scenario):
    if scenario not in SCENARIOS:
        raise LookupError
    status, heading = SCENARIOS[scenario]
    body = (
        '<form method="post" action="/mock/submit"><label>Cover letter<textarea name="cover-letter" rows="9" '
        'cols="70"></textarea></label><button type="button" disabled>Submit disabled</button></form>'
        if scenario == "open" else ""
    )
    markup = ('<!doctype html><html lang="en"><meta charset="utf-8"><title>Synthetic application portal</title>'
              f'<h1>{html.escape(heading)}</h1><p>Synthetic portal for testing browser assistance.</p>{body}</html>')
    return status, markup.encode()


def configure_browser(context, destination):
    target = urlsplit(destination)

    def route_request(route):
        request = route.request
        current = urlsplit(request.url)
        # Prevent navigation to other paths, third-party requests, and all form submissions.
        if (request.method not in {"GET", "HEAD"} or current.scheme != target.scheme
                or current.netloc != target.netloc or current.path != target.path
                or current.query != target.query):
            route.abort()
            return
        response = route.fetch(max_redirects=0, timeout=8000)
        if 300 <= response.status < 400:
            route.fulfill(status=412, body="Redirect blocked")
        else:
            route.fulfill(response=response)

    context.route("**/*", route_request)
    context.route_web_socket("**/*", lambda route: route.close())


def inspect_and_fill(page, destination, cover_letter):
    from playwright.sync_api import Error

    try:
        response = page.goto(destination, timeout=8000, wait_until="domcontentloaded")
        if not response or page.url != destination:
            return "SITE_REDIRECT_BLOCKED"
        if response.status == 412:
            return "SITE_REDIRECT_BLOCKED"
        if response.status in {403, 429}:
            return "SITE_ACCESS_DENIED"
        if response.status in {404, 410}:
            return "JOB_CLOSED"
        body = page.locator("body").inner_text(timeout=3000)
        for reason, pattern in SAFETY.items():
            if re.search(pattern, body, re.I):
                return reason
        field = page.get_by_role("textbox", name="Cover letter", exact=True)
        if field.count() != 1 or not field.is_visible() or not field.is_editable():
            return "FORM_QUESTION_UNKNOWN"
        page.context.set_offline(True)
        field.fill(cover_letter, timeout=3000)
        return "PREVIEW_FILLED"
    except Error:
        return "BROWSER_NAVIGATION_STOPPED"


class BrowserSessions:
    def __init__(self, store, documents, directory=None):
        self.store = store
        self.documents = documents
        self.directory = Path(directory) if directory else store.path.parent / "browser-profile"
        self.lock = threading.Lock()
        self.active = None
        self.stop_signal = None

    def start(self, job_id, demo, origin):
        if not demo:
            raise InputError("Browser form assistance requires documented permission for a specific external portal.")
        package = self.documents.package(job_id, True)
        with self.lock:
            if self.active and self.active["state"] in {"OPENING", "PREVIEW_FILLED"}:
                raise Conflict("Close the existing assistant window first.")
            self.active = {"job_id": job_id, "state": "OPENING"}
            self.stop_signal = threading.Event()
            destination = origin + "/mock/application?" + urlencode({"scenario": "open"})
            threading.Thread(target=self.run, args=(destination, package["content"]["cover_letter"], self.active,
                                                    self.stop_signal), daemon=True).start()
            return dict(self.active)

    def status(self, demo):
        with self.lock:
            return dict(self.active) if demo and self.active else {}

    def stop(self):
        with self.lock:
            if self.stop_signal:
                self.stop_signal.set()

    def run(self, destination, letter, session, stop_signal):
        from playwright.sync_api import sync_playwright

        state = "BROWSER_CRASH"
        try:
            if self.directory.is_symlink() or self.directory.resolve().parent != self.store.path.parent.resolve():
                raise InputError("Use a dedicated local browser profile.")
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.TemporaryDirectory(dir=self.directory) as profile, sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    profile, headless=False, service_workers="block", **chrome_options()
                )
                try:
                    configure_browser(context, destination)
                    page = context.pages[0] if context.pages else context.new_page()
                    state = inspect_and_fill(page, destination, letter)
                    with self.lock:
                        session["state"] = state
                    if state == "PREVIEW_FILLED":
                        while not page.is_closed() and not stop_signal.is_set():
                            page.wait_for_timeout(200)
                        state = "CLOSED"
                finally:
                    context.close()
        except Exception:
            state = "BROWSER_CRASH" if state in {"OPENING", "PREVIEW_FILLED"} else state
        finally:
            with self.lock:
                session["state"] = state
