import re
from email import policy
from email.parser import Parser

from .answers import FIELDS, resolve_answer
from .browser import BrowserSessions, RunChrome, open_manual_sites, portal
from .core import LOCAL, InputError, digest, json_text, text_field
from .documents import Documents
from .discovery import Runs
from .evaluation import Evaluator
from .profile import Profile
from .tracking import Tracking


class Features:
    def __init__(self, store, profile=None):
        self.store = store
        self.profile = profile or Profile()
        self.documents = Documents(store, self.profile)
        store.evaluator = Evaluator(store, self.profile)
        self.runs = Runs(store, prepare=self.documents.prepare_original)
        self.tracking = Tracking(store, self.profile, self.documents)
        self.browser = BrowserSessions(store, self.documents)
        self.run_chrome = RunChrome(store.path.parent)

    def route(self, request, path, job_match, demo, mutation, query):
        if not mutation and path == "/mock/application":
            status, contents = portal(query.get("scenario", "open"))
            request.response(status, contents, "text/html; charset=utf-8",
                             location="/mock/blocked" if status == 302 else None)
            return
        if path == "/api/runs":
            result = self.runs.start(demo, request.payload()) if mutation else self.runs.get(demo)
        elif path == "/api/runs/status" and not mutation:
            result = self.runs.current()
            result["browser"] = self.run_chrome.status(result["active_id"])
        elif path == "/api/agent/scope" and not mutation and not demo:
            scope = self.runs.agent_scope()
            result = {"boards": [{key: board[key] for key in ("id", "employer", "country")} for board in scope["boards"]],
                      "minutes": scope["minutes"], "submission_cap": scope["submission_cap"]}
        elif path == "/api/agent/start" and mutation and not demo:
            result = self.runs.start(False, request.payload(), resume_hash=digest(self.documents.selected_resume()))
            run_id = result["id"]
            self.run_chrome.start(run_id, request.server.origin,
                                  lambda: self.runs.current()["active_id"] == run_id)
        elif path == "/api/manual-sign-in" and mutation and not demo:
            result = open_manual_sites(self.store.path.parent, self.store.providers.values())
        elif path == "/api/emergency-stop" and mutation:
            active = self.runs.current()
            if active["active_id"]:
                self.runs.action(active["demo"], {"id": active["active_id"], "action": "stop"})
            self.browser.stop()
            self.run_chrome.stop()
            result = {"stopped": True}
        elif mutation and path == "/api/runs/plan":
            result = self.runs.scope(request.payload())
            if demo and result["boards"]:
                raise InputError("Demo runs use local data only.")
        elif mutation and path == "/api/runs/action":
            data = request.payload()
            result = self.runs.action(demo, data)
            if data.get("action") == "stop" and demo:
                self.browser.stop()
            elif data.get("action") == "stop":
                self.run_chrome.stop()
        elif path == "/api/browser":
            if mutation and demo:
                self.browser.stop()
            result = self.browser.status(demo)
        elif mutation and path == "/api/alert":
            alert = text_field(request.payload(), "message", 500_000, required=True, exact=True)
            message = Parser(policy=policy.default).parsestr(alert)
            body = message.get_body(preferencelist=("plain",))
            plain = body.get_content() if body and body.get_content_type() == "text/plain" else ""
            if not plain.strip() or len(plain) > 150_000:
                raise InputError("Choose an alert with a plain-text body of supported size.")
            result = {"text": plain, "subject": str(message.get("Subject", ""))[:300]}
        elif not demo and path == "/api/profile" and not mutation:
            result = self.documents.status()
        elif not demo and path == "/api/profile/preview" and mutation:
            result = self.documents.preview(request.payload())
        elif not demo and path == "/api/profile/approve" and mutation:
            result = self.documents.approve(request.payload())
        elif not mutation and path == "/api/screening-fields":
            result = FIELDS
        elif not mutation and (artifact := re.fullmatch(r"/api/artifacts/([1-9]\d{0,17})", path)):
            filename, contents = self.documents.artifact(int(artifact[1]), demo, download=True)
            request.response(200, contents, "application/pdf", filename)
            return
        elif mutation and path == "/api/jobs/review" and not job_match:
            result = self.bulk_review(demo, request.payload())
        elif mutation and path == "/api/sponsor-register" and not demo:
            result = self.store.evaluator.import_register(request.payload(large=True))
        elif mutation and job_match and job_match[2] == "evidence":
            result = self.store.evaluator.add_evidence(int(job_match[1]), demo, request.payload())
        elif mutation and job_match and job_match[2] == "review":
            result = self.review(int(job_match[1]), demo, request.payload())
        elif job_match and job_match[2] == "package":
            job_id = int(job_match[1])
            if mutation:
                result = self.documents.prepare(job_id, demo, request.payload())
            else:
                package_id = self.store._integer(query["id"], 1, 2**63 - 1) if query.get("id") else None
                result = self.documents.package(job_id, demo, package_id)
        elif mutation and job_match and job_match[2] == "screening":
            result = self.screening(int(job_match[1]), demo, request.payload())
        elif mutation and job_match and job_match[2] == "handoff":
            result = self.tracking.handoff(int(job_match[1]), demo, request.payload())
        elif job_match and job_match[2] == "application":
            job_id = int(job_match[1])
            result = (self.tracking.application(job_id, demo, request.payload()) if mutation else
                      self.tracking.summary(job_id, demo))
        elif mutation and job_match and job_match[2] == "delete":
            result = self.tracking.delete(int(job_match[1]), demo, request.payload())
        elif mutation and job_match and job_match[2] == "assist":
            result = self.browser.start(int(job_match[1]), demo, request.server.origin)
        else:
            raise LookupError
        request.json(200, result)

    def review(self, job_id, demo, info):
        action = text_field(info, "action", 30, required=True)
        with self.store.connection(write=True) as db:
            job = self.store.get_job(db, job_id, demo)
            if action == "reevaluate":
                self.store.evaluator.evaluate(db, job_id)
            elif action == "acknowledge":
                flag_id = self.store._integer(info.get("id"), 1, 2**63 - 1)
                if not db.execute("UPDATE flags SET acknowledged=1 WHERE id=? AND job_id=?",
                                  (flag_id, job_id)).rowcount:
                    raise LookupError
                self.store.event(db, job_id, "FLAG_ACKNOWLEDGED")
            elif action == "skip" and job["status"] in {"MATCHED", "FLAGGED", "SKIPPED", "DISCOVERED", "READY_FOR_REVIEW"}:
                db.execute("UPDATE jobs SET status='SKIPPED' WHERE id=?", (job_id,))
                db.execute("UPDATE flags SET acknowledged=1 WHERE job_id=?", (job_id,))
                self.store.event(db, job_id, "OWNER_SKIPPED")
            elif action == "resolve-duplicate" and info.get("verified_distinct") is True:
                if not db.execute("UPDATE flags SET origin='resolved',acknowledged=1 WHERE job_id=? AND origin='identity'",
                                  (job_id,)).rowcount:
                    raise LookupError
                self.store.event(db, job_id, "IDENTITY_VERIFIED_DISTINCT")
                self.store.evaluator.evaluate(db, job_id)
            else:
                raise InputError("This review action is unavailable.")
        return {"saved": True}

    def bulk_review(self, demo, info):
        ids = info.get("ids")
        action = info.get("action")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 25 or action not in {"acknowledge", "skip"}:
            raise InputError("Select up to 25 jobs to acknowledge or skip.")
        selected = set(self.store._integer(value, 1, 2**63 - 1) for value in ids)
        count = 0
        with self.store.connection(write=True) as db:
            for job_id in sorted(selected):
                job = self.store.get_job(db, job_id, demo)
                if action == "skip" and job["status"] not in {"MATCHED", "FLAGGED", "SKIPPED", "DISCOVERED", "READY_FOR_REVIEW"}:
                    continue
                db.execute("UPDATE flags SET acknowledged=1 WHERE job_id=?", (job_id,))
                if action == "skip":
                    db.execute("UPDATE jobs SET status='SKIPPED' WHERE id=?", (job_id,))
                self.store.event(db, job_id, "OWNER_SKIPPED" if action == "skip" else "FLAGS_ACKNOWLEDGED")
                count += 1
        return {"changed": count}

    def screening(self, job_id, demo, data):
        with self.store.connection(write=True) as db:
            job = self.store.get_job(db, job_id, demo)
            answer = resolve_answer(self.profile, job, data, self.store.clock().astimezone(LOCAL).date())
            if answer["flag"] and not demo:
                self.store.flag(db, job_id, answer["flag"], answer["explanation"],
                                action="Review the screening question", origin="screening")
            elif not demo and answer["value"] is not None:
                resolved = {
                    "expected": ("EXPECTED_SALARY_UNCERTAIN",),
                    "current_ctc": ("COMPENSATION_DISCLOSURE_REVIEW",),
                    "current_variable": ("COMPENSATION_DISCLOSURE_REVIEW",),
                }.get(answer["field"], ())
                for code in resolved:
                    db.execute("DELETE FROM flags WHERE job_id=? AND origin='screening' AND code=?", (job_id, code))
                content = json_text(answer)
                checksum = digest(content)
                db.execute("INSERT OR IGNORE INTO screening_revisions(job_id,captured_at,content,hash) VALUES(?,?,?,?)",
                           (job_id, self.store.now(), content, checksum))
                revision = db.execute("SELECT id FROM screening_revisions WHERE job_id=? AND hash=?",
                                      (job_id, checksum)).fetchone()
                answer["revision"] = revision["id"]
            return answer
