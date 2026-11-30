import html
import io
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .core import ROOT, Conflict, InputError, digest, json_text, norm


TEMPLATE_VERSION = 2
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DATE = r"\d{1,2}\s+[A-Za-z]+\s+\d{4}"
DATE_RANGE = rf"{DATE}\s*[–—-]\s*{DATE}"
RULES = (
    "Use the official employment designations and preserve dates and education.",
    "Treat React and TypeScript as knowledge and practice. Omit Next.js and unverified skills or metrics.",
    "Exclude internal work details, old personal project links, and contact data beyond the resume header.",
    "Verify selected professional links and compare the baseline and tailoring samples in the rendered layout.",
)
CSS = """
@page { size: Letter; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { color: #182222; font: 11pt/1.22 Garamond, Georgia, serif;
       font-kerning: none; font-variant-ligatures: none; }
.sheet { width: 8.5in; height: 11in; padding: .276in .276in .197in; overflow-wrap: anywhere; break-after: page; }
.sheet:last-child { break-after: auto; }
h1 { font-size: 22pt; margin: 0 0 4pt; }
h2 { font-size: 14pt; margin: 14pt 0 5pt; padding-bottom: 2pt; border-bottom: 1px solid #626b6b; }
h3 { font-size: 12pt; margin: 9pt 0 2pt; }
p { margin: 0 0 5pt; }
.intro { font-size: 14pt; }
.contact { font-size: 10pt; }
a { color: #182222; }
.letter { padding: .394in; font-size: 12pt; line-height: 1.35; }
.letter p { margin-bottom: 9pt; }
"""


def document_paragraphs(path):
    with ZipFile(path) as archive:
        body = ET.fromstring(archive.read("word/document.xml"))
        relationships = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
    paragraphs = ["".join(node.text or "" for node in paragraph.findall(".//w:t", NS)).strip()
                  for paragraph in body.findall("./w:body/w:p", NS)]
    links = {}
    for relation in relationships.findall(f"{REL}Relationship"):
        if not relation.get("Type", "").endswith("/hyperlink"):
            continue
        url = relation.get("Target", "")
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.username or parts.password or parts.query or parts.fragment:
            continue
        if parts.hostname in {"linkedin.com", "www.linkedin.com"} and re.fullmatch(r"/in/[\w%-]+/?", parts.path):
            links["LinkedIn"] = url
        elif parts.hostname in {"github.com", "www.github.com"} and re.fullmatch(r"/[\w-]+/?", parts.path):
            links["GitHub"] = url
    return [line for line in paragraphs if line], links


def profile_table(markdown):
    return {norm(match[1]): match[2].strip().replace("**", "")
            for match in re.finditer(r"(?m)^\|\s*([^|]+?)\s*\|\s*([^|\n]+?)\s*\|\s*$", markdown)}


def role_entries(fields):
    current = re.match(rf"(.+?),\s*official role\s+(.+?),\s*(?:\w+\s+)?({DATE})\b",
                       fields.get("current employer", ""), re.I)
    former = re.match(rf"(.+?),\s*{DATE_RANGE}\s*;\s*(.*)", fields.get("previous employer", ""), re.I)
    if not current or not former:
        raise InputError("The source profile needs an unambiguous employer, official role and employment dates.")
    previous_roles = re.sub(r"^.*?(?:\s[-–—:]\s|:\s)", "", former[2], count=1)
    roles = re.findall(rf"(?:^|,\s*)([^(),;]+?)\s*\(({DATE_RANGE})\)", previous_roles, re.I)
    if not roles:
        raise InputError("Previous official roles and dates need reconciliation.")
    return [{"employer": current[1], "title": current[2], "dates": f"{current[3]} – Present"}] + [
        {"employer": former[1], "title": title.strip(), "dates": dates} for title, dates in reversed(roles)
    ]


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


