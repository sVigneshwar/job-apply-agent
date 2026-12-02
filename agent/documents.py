import html
import io
import json
import os
import re
from pathlib import Path

from .core import LOCAL, ROOT, Conflict, InputError, digest, json_text, norm
from .profile import profile_table, role_entries


TEMPLATE_VERSION = 5
PREVIEW_FILENAMES = {"baseline-preview": "baseline", "tailored-preview": "jd-tailored-example"}
CSS = """
@page { size: Letter; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { color: #182222; font: 12pt/1.4 Garamond, Georgia, serif;
       font-kerning: none; font-variant-ligatures: none; }
.sheet { width: 8.5in; height: 11in; padding: .65in .7in; overflow-wrap: anywhere; }
p { margin: 0 0 12pt; }
"""


def education_entry(fields):
    value = fields.get("education", "")
    years = re.search(r"\b\d{4}\s*[–—-]\s*\d{4}\b", value)
    if not years:
        raise InputError("Education dates need reconciliation.")
    fields = [part.strip() for part in value[:years.start()].strip(" ,").split(",")]
    if len(fields) != 5:
        raise InputError("The source education degree, institutions and location need reconciliation.")
    degree, university, college, city, country = fields
    return {"degree": degree, "university": university, "college": college,
            "location": f"{city}, {country}", "dates": years[0]}


def pdf_text(content, pages, label):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(content))
        text = [page.extract_text().strip() for page in reader.pages]
    except (OSError, ValueError, PdfReadError) as exc:
        raise InputError(f"The {label} PDF could not be read.") from exc
    if len(text) != pages or any(not page for page in text):
        raise InputError(f"The {label} PDF needs {pages} page(s) of selectable text.")
    return text


def document(content):
    return f'<!doctype html><html lang="en"><meta charset="utf-8"><style>{CSS}</style><body>{content}</body></html>'


def chrome_options():
    path = os.environ.get("JOB_AGENT_CHROME", "")
    if not path and os.name == "nt":
        path = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe")
    if path and Path(path).is_file():
        return {"executable_path": path}
    return {}


def render_pdf(markup, expected, pages=None, links=None):
    from playwright.sync_api import Error, sync_playwright
    from pypdf import PdfReader

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, **chrome_options())
            try:
                context = browser.new_context(offline=True, service_workers="block")
                page = context.new_page()
                page.emulate_media(media="print")
                page.set_viewport_size({"width": 816, "height": 1056})
                page.set_content(markup, wait_until="load")
                clipped = page.locator(".sheet").evaluate_all(
                    "documents => documents.some(doc => doc.scrollWidth > doc.clientWidth + 1 || "
                    "(doc.classList.contains('sheet') && doc.scrollHeight > doc.clientHeight + 1))"
                )
                file = page.pdf(prefer_css_page_size=True, print_background=True)
            finally:
                browser.close()
    except (OSError, Error) as exc:
        raise InputError("Chromium could not render the document. Check the local browser setup.") from exc
    reader = PdfReader(io.BytesIO(file))
    page_text = [page.extract_text() for page in reader.pages]
    extracted = norm(" ".join(page_text))
    if (clipped or not page_text or any(not value.strip() for value in page_text)
            or (pages is not None and len(page_text) != pages)
            or any(norm(value) not in extracted for value in expected if norm(value))):
        raise InputError("Document validation failed. Check page count, clipping, and selectable text.")
    actual = set()
    for page in reader.pages:
        for ref in page.get("/Annots", []):
            action = ref.get_object().get("/A", {})
            if action.get("/URI"):
                actual.add(str(action["/URI"]))
    if actual != set((links or {}).values()):
        raise InputError("The rendered document links differ from the approved link selection.")
    return file


