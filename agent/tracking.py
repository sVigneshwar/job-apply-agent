import json

from .core import Conflict, InputError, digest, job_date, json_text, text_field
from .documents import read_source


class Tracking:
    def __init__(self, store, profile, documents):
        self.store = store
        self.profile = profile
        self.documents = documents

    def handoff(self, job_id, demo, data):
        if data.get("rechecked") is not True:
            raise InputError("Verify the current job status and employer destination before handoff.")
        package_id = self.store._integer(data.get("package_id"), 1, 2**63 - 1)
        with self.store.connection(write=True) as db:
            job = self.store.get_job(db, job_id, demo)
            evaluation = self.documents.ensure_preparable(job)
            package = db.execute("SELECT * FROM packages WHERE job_id=? AND id=?", (job_id, package_id)).fetchone()
            approval = self.documents.approval(db)
            if not package or package["snapshot_id"] != db.execute(
                    "SELECT max(id) FROM snapshots WHERE job_id=?", (job_id,)).fetchone()[0]:
                raise Conflict("Prepare materials for the current snapshot before handoff.")
            if job["closed"] or evaluation["hard_exclusions"]:
                raise Conflict("Resolve eligibility or availability before handoff.")
            verified_destination = db.execute("SELECT 1 FROM snapshots WHERE job_id=? AND url=? "
                                              "AND json_extract(payload,'$.employer_verified')=1", (job_id, job["url"])).fetchone()
            if not demo and (not package["approved"] or not verified_destination or not job["url"]):
                raise Conflict("Review the employer URL and approve the current resume before handoff.")
            if not demo:
                if package["mode"] == "original":
                    fingerprint = digest(self.documents.selected_resume())
                else:
                    fingerprint = read_source(self.profile)["fingerprint"]
                    if not approval.get("approved") or fingerprint != approval.get("fingerprint"):
                        raise Conflict("Approve the current profile or regenerate the package.")
                if fingerprint != json.loads(package["content"])["source_fingerprint"]:
                    raise Conflict("Approve the current profile or regenerate the package.")
            if db.execute("SELECT 1 FROM applications WHERE job_id=?", (job_id,)).fetchone():
                raise Conflict("An application record already exists. Review its outcome.")
            if db.execute("SELECT 1 FROM flags WHERE job_id=? AND origin='identity'", (job_id,)).fetchone():
                raise Conflict("Review the potential duplicate before handoff.")
            db.execute("UPDATE jobs SET checked_at=? WHERE id=?", (self.store.now(), job_id))
            self.store.event(db, job_id, "MANUAL_HANDOFF_REVIEWED", package_id=package_id)
        return {"url": job["url"], "demo": demo}

    def application(self, job_id, demo, data):
        action = text_field(data, "action", 30, required=True)
        with self.store.connection(write=True) as db:
            job = self.store.get_job(db, job_id, demo)
            recorded = db.execute("SELECT * FROM applications WHERE job_id=?", (job_id,)).fetchone()
            if action in {"submitted", "unconfirmed", "failed"}:
                return self.record(db, job, recorded, action, data)
            if action == "note":
                note = text_field(data, "note", 6000, exact=True)
                db.execute("UPDATE jobs SET notes=? WHERE id=?", (note, job_id))
                self.store.event(db, job_id, "NOTES_UPDATED")
            elif action in {"interview", "rejected"} and recorded and job["applied_at"]:
                value = job_date(text_field(data, "date", 60)) if action == "interview" else None
                db.execute("UPDATE jobs SET status=?,interview_at=COALESCE(?,interview_at) WHERE id=?",
                           (action.upper(), value, job_id))
                self.store.event(db, job_id, action.upper(), scheduled_at=value)
            else:
                raise Conflict("Confirm the application outcome before adding an interview or rejection.")
        return {"saved": True}

    def record(self, db, job, recorded, action, data):
        if job["applied_at"] or (recorded and action != "submitted"):
            raise Conflict("The outcome is already recorded. Verify the existing application.")
        if data.get("confirmed") is not True:
            raise InputError("Confirm that you recorded the outcome yourself.")
        job_id = job["id"]
        evidence = text_field(data, "evidence", 4000, required=True)
        channel = text_field(data, "channel", 100) or "Manual"
        applied = (job_date(text_field(data, "date", 60)) or self.store.now()) if action == "submitted" else None
        if applied and applied > self.store.now():
            raise InputError("An application confirmation date cannot be in the future.")
        archive = self.archived_payload(db, job, data, recorded)
        status = {"submitted": "SUBMITTED", "unconfirmed": "SUBMISSION_UNKNOWN", "failed": "FAILED"}[action]
        if not archive.get("reason"):
            archive["reason"] = "Manual application confirmed" if action == "submitted" else "Manual application outcome recorded"
        db.execute("""
            INSERT INTO applications(job_id,package_id,evidence,recorded_at,payload,outcome) VALUES(?,?,?,?,?,?)
            ON CONFLICT(job_id) DO UPDATE SET evidence=excluded.evidence,recorded_at=excluded.recorded_at,
            payload=excluded.payload,outcome=excluded.outcome,package_id=excluded.package_id
            """, (job_id, archive["package_id"], evidence, self.store.now(), json_text(archive), status))
        db.execute("UPDATE jobs SET status=?,applied_at=?,channel=? WHERE id=?", (status, applied, channel, job_id))
        self.store.event(db, job_id, status, package_id=archive["package_id"], url=job["url"], reason=archive["reason"])
        return {"saved": True}

    def archived_payload(self, db, job, data, recorded):
        if recorded:
            return json.loads(recorded["payload"])
        package_id = data.get("package_id")
        package = None
        if package_id:
            package_id = self.store._integer(package_id, 1, 2**63 - 1)
            package = db.execute("SELECT * FROM packages WHERE id=? AND job_id=?", (package_id, job["id"])).fetchone()
            if not package:
                raise InputError("Choose an application package belonging to this job.")
        elif data.get("external_package") is not True:
            raise InputError("Choose the package you used, or mark that the materials were prepared externally.")
        format_ = data.get("letter_format", "none")
        if format_ not in {"none", "text", "attachment"}:
            raise InputError("Choose the cover letter format that you used.")
        artifacts = []
        cover_text = None
        content = json.loads(package["content"]) if package else {}
        if package:
            artifacts = [dict(row) for row in db.execute(
                "SELECT id,kind,hash FROM artifacts WHERE package_id=?", (package_id,))
                         if row["kind"] == "resume" or format_ == "attachment"]
            if format_ == "attachment" and not any(row["kind"] == "cover-letter" for row in artifacts):
                raise InputError("That package has no cover letter attachment.")
            if format_ == "text":
                cover_text = (text_field(data, "cover_letter_used", 6000, exact=True)
                              or content.get("cover_letter"))
                if not cover_text:
                    raise InputError("Enter the cover letter text used for this application.")
        elif format_ == "text":
            cover_text = text_field(data, "cover_letter_used", 6000, required=True, exact=True)
        answers = data.get("screening", [])
        if not isinstance(answers, list) or len(answers) > 20:
            raise InputError("Choose known screening answers for the archive.")
        responses = []
        for answer in answers:
            answer_id = self.store._integer(answer, 1, 2**63 - 1)
            revision = db.execute("SELECT content,hash FROM screening_revisions WHERE id=? AND job_id=?",
                                  (answer_id, job["id"])).fetchone()
            if not revision or digest(revision["content"]) != revision["hash"]:
                raise InputError("Choose a verified screening answer from this job.")
            responses.append(json.loads(revision["content"]))
        if len({row["field"] for row in responses}) != len(responses):
            raise InputError("Archive each screening question type once.")
        return {"package_id": package_id, "letter_format": format_, "cover_letter": cover_text,
                "reason": content.get("reason", ""),
                "artifacts": artifacts, "answers": responses, "externally_prepared": not bool(package)}

    def summary(self, job_id, demo):
        with self.store.connection() as db:
            self.store.get_job(db, job_id, demo)
            record = db.execute("SELECT payload FROM applications WHERE job_id=?", (job_id,)).fetchone()
            if not record:
                raise LookupError
            archive = json.loads(record["payload"])
            archive["answers"] = [{"label": row["label"], "value": (
                "Compensation disclosed" if row["field"].startswith("current_") or row["field"] == "expected"
                else row["value"]
            )} for row in archive["answers"]]
            return archive

    def delete(self, job_id, demo, data):
        if data.get("confirmed") is not True:
            raise InputError("Confirm permanent local record deletion.")
        with self.store.connection(write=True) as db:
            self.store.get_job(db, job_id, demo)
            db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        return {"deleted": True}