def read_source(profile):
    from pypdf import PdfReader

    markdown, _ = profile.inputs()
    files = [path for path in profile.directory.iterdir() if path.is_file() and path.suffix.casefold() in {".pdf", ".docx"}]
    found = {}
    for path in files:
        if path.is_symlink() or path.resolve().parent != profile.directory.resolve() or path.stat().st_size > 15_000_000:
            raise InputError("A master document is outside the approved profile directory or too large.")
        key = ("cover" if "cover" in path.stem.casefold() else "resume", path.suffix.casefold())
        if key in found:
            raise InputError("Keep one DOCX and one PDF master for each document in the profile directory.")
        found[key] = path
    if set(found) != {(kind, ext) for kind in ("resume", "cover") for ext in (".pdf", ".docx")}:
        raise InputError("A DOCX or PDF master is missing from the local profile.")
    profile_facts = profile.facts()
    fields = profile_table(markdown)
    try:
        resume, links = document_paragraphs(found["resume", ".docx"])
        cover, _ = document_paragraphs(found["cover", ".docx"])
        pdfs = {}
        for kind in ("resume", "cover"):
            pdf = PdfReader(found[kind, ".pdf"])
            pdfs[kind] = {"pages": len(pdf.pages), "selectable": all(page.extract_text().strip() for page in pdf.pages)}
        contact = next(line for line in resume[:5] if "@" in line and "|" in line)
        contact = " · ".join(part.strip() for part in contact.split("|")[:2])
        name = resume[0]
        roles = role_entries(fields)
        education = education_entry(fields)
    except (OSError, ValueError, StopIteration, IndexError, KeyError, ET.ParseError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError("The source documents could not be reconciled. Review the original files.") from exc
    if not name or not profile_facts["production"] or not pdfs["resume"]["selectable"] or not pdfs["cover"]["selectable"]:
        raise InputError("The resume or cover letter sources lack selectable text or verified content.")
    languages_match = re.search(r"(?i)\bLanguages\s+([^.;\n]+?\([^)]+\)(?:,\s*[^.;\n]+?\([^)]+\))*)\.", markdown)
    languages = languages_match[1].strip() if languages_match else ""
    fingerprint = digest(json_text({
        "profile": digest(markdown), "masters": sorted(digest(path.read_bytes()) for path in found.values()),
        "template": TEMPLATE_VERSION,
    }))
    years = profile_facts["years"]
    experience = f" with {years}+ years of frontend and web experience" if years is not None else ""
    return {"fingerprint": fingerprint, "name": name, "contact": contact, "location": fields.get("location", ""),
            "summary": f"Frontend developer{experience}.", "headline": "Senior Frontend Engineer",
            "production": profile_facts["production"], "knowledge": ["React", "TypeScript"],
            "roles": roles, "education": education, "languages": languages, "possible_links": links,
            "master_checks": pdfs | {"docx_resume_paragraphs": len(resume), "docx_cover_paragraphs": len(cover)}}


def selected_links(source, keys):
    if not isinstance(keys, list) or len(keys) > 2 or any(
        not isinstance(key, str) or key not in source["possible_links"] for key in keys
    ):
        raise InputError("Select only verified professional links from the source documents.")
    return {key: source["possible_links"][key] for key in sorted(set(keys))}


def resume_html(source, skills, links):
    esc = html.escape
    role_markup = []
    for role in source["roles"]:
        role_markup.append(f"<h3>{esc(role['title'])}</h3><p>{esc(role['employer'])} | {esc(role['dates'])}</p>")
    education = source["education"]
    professional = " · ".join(f'<a href="{esc(url, quote=True)}">{esc(name)}</a>' for name, url in links.items())
    contact = " · ".join(esc(value) for value in (source["contact"], source["location"]) if value)
    production = ", ".join(skills)
    groups = (
        ("Frontend implementation", {"JavaScript", "HTML", "CSS", "Sass", "jQuery", "Bootstrap"}),
        ("Interface quality", {"Accessibility", "Performance", "Responsive design", "Testing"}),
        ("Development workflows", {"Design systems", "Figma", "Git", "APIs"}),
    )
    scope = [(name, ", ".join(value for value in skills if value in group)) for name, group in groups]
    scope_markup = "".join(f"<p><strong>{esc(name)}</strong> · {esc(items)}</p>" for name, items in scope if items)
    current, *previous = role_markup
    continued = f"<h2>Work Experience (continued)</h2>{''.join(previous)}" if previous else ""
    content = f"""
    <section class="sheet">
      <h1>{esc(source['name'])}</h1>
      <p class="intro">{esc(source['headline'])}</p><p class="contact">{contact}</p>
      {f'<p class="contact">{professional}</p>' if professional else ''}
      <h2>Summary</h2><p>{esc(source['summary'])}</p>
      <h2>Skills</h2><p><strong>Frontend</strong> · {esc(production)}</p>
      <p><strong>Knowledge and practice</strong> · {esc(', '.join(source['knowledge']))}</p>
      <h2>Work Experience</h2>{current}
      <h2>Production Focus</h2>{scope_markup}
    </section>
    <section class="sheet">
      {continued}
      <h2>Education</h2><p><strong>{esc(education['university'])}</strong></p>
      <p>{esc(education['college'])} — {esc(education['location'])} | {esc(education['dates'])}</p>
      <p>{esc(education['degree'])}</p>
      {f'<h2>Languages</h2><p>{esc(source["languages"])}</p>' if source['languages'] else ''}
    </section>"""
    expected = [source["name"], source["headline"], source["summary"], "Work Experience", source["contact"].split(" · ")[0],
                *skills, *source["knowledge"], education["university"], education["college"], education["degree"],
                *[value for role in source["roles"] for value in role.values()]]
    return document(content), expected


def document(content):
    return f'<!doctype html><html lang="en"><meta charset="utf-8"><style>{CSS}</style><body>{content}</body></html>'


def chrome_options():
    path = os.environ.get("JOB_AGENT_CHROME", "")
    if not path and os.name == "nt":
        path = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe")
    if path and Path(path).is_file():
        return {"executable_path": path}
    return {}


def render_pdf(markup, expected, pages, links=None):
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
                    "sheets => sheets.some(sheet => sheet.scrollHeight > sheet.clientHeight + 1 || "
                    "sheet.scrollWidth > sheet.clientWidth + 1)"
                )
                file = page.pdf(prefer_css_page_size=True, print_background=True)
            finally:
                browser.close()
    except (OSError, Error) as exc:
        raise InputError("Chromium could not render the document. Check the local browser setup.") from exc
    reader = PdfReader(io.BytesIO(file))
    extracted = norm(" ".join(page.extract_text() for page in reader.pages))
    if clipped or len(reader.pages) != pages or any(norm(value) not in extracted for value in expected if norm(value)):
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