def cover_letter(name, job, evaluation, facts):
    def list_text(values):
        if len(values) < 2:
            return "".join(values)
        return ", ".join(values[:-1]) + " and " + values[-1]

    skills = set(evaluation["matched_skills"])
    examples = []
    if skills & {"JavaScript", "HTML", "CSS", "Accessibility", "Responsive design", "Performance"}:
        frontend_tools = [tool for tool in ("JavaScript", "HTML", "CSS") if tool in skills]
        interface = []
        if "Accessibility" in skills:
            interface.append("accessibility")
        if "Responsive design" in skills:
            interface.append("responsive layouts")
        if "Performance" in skills:
            interface.append("web performance")
        using = f" using {list_text(frontend_tools)}" if frontend_tools else ""
        focus = f" with a focus on {list_text(interface)}" if interface else ""
        examples.append(f"I build and maintain frontend interfaces{using}{focus}. "
                        "I would bring that experience to implementing and checking changes across pages and screen sizes.")
    automation = skills & {"CMS", "Workflow automation", "Browser automation", "Playwright", "Python", "Claude Code", "Markdown"}
    tools = [tool for tool in ("Claude Code", "Python", "Playwright", "Markdown") if tool in automation]
    if automation:
        using = f" using {list_text(tools)}" if tools else ""
        description = (f"My experience includes AI-assisted CMS workflow automation{using}. "
                       "I would use that experience to make recurring content or browser tasks easier to repeat and review.")
        workflow_role = re.search(r"\b(?:automation|productivity|workflow)\b", norm(job["title"]))
        examples.insert(0 if workflow_role else len(examples), description)
    if "APIs" in skills:
        examples.append("My frontend work includes REST API integration. I can bring that experience to connecting interfaces "
                        "to the data and services they depend on.")
    if not examples:
        examples.append("My background is in frontend and web development. I would welcome a conversation about the "
                        "interfaces your team builds and how my experience maintaining web pages could support that work.")
    personal = ("In a personal project, I built a local job application assistant that collects listings from reviewed "
                "public sources and prepares materials for review.") if (
                    facts.get("personal_agent") and "Agentic workflows" in evaluation["skills"]) else ""
    availability = "I would be glad to discuss joining your team"
    if facts["needs_sponsor"](job["country"]):
        availability += " and would require work visa sponsorship. My start date would depend on immigration and relocation."
    else:
        availability += ". I would be happy to agree a suitable start date."
    notice = facts.get("notice")
    if type(notice) is int and notice >= 0:
        availability += f" My current notice period is {notice} day{'s' if notice != 1 else ''}."
    return "\n\n".join(filter(None, (
        "Dear Hiring Team,",
        f"I am interested in joining {job['employer']} in the {job['title']} role.",
        *examples[:2],
        personal,
        availability + " Thank you for considering my application.",
        f"Kind regards,\n{name}",
    )))


def letter_pdf(letter):
    blocks = "".join(f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in letter.split("\n\n"))
    return render_pdf(document(f'<section class="sheet">{blocks}</section>'), letter.splitlines(), 1)


