import html
import io
import json
import os
import re
from datetime import date
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .core import ROOT, Conflict, InputError, digest, json_text, norm
from .resume_content import EXAMPLE_JD, content_from_profile, resume_variant


TEMPLATE_VERSION = 5
PREVIEW_FILENAMES = {"baseline-preview": "baseline", "tailored-preview": "jd-tailored-example"}
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DATE = r"\d{1,2}\s+[A-Za-z]+\s+\d{4}"
DATE_RANGE = rf"{DATE}\s*[–—-]\s*{DATE}"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
RULES = (
    "Use the official employment designations and preserve dates and education.",
    "Treat React and TypeScript as knowledge and practice. Omit Next.js and unverified skills or metrics.",
    "Exclude internal work details, old personal project links, and contact data beyond the resume header.",
    "Verify selected professional links and compare the baseline and tailoring samples in the rendered layout.",
)
CSS = """
@page { size: Letter; margin: 0; }
@page resume { size: Letter; margin: .31in .29in .29in; }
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
.resume { page: resume; width: auto; font-size: 11pt; line-height: 1.27; }
.resume h1 { font-size: 22pt; margin-bottom: 3pt; }
.resume .intro { font-weight: bold; font-size: 14pt; }
.resume .contact { font-size: 11pt; }
.resume h2 { font-size: 10.5pt; text-transform: uppercase; margin: 15pt 0 8pt; break-after: avoid; }
.resume p { margin-bottom: 5pt; }
.resume h3 { font-size: 11.5pt; margin: 0; }
.role { margin: 11pt 0 0; }
.role-header { break-inside: avoid; break-after: avoid; }
.role-line { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: baseline; column-gap: 10pt; }
.role-line > :last-child { text-align: right; }
.role-line time { white-space: nowrap; }
.resume ul { margin: 5pt 0 7pt; padding-left: 15pt; }
.resume li { padding-left: 1pt; margin-top: 3pt; break-inside: avoid; }
.skill-group { margin: 8pt 0 0; }
.resume .skill-group h3 { font-size: 11pt; break-after: avoid; }
.item { margin-top: 8pt; break-inside: avoid; }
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


def employer_heading(roles):
    def exact_date(value):
        day, month, year = value.split()
        return date(int(year), MONTHS.index(month[:3].title()) + 1, int(day))

    try:
        history = []
        for role in roles:
            start, end = re.split(r"\s*[–—-]\s*", role["dates"], maxsplit=1)
            history.append((exact_date(start), date.max if end.casefold() == "present" else exact_date(end), role["title"]))
    except ValueError as exc:
        raise InputError("The employment dates in the private profile need review.") from exc

    def month_year(value):
        return "Present" if value == date.max else f"{MONTHS[value.month - 1]} {value.year}"

    title = max(history)[2]
    first = min(start for start, _, _ in history)
    last = max(end for _, end, _ in history)
    return title, f"{month_year(first)} – {month_year(last)}"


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
    employer_count = len({role["employer"] for role in roles})
    details = content_from_profile(profile.directory, employer_count)
    location = fields.get("location", "")
    work_locations = {}
    if location:
        for role in roles:
            employer = role["employer"]
            if any(norm(paragraph).startswith(norm(employer)) and norm(location) in norm(" ".join(resume[i:i + 3]))
                   for i, paragraph in enumerate(resume)):
                work_locations[employer] = location
    fingerprint = digest(json_text({
        "profile": digest(markdown), "masters": sorted(digest(path.read_bytes()) for path in found.values()),
        "template": TEMPLATE_VERSION, "details": details,
    }))
    years = profile_facts["years"]
    experience = f" with {years}+ years of frontend and web experience" if years is not None else ""
    return {"fingerprint": fingerprint, "name": name, "contact": contact, "location": fields.get("location", ""),
            "summary": f"Frontend developer{experience}.", "headline": "Senior Frontend Engineer",
            "production": profile_facts["production"], "knowledge": ["React", "TypeScript"],
            "roles": roles, "education": education, "possible_links": links,
            "details": details, "work_locations": work_locations,
            "master_checks": pdfs | {"docx_resume_paragraphs": len(resume), "docx_cover_paragraphs": len(cover)}}


def selected_links(source, keys):
    if not isinstance(keys, list) or len(keys) > 2 or any(
        not isinstance(key, str) or key not in source["possible_links"] for key in keys
    ):
        raise InputError("Select only verified professional links from the source documents.")
    return {key: source["possible_links"][key] for key in sorted(set(keys))}


def resume_html(source, variant, links):
    esc = html.escape
    role_markup, role_text = [], []
    for (employer, roles), bullets in zip(groupby(source["roles"], key=lambda role: role["employer"]),
                                          variant["work"], strict=True):
        title, period = employer_heading(roles)
        role_text.extend((employer, title, period))
        location = source.get("work_locations", {}).get(employer, "")
        items = "".join(f"<li>{esc(bullet)}</li>" for bullet in bullets)
        bullet_markup = f"<ul>{items}</ul>" if items else ""
        role_markup.append(f'<section class="role"><header class="role-header">'
                           f'<div class="role-line"><h3>{esc(employer)}</h3><time>{esc(period)}</time></div>'
                           f'<div class="role-line"><strong>{esc(title)}</strong><span>{esc(location)}</span></div>'
                           f'</header>{bullet_markup}</section>')
    education = source["education"]
    professional = " · ".join(f'<a href="{esc(url, quote=True)}">{esc(name)}</a>' for name, url in links.items())
    contact = " · ".join(esc(value) for value in (source["contact"], source["location"]) if value)
    skills_markup = "".join(
        f'<div class="skill-group"><h3>{esc(group["heading"])}:</h3><p>{esc(", ".join(group["items"]))}</p></div>'
        for group in variant["skill_groups"]
    )
    project_markup = "".join(
        f'<div class="item"><h3>{esc(project["title"])}</h3><p>{esc(project["description"])} '
        f'<strong>Tech:</strong> {esc(", ".join(project["tech"]))}</p></div>' for project in variant["projects"]
    )
    project_heading = "<h2>Selected Projects</h2>" if project_markup else ""
    certifications = source["details"]["certifications"]
    certification_markup = ""
    if certifications:
        certification_markup = "<h2>Certifications</h2>" + "".join(f"<p>{esc(value)}</p>" for value in certifications)
    content = f"""
    <article class="resume">
      <h1>{esc(source['name'])}</h1>
      <p class="intro">{esc(source['headline'])}</p><p class="contact">{contact}</p>
      {f'<p class="contact">{professional}</p>' if professional else ''}
      <h2>Summary</h2><p>{esc(variant['summary'])}</p>
      <h2>Work Experience</h2>{''.join(role_markup)}
      <h2>Skills</h2>{skills_markup}
      {project_heading}{project_markup}
      <h2>Education</h2><p><strong>{esc(education['university'])}</strong></p>
      <p>{esc(education['college'])} — {esc(education['location'])} | {esc(education['dates'])}</p>
      <p>{esc(education['degree'])}</p>
      {certification_markup}
    </article>"""
    expected = [source["name"], source["headline"], variant["summary"], "Work Experience", source["contact"],
                *[value for group in variant["skill_groups"] for value in (group["heading"], *group["items"])],
                *education.values(),
                *role_text,
                *source.get("work_locations", {}).values(),
                *[bullet for group in variant["work"] for bullet in group],
                *[value for project in variant["projects"] for value in (project["title"], project["description"], *project["tech"])],
                *(["Certifications", *certifications] if certifications else [])]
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
                clipped = page.locator(".sheet, .resume").evaluate_all(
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
        "possible_links": {},
        "details": {"summary": ["Builds frontend interfaces with JavaScript, HTML and CSS.",
                                "Works on web accessibility and responsive design."],
                    "work": [["Implemented interactive features with JavaScript.",
                              "Maintained CSS for responsive layouts and supported web accessibility."]],
                    "projects": [], "certifications": []},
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
                "review": list(RULES), "preview": current, "approved": current.get("approved", False),
                "baseline_summary": resume_variant(source)[0]["summary"],
                "work_bullet_count": sum(map(len, source["details"]["work"])), "example_jd": EXAMPLE_JD,
                "selected_links": [key for key, value in approval.get("links", {}).items()
                                   if source["possible_links"].get(key) == value]}

    def preview(self, data):
        source = read_source(self.profile)
        links = selected_links(source, data.get("links", []))
        baseline, _ = resume_variant(source)
        tailored, _ = resume_variant(source, "tailor", EXAMPLE_JD, EXAMPLE_JD.splitlines()[:1])
        renders = []
        for kind, variant in (("baseline-preview", baseline), ("tailored-preview", tailored)):
            markup, expected = resume_html(source, variant, links)
            renders.append((kind, render_pdf(markup, expected, links=links)))
        with self.store.connection(write=True) as db:
            if read_source(self.profile)["fingerprint"] != source["fingerprint"]:
                raise Conflict("The source documents changed during rendering. Generate previews again.")
            old = self.approval(db)
            if old.get("approved") and old.get("fingerprint") == source["fingerprint"] and old.get("links") == links:
                return old
            # Remove only superseded standalone preview records.
            ids = {kind: self.save_artifact(db, None, kind, content) for kind, content in renders}
            db.execute("DELETE FROM artifacts WHERE package_id IS NULL AND id NOT IN (?,?)", tuple(ids.values()))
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

    def selected_resume(self):
        directory = self.profile.directory
        if directory.is_symlink() or directory.is_junction():
            raise InputError("Keep the selected resume in the private profile folder.")
        candidates = [path for path in directory.glob("*.pdf")
                      if "senior" in path.stem.casefold() and "dev" in path.stem.casefold()
                      and "cover" not in path.stem.casefold()]
        if len(candidates) != 1:
            raise InputError("Start Agent needs exactly one Senior Developer PDF in the private profile folder.")
        path = candidates[0]
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 15_000_000:
            raise InputError("The selected resume must be a regular local PDF.")
        content = path.read_bytes()
        if not content.startswith(b"%PDF-"):
            raise InputError("The selected resume is not a PDF.")
        return content

    def prepare_original(self, job_id, run_id, checksum):
        with self.store.connection(write=True) as db:
            run = db.execute("SELECT 1 FROM runs WHERE id=? AND status='RUNNING' AND deadline>?",
                             (run_id, self.store.now())).fetchone()
            if not run:
                raise Conflict("Run paused or stopped.")
            job = self.store.get_job(db, job_id, False)
            if (job["status"] not in {"MATCHED", "READY_FOR_REVIEW", "PREPARING"}
                    or job["sponsorship"] != "CONFIRMED" or job["closed"]
                    or job["score"] < self.store.preferences["review_threshold"]
                    or db.execute("SELECT 1 FROM flags WHERE job_id=? AND acknowledged=0", (job_id,)).fetchone()):
                return
            snapshot_id = db.execute("SELECT max(id) FROM snapshots WHERE job_id=?", (job_id,)).fetchone()[0]
            if job["status"] != "MATCHED":
                previous = db.execute("SELECT mode,snapshot_id,content FROM packages WHERE job_id=? ORDER BY id DESC LIMIT 1",
                                      (job_id,)).fetchone()
                if not previous or previous["mode"] != "original":
                    return
                if (previous["snapshot_id"] == snapshot_id and
                        json.loads(previous["content"])["source_fingerprint"] == checksum):
                    return
            evaluation = json.loads(job["evaluation"])
            if evaluation["hard_exclusions"]:
                return
            try:
                resume = self.selected_resume()
            except (InputError, OSError):
                resume = b""
            if not resume or digest(resume) != checksum:
                self.store.flag(db, job_id, "RESUME_CHANGED", "The selected PDF changed during the run.",
                                action="Check the selected resume and start a new run", origin="preparation")
                db.execute("UPDATE jobs SET status='FLAGGED' WHERE id=?", (job_id,))
                return
            skills = ", ".join(evaluation["matched_skills"])
            reason = "Vacancy sponsorship is confirmed. " + (f"Matched skills: {skills}." if skills else
                                                             f"The title matches the reviewed role scope (score {job['score']}).")
            content = {"resume_mode": "original", "source_fingerprint": checksum, "reason": reason,
                       "cover_letter": "", "run_id": run_id}
            package_id = db.execute(
                "INSERT INTO packages(job_id,snapshot_id,created_at,mode,content,approved) VALUES(?,?,?,?,?,1)",
                (job_id, snapshot_id, self.store.now(), "original", json_text(content)),
            ).lastrowid
            self.save_artifact(db, package_id, "resume", resume)
            db.execute("UPDATE jobs SET status='READY_FOR_REVIEW' WHERE id=?", (job_id,))
            self.store.event(db, job_id, "PACKAGE_PREPARED", package_id=package_id, run_id=run_id)

    def prepare(self, job_id, demo, data):
        mode = data.get("mode", "smart")
        if mode not in {"default", "smart", "tailor"}:
            raise InputError("Choose a resume preparation mode.")
        source = demo_source() if demo else read_source(self.profile)
        with self.store.connection() as db:
            job = self.store.get_job(db, job_id, demo)
            snapshots = db.execute("SELECT id,payload FROM snapshots WHERE job_id=? ORDER BY id DESC", (job_id,)).fetchall()
            snapshot = snapshots[0]
            description = next((entry["description"] for row in snapshots
                                if (entry := json.loads(row["payload"]))["description"].strip()), "")
            approval = self.approval(db) if not demo else {}
            evaluation = self.ensure_preparable(job)
        approved = bool(approval.get("approved") and approval["fingerprint"] == source["fingerprint"])
        links = approval.get("links", {}) if approval.get("fingerprint") == source["fingerprint"] else {}
        variant, changes = resume_variant(source, mode, description, evaluation["required"])
        baseline, _ = resume_variant(source)
        use_tailor = variant != baseline
        markup, expected = resume_html(source, variant, links)
        resume = render_pdf(markup, expected, links=links)
        needs_sponsor = self.profile.facts(demo)["needs_sponsor"](job["country"])
        letter = cover_letter(source, job, evaluation, needs_sponsor)
        pdf = None
        if data.get("letter_pdf") is True:
            blocks = "".join(f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in letter.split("\n\n"))
            pdf = render_pdf(document(f'<section class="sheet letter">{blocks}</section>'),
                             [job["title"], job["employer"], source["name"]], 1)
        content = {"resume_mode": "tailored" if use_tailor else "baseline",
                   "reason": changes["reason"], "tailoring": changes, "summary": variant["summary"],
                   "skill_order": variant["skill_order"], "display_skills": variant["skills"], "skill_groups": variant["skill_groups"],
                   "baseline_skill_order": source["production"], "cover_letter": letter,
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
                approval = self.approval(db)
                version = approval.get("template_version")
                if type(version) is int and approval.get("artifacts", {}).get(kind) == artifact_id:
                    filename = f"{PREVIEW_FILENAMES[kind]}-v{version}.pdf"
            return filename, row["bytes"]