def cover_letter(source, job, evaluation, needs_sponsor):
    title, employer = job["title"], job["employer"]
    matches = [skill for skill in source["production"] if skill in evaluation["matched_skills"]]
    skill_sentence = ("My production experience includes " + ", ".join(matches) + ", which aligns with the posting."
                      if matches else "My background is in frontend and web development.")
    relocation = ("I would require employer sponsorship to work in this location and would be glad to discuss the "
                  "relocation and joining timeline." if needs_sponsor else
                  "I would be glad to discuss the work location and joining timeline.")
    return "\n\n".join((
        "Dear Hiring Team,",
        f"I’m applying for the {title} position with {employer}. {skill_sentence} "
        "My work focuses on building frontend interfaces and improving the experience of the people who use them.",
        "I would welcome the chance to discuss how I approach interface implementation, "
        "checking the result against the design and making the experience consistent across screens.",
        f"{relocation} Thank you for considering my application. I would be happy to share examples "
        "of relevant work and learn more about the role in an interview.",
        f"Kind regards,\n{source['name']}",
    ))


def demo_source():
    return {
        "fingerprint": "synthetic-v1", "name": "Example Candidate", "contact": "example@example.com",
        "headline": "Frontend Engineer", "location": "Example City", "summary": "Frontend developer.",
        "production": ["JavaScript", "HTML", "CSS", "Accessibility", "Responsive design"],
        "knowledge": ["React", "TypeScript"], "roles": [{"title": "Frontend Developer", "employer": "Example Studio",
                                                        "dates": "01 January 2020 – Present"}],
        "education": {"university": "Example University", "college": "Example College", "location": "Example City",
                      "dates": "2016–2019", "degree": "Bachelor of Science (Computing)"},
        "languages": "", "possible_links": {},
    }