class Documents:
    def __init__(self, store, profile):
        self.store = store
        self.profile = profile

    def status(self):
        resume = self.selected_resume()
        pdf_text(resume, 2, "master resume")
        markdown, _ = self.profile.inputs()
        fields = profile_table(markdown)
        facts = self.profile.facts(today=self.store.clock().astimezone(LOCAL).date())
        directory = self.profile.directory
        covers = [path for path in directory.glob("*.pdf") if "cover" in path.stem.casefold()]
        cover_pages = None
        if len(covers) == 1 and covers[0].is_file() and not covers[0].is_symlink() and covers[0].stat().st_size <= 15_000_000:
            pdf_text(covers[0].read_bytes(), 1, "master cover letter")
            cover_pages = 1
        return {"resume_pages": 2, "cover_pages": cover_pages, "headline_years": facts.get("headline_years"),
                "experience": facts.get("experience"), "roles": role_entries(fields), "education": education_entry(fields),
                "production": facts["production"], "knowledge": ["React", "TypeScript"]}

    def save_artifact(self, db, package_id, kind, content):
        return db.execute("INSERT INTO artifacts(package_id,kind,hash,bytes) VALUES(?,?,?,?)",
                          (package_id, kind, digest(content), content)).lastrowid

    def selected_resume(self):
        directory = self.profile.directory
        if (directory.is_symlink() or directory.is_junction()
                or directory.parent.is_symlink() or directory.parent.is_junction()):
            raise InputError("Keep the selected resume in the private profile folder.")
        candidates = [path for path in directory.glob("*.pdf") if "cover" not in path.stem.casefold()
                      and ("resume" in path.stem.casefold()
                           or ("senior" in path.stem.casefold() and "dev" in path.stem.casefold()))]
        if len(candidates) != 1:
            raise InputError("Keep exactly one master resume PDF in the private profile folder.")
        path = candidates[0]
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 15_000_000:
                raise InputError("The selected resume must be a regular local PDF.")
            content = path.read_bytes()
        except OSError as exc:
            raise InputError("The selected resume could not be read.") from exc
        if not content.startswith(b"%PDF-"):
            raise InputError("The selected resume is not a PDF.")
        return content

    def prepare_original(self, job_id, run_id, checksum):
        self.prepare(job_id, False, {}, run_id=run_id, checksum=checksum)

    def prepare(self, job_id, demo, data, *, run_id=None, checksum=None):
        with self.store.connection(write=run_id is None) as db:
            job = self.store.get_job(db, job_id, demo)
            if not run_id:
                self.store.evaluator.evaluate(db, job_id)
                job = self.store.get_job(db, job_id, demo)
            if run_id and not self.automatic_eligible(db, job):
                return
            evaluation = self.ensure_preparable(job)
            snapshot = db.execute("SELECT max(id) FROM snapshots WHERE job_id=?", (job_id,)).fetchone()[0]
        today = self.store.clock().astimezone(LOCAL).date()
        facts = self.profile.facts(demo, today=today)
        if not facts["available"]:
            raise InputError("Review the verified skills and confirmed answers in the private profile.")
        try:
            resume = self.selected_resume() if not demo else None
        except InputError:
            if not run_id:
                raise
            resume = None
        fingerprint = digest(resume) if resume is not None else "synthetic"
        if run_id and fingerprint != checksum:
            with self.store.connection(write=True) as db:
                self.active_run(db, run_id)
                self.store.flag(db, job_id, "RESUME_CHANGED", "The selected PDF changed during the run.",
                                action="Review the selected PDF and start a new run", origin="preparation")
                db.execute("UPDATE jobs SET status='FLAGGED' WHERE id=?", (job_id,))
            return
        name = pdf_text(resume, 2, "master resume")[0].splitlines()[0].strip() if resume is not None else "Example Candidate"
        letter = cover_letter(name, job, evaluation, facts)
        pdf = letter_pdf(letter) if data.get("letter_pdf") is True else None
        matched = ", ".join(evaluation["matched_skills"])
        reason = ("Vacancy sponsorship is confirmed. " if job["sponsorship"] == "CONFIRMED" else "")
        reason += f"Matched skills: {matched}." if matched else "Application materials prepared for review."
        content = {"resume_mode": "original" if resume is not None else "demo", "source_fingerprint": fingerprint,
                   "reason": reason, "cover_letter": letter}
        if run_id:
            content["run_id"] = run_id
        with self.store.connection(write=True) as db:
            current = self.store.get_job(db, job_id, demo)
            if run_id:
                self.active_run(db, run_id)
                if not self.automatic_eligible(db, current):
                    return
            self.ensure_preparable(current)
            if (snapshot != db.execute("SELECT max(id) FROM snapshots WHERE job_id=?", (job_id,)).fetchone()[0]
                    or job["evaluation"] != current["evaluation"]
                    or (not demo and digest(self.selected_resume()) != fingerprint)):
                raise Conflict("The job or master PDF changed during preparation. Prepare again.")
            previous = db.execute("SELECT id,snapshot_id,content FROM packages WHERE job_id=? AND mode='original' "
                                  "ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
            existing_id = None
            if previous and previous["snapshot_id"] == snapshot:
                previous_content = json.loads(previous["content"])
                has_pdf = db.execute("SELECT 1 FROM artifacts WHERE package_id=? AND kind='cover-letter'",
                                     (previous["id"],)).fetchone()
                if (previous_content.get("source_fingerprint") == fingerprint and previous_content.get("cover_letter") == letter
                        and (pdf is None or has_pdf)):
                    existing_id = previous["id"]
            if existing_id is None:
                package_id = db.execute(
                    "INSERT INTO packages(job_id,snapshot_id,created_at,mode,content,approved) VALUES(?,?,?,?,?,1)",
                    (job_id, snapshot, self.store.now(), "original", json_text(content)),
                ).lastrowid
                if resume is not None:
                    self.save_artifact(db, package_id, "resume", resume)
                if pdf is not None:
                    self.save_artifact(db, package_id, "cover-letter", pdf)
                status = "FLAGGED" if current["status"] == "FLAGGED" else "READY_FOR_REVIEW"
                db.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
                self.store.event(db, job_id, "PACKAGE_PREPARED", package_id=package_id, run_id=run_id)
            else:
                package_id = existing_id
        return self.package(job_id, demo, package_id)

    def active_run(self, db, run_id):
        if not db.execute("SELECT 1 FROM runs WHERE id=? AND status='RUNNING' AND deadline>?",
                          (run_id, self.store.now())).fetchone():
            raise Conflict("Run paused or stopped.")

    def automatic_eligible(self, db, job):
        return (job["status"] in {"MATCHED", "READY_FOR_REVIEW", "PREPARING"}
                and job["sponsorship"] == "CONFIRMED" and not job["closed"]
                and job["score"] >= self.store.preferences["review_threshold"]
                and not json.loads(job["evaluation"])["hard_exclusions"]
                and not db.execute("SELECT 1 FROM flags WHERE job_id=? AND acknowledged=0",
                                   (job["id"],)).fetchone())

    def ensure_preparable(self, job):
        evaluation = json.loads(job["evaluation"]) if job["evaluation"] else None
        if (not evaluation or evaluation["hard_exclusions"] or job["status"] not in {
                "MATCHED", "FLAGGED", "PREPARING", "READY_FOR_REVIEW"}):
            raise Conflict("Review the job and its eligibility before preparing materials.")
        return evaluation

    def package(self, job_id, demo, package_id=None):
        with self.store.connection() as db:
            self.store.get_job(db, job_id, demo)
            package = (db.execute("SELECT * FROM packages WHERE job_id=? AND id=?", (job_id, package_id)).fetchone()
                       if package_id else db.execute("SELECT * FROM packages WHERE job_id=? ORDER BY id DESC",
                                                     (job_id,)).fetchone())
            if not package:
                raise LookupError
            artifacts = [dict(row) for row in db.execute(
                "SELECT id,kind,hash FROM artifacts WHERE package_id=?", (package["id"],))]
        return dict(package) | {"content": json.loads(package["content"]), "artifacts": artifacts}

    def artifact(self, artifact_id, demo, *, download=False):
        with self.store.connection() as db:
            row = db.execute("""
                SELECT a.* FROM artifacts a LEFT JOIN packages p ON p.id=a.package_id
                LEFT JOIN jobs j ON j.id=p.job_id
                WHERE a.id=? AND (j.demo=? OR (a.package_id IS NULL AND ?=0))
                """, (artifact_id, int(demo), int(demo))).fetchone()
            if not row or digest(row["bytes"]) != row["hash"]:
                raise LookupError
            kind = row["kind"]
            if not download:
                return kind, row["bytes"]
            filename = f"{kind}.pdf"
            if row["package_id"] is None and kind in PREVIEW_FILENAMES:
                saved = db.execute("SELECT data FROM profile_approval WHERE id=1").fetchone()
                approval = json.loads(saved["data"]) if saved else {}
                version = approval.get("template_version")
                if type(version) is int and approval.get("artifacts", {}).get(kind) == artifact_id:
                    filename = f"{PREVIEW_FILENAMES[kind]}-v{version}.pdf"
            return filename, row["bytes"]