class Documents:
    def __init__(self, store, profile):
        self.store = store
        self.profile = profile

    def approval(self, db):
        approval = db.execute("SELECT data FROM profile_approval WHERE id=1").fetchone()
        return json.loads(approval["data"]) if approval else {}

    def status(self):
        source = read_source(self.profile)
        with self.store.connection() as db:
            approval = self.approval(db)
        current = approval if approval.get("fingerprint") == source["fingerprint"] else {}
        return {"source": {key: source[key] for key in ("fingerprint", "master_checks", "possible_links",
                                                         "roles", "education", "production", "knowledge")},
                "review": list(RULES), "preview": current, "approved": current.get("approved", False)}

    def preview(self, data):
        source = read_source(self.profile)
        links = selected_links(source, data.get("links", []))
        baseline = source["production"]
        tailored = list(reversed(baseline))
        renders = []
        for kind, skills in (("baseline-preview", baseline), ("tailored-preview", tailored)):
            markup, expected = resume_html(source, skills, links)
            renders.append((kind, render_pdf(markup, expected, 2, links)))
        with self.store.connection(write=True) as db:
            if read_source(self.profile)["fingerprint"] != source["fingerprint"]:
                raise Conflict("The source documents changed during rendering. Generate previews again.")
            old = self.approval(db)
            if old.get("approved") and old.get("fingerprint") == source["fingerprint"] and old.get("links") == links:
                return old
            # Remove only superseded standalone preview records.
            db.execute("DELETE FROM artifacts WHERE package_id IS NULL")
            ids = {kind: self.save_artifact(db, None, kind, content) for kind, content in renders}
            review = {"fingerprint": source["fingerprint"], "artifacts": ids, "links": links,
                      "approved": False, "created_at": self.store.now(), "template_version": TEMPLATE_VERSION}
            db.execute("INSERT OR REPLACE INTO profile_approval VALUES(1,?)", (json_text(review),))
        return review

    def approve(self, data):
        if data.get("facts_verified") is not True or data.get("visual_verified") is not True:
            raise InputError("Review the facts and both rendered previews before approval.")
        source = read_source(self.profile)
        with self.store.connection(write=True) as db:
            preview = self.approval(db)
            if (source["fingerprint"] != preview.get("fingerprint") or
                    data.get("artifacts") != preview.get("artifacts") or not preview.get("artifacts")):
                raise Conflict("Generate and review current previews before approval.")
            preview.update(approved=True, approved_at=self.store.now())
            db.execute("UPDATE profile_approval SET data=? WHERE id=1", (json_text(preview),))
        return preview

    def save_artifact(self, db, package_id, kind, content):
        return db.execute("INSERT INTO artifacts(package_id,kind,hash,bytes) VALUES(?,?,?,?)",
                          (package_id, kind, digest(content), content)).lastrowid

    def prepare(self, job_id, demo, data):
        mode = data.get("mode", "smart")
        if mode not in {"default", "smart", "tailor"}:
            raise InputError("Choose a resume preparation mode.")
        source = demo_source() if demo else read_source(self.profile)
        with self.store.connection() as db:
            job = self.store.get_job(db, job_id, demo)
            snapshot = db.execute("SELECT id FROM snapshots WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
            approval = self.approval(db) if not demo else {}
            evaluation = self.ensure_preparable(job)
        approved = bool(approval.get("approved") and approval["fingerprint"] == source["fingerprint"])
        links = approval.get("links", {}) if approved else {}
        skills = source["production"]
        selected = evaluation["matched_skills"]
        reordered = sorted(skills, key=lambda item: item not in selected)
        use_tailor = mode == "tailor" or (mode == "smart" and reordered != skills)
        markup, expected = resume_html(source, reordered if use_tailor else skills, links)
        resume = render_pdf(markup, expected, 2, links)
        needs_sponsor = self.profile.facts(demo)["needs_sponsor"](job["country"])
        letter = cover_letter(source, job, evaluation, needs_sponsor)
        pdf = None
        if data.get("letter_pdf") is True:
            blocks = "".join(f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in letter.split("\n\n"))
            pdf = render_pdf(document(f'<section class="sheet letter">{blocks}</section>'),
                             [job["title"], job["employer"], source["name"]], 1)
        content = {"resume_mode": "tailored" if use_tailor else "baseline",
                   "reason": "Matched verified skills appear first." if use_tailor else "The baseline order is suitable.",
                   "added": [], "removed": [], "skill_order": reordered if use_tailor else skills,
                   "baseline_skill_order": skills, "cover_letter": letter,
                   "template_version": TEMPLATE_VERSION, "source_fingerprint": source["fingerprint"]}
        with self.store.connection(write=True) as db:
            current = self.store.get_job(db, job_id, demo)
            self.ensure_preparable(current)
            if (snapshot["id"] != db.execute("SELECT max(id) FROM snapshots WHERE job_id=?", (job_id,)).fetchone()[0]
                    or job["evaluation"] != current["evaluation"]
                    or (not demo and approval != self.approval(db))
                    or (not demo and read_source(self.profile)["fingerprint"] != source["fingerprint"])):
                raise Conflict("The job or approved profile changed during rendering. Prepare again.")
            package_id = db.execute(
                "INSERT INTO packages(job_id,snapshot_id,created_at,mode,content,approved) VALUES(?,?,?,?,?,?)",
                (job_id, snapshot["id"], self.store.now(), mode, json_text(content), approved),
            ).lastrowid
            self.save_artifact(db, package_id, "resume", resume)
            if pdf is not None:
                self.save_artifact(db, package_id, "cover-letter", pdf)
            db.execute("UPDATE jobs SET status=? WHERE id=?",
                       ("READY_FOR_REVIEW" if approved or demo else "PREPARING", job_id))
            self.store.event(db, job_id, "PACKAGE_PREPARED", package_id=package_id, approved=approved)
        return self.package(job_id, demo, package_id)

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

    def artifact(self, artifact_id, demo):
        with self.store.connection() as db:
            row = db.execute("""
                SELECT a.* FROM artifacts a LEFT JOIN packages p ON p.id=a.package_id
                LEFT JOIN jobs j ON j.id=p.job_id
                WHERE a.id=? AND (j.demo=? OR (a.package_id IS NULL AND ?=0))
                """, (artifact_id, int(demo), int(demo))).fetchone()
            if not row or digest(row["bytes"]) != row["hash"]:
                raise LookupError
            return row["kind"], row["bytes"]
