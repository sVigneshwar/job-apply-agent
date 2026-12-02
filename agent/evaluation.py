import csv
import io
import json
import re
from datetime import date, datetime

from .core import LOCAL, InputError, digest, json_text, load_config, norm, text_field, web_url


REGISTER_URL = "https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers"
UK_NAMES = {"united kingdom", "uk", "great britain", "england", "scotland", "wales", "northern ireland"}
TECH = {
    "JavaScript": r"\b(?:JavaScript|ECMAScript|ES6)\b", "HTML": r"\bHTML5?\b",
    "CSS": r"\bCSS3?\b", "jQuery": r"\bjQuery\b", "Git": r"\bGit\b",
    "Accessibility": r"\b(?:accessibility|accessible|WCAG|a11y)\b",
    "Responsive design": r"\bresponsive\b", "Performance": r"\bperformance\b",
    "Design systems": r"\bdesign systems?\b", "Figma": r"\bFigma\b",
    "APIs": r"\b(?:REST(?:ful)?|APIs?)\b", "React": r"\bReact(?:\.js)?\b",
    "TypeScript": r"\bTypeScript\b", "Next.js": r"\bNext(?:\.js|JS)\b",
    "Sass": r"\b(?:Sass|SCSS)\b", "LESS": r"\b(?:(?-i:LESS)|Less CSS)\b", "SEO": r"\bSEO\b",
    "Vue": r"\bVue(?:\.js)?\b", "Angular": r"\bAngular\b",
    "Svelte": r"\bSvelte\b", "Testing": r"\b(?:automated testing|unit test\w*|Jest|Vitest|Cypress)\b",
    "Bootstrap": r"\bBootstrap\b", "Tailwind": r"\bTailwind\b",
    "CMS": r"\b(?:CMS|content management systems?)\b",
    "Workflow automation": r"\b(?:workflow automation|automat\w* (?:[\w-]+ ){0,2}workflows?)\b",
    "Browser automation": r"\bbrowser automation\b", "Playwright": r"\bPlaywright\b",
    "Python": r"\bPython\b", "Claude Code": r"\bClaude Code\b", "Markdown": r"\bMarkdown\b",
    "Agentic workflows": r"\b(?:agentic (?:AI|workflows?)|AI agents?|multi-agent workflows?)\b",
}
WORKFLOW_CONTEXT = re.compile(
    r"\b(?:CMS|content management|editorial workflow|browser automation|Playwright|workflow automation)\b", re.I)
PRODUCTION = re.compile(r"(?im)^\s*[-*]\s+(?:\*\*)?Professional production experience\b([^\n]*)")
POSITIVE = re.compile(
    r"(?:\b(?:we|the employer|the company)\s+(?:(?:can|will)\s+)?(?:offer|provide|sponsor|support)\s+"
    r"(?:[\w–'-]+\s+){0,5}(?:sponsorship|work visas?|work permits?|international candidates)\b|"
    r"\b(?:we|the employer|the company)\s+(?:can|will)\s+sponsor\s+(?:qualifying\s+)?(?:candidates|applicants)\b|"
    r"\b(?:visa|work[- ]permit|work[- ]visa)\s+(?:sponsorship|support)\s+(?:(?:is|will be)\s+)?"
    r"(?:available|provided|offered)\b|\b(?:eligible for|includes)\s+(?:work )?visa sponsorship\b)", re.I)
NEGATIVE = re.compile(
    r"\b(?:no\s+(?:employment |work )?visa sponsorship|no sponsorship|"
    r"sponsorship\s+(?:is\s+)?(?:unavailable|not (?:available|provided|offered|possible))|"
    r"(?:cannot|can't|can not|do not|don't|will not|won't|unable to)\s+(?:provide |offer |support )?(?:visa sponsorship|sponsorship|sponsor)|"
    r"not\s+able\s+to\s+sponsor|without (?:employer |visa )?sponsorship)\b", re.I)
RESTRICTION = re.compile(
    r"\b(?:must (?:currently |already )?(?:have|hold|possess|be)\b.{0,60}"
    r"(?:right to work|work authori[sz]|authori[sz]ed to work|citizen|clearance|permanent residen)|"
    r"(?:citizenship|citizens only|security clearance|permanent residency|existing work rights|right to work)\b"
    r".{0,35}\b(?:required|mandatory|only|essential)|(?:native|fluent)\s+[A-Za-z]+\s+(?:required|mandatory))", re.I)
RIGHTS = re.compile(r"right to work|work authori[sz]|authori[sz]ed to work|citizen|permanent residen|existing work rights", re.I)
MODAL = re.compile(r"\b(?:may|might|could|possibly|exceptional|depending|case.by.case|subject to|not guaranteed|no guarantee|if eligible)\b", re.I)
OPTIONAL = re.compile(r"\b(?:nice.to.have|desirable|optional|preferred|not required|bonus|a plus)\b", re.I)
MANDATORY = re.compile(r"\b(?:must|mandatory|required|essential|minimum|at least|\d+\s*\+?\s+years?)\b", re.I)
YEARS = re.compile(r"\b(\d{1,2})\s*\+?\s+years?\b", re.I)
SALARY = re.compile(r"[$£€¥₹]|\b(?:salary|compensation|pay range|AUD|GBP|EUR|USD|CAD|NZD|CHF|SGD)\b", re.I)


def skills_in(text):
    return [name for name, pattern in TECH.items() if re.search(pattern, text, re.I)]


def production_skills(profile):
    match = PRODUCTION.search(profile)
    if not match:
        return []
    parts = re.split(r";|(?<=[.!?])\s+(?=[A-Z])", match[1])
    skills = [skill for part in parts if not re.search(r"\b(?:unverified|not verified|only practice|knowledge only)\b", part, re.I)
              for skill in skills_in(part) if skill not in {"React", "TypeScript", "Next.js", "Agentic workflows"}]
    return list(dict.fromkeys(skills))


def jd_lines(text):
    section = ""
    for line in re.split(r"(?<=[.!?])\s+(?=[A-Z])|\r?\n", text):
        line = line.strip(" \t•")
        if not line:
            continue
        if re.fullmatch(r"(?i)(?:minimum |essential |required )?(?:qualifications|requirements|what you bring|must haves)[: ]*", line):
            section = "required"
            continue
        if re.fullmatch(r"(?i)(?:nice.to.have|preferred(?: qualifications)?|desirable(?: skills)?|benefits|responsibilities|about us)[: ]*", line):
            section = ""
            continue
        yield line, bool((section == "required" or MANDATORY.search(line)) and not OPTIONAL.search(line))


class Evaluator:
    def __init__(self, store, private_profile):
        self.store = store
        self.profile = private_profile
        self.settings = load_config("preferences")
        self.countries = load_config("countries")
        self.excluded_countries = {norm(value) for value in self.countries["excluded"]}
        self.weights = self.settings["weights"]
        if set(self.weights) != {"technical", "sponsorship", "experience", "freshness", "location", "role"} or (
            any(type(weight) is not int or weight < 0 for weight in self.weights.values())
            or sum(self.weights.values()) != 100
        ):
            raise ValueError("Score weights must be nonnegative integers totaling 100.")

    def evaluate(self, db, job_id):
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        sources = db.execute("SELECT * FROM snapshots WHERE job_id=? ORDER BY id DESC", (job_id,)).fetchall()
        current = json.loads(sources[0]["payload"])
        description = current["description"]
        if not description.strip():
            current = next((json.loads(row["payload"]) for row in sources
                            if json.loads(row["payload"])["description"].strip()), current)
            description = current["description"]
        today = self.store.clock().astimezone(LOCAL).date()
        private = self.profile.facts(demo=bool(job["demo"]), today=today)
        strength = set(private["production"])
        evidence, flags, hard = [], [], []
        lines = list(jd_lines(description))
        mandatory, relevant = [], []
        salary = [line for line, _ in lines if SALARY.search(line)][:12]

        def flag(code, reason, quote="", action="Review evidence", confidence="medium", exclude=False):
            flags.append((code, reason, quote[:1600], confidence, action))
            if exclude:
                hard.append(code)

        positive, negative, restricted = False, False, False
        written = db.execute("SELECT * FROM evidence WHERE job_id=? ORDER BY id DESC", (job_id,)).fetchall()
        trusted_posting = current["evidence_reviewed"] or current.get("verified_board", False)
        for line, confirmed in [(text, False) for text, _ in lines] + [(r["quote"], True) for r in written]:
            if NEGATIVE.search(line):
                negative = True
                kind = "negative"
            elif RESTRICTION.search(line):
                restricted = True
                kind = "restricted"
            elif POSITIVE.search(line) and not MODAL.search(line):
                positive |= confirmed or trusted_posting
                kind = "vacancy" if confirmed or trusted_posting else "unreviewed"
            elif re.search(r"\b(?:sponsor\w*|visa support|relocation assistance)\b", line, re.I):
                kind = "ambiguous"
            else:
                continue
            evidence.append({"kind": kind, "quote": line[:1600], "url": (
                next((r["url"] for r in written if r["quote"] == line), current["url"]) if confirmed else current["url"]
            ), "date": (next((r["at"] for r in written if r["quote"] == line), job["checked_at"])
                         if confirmed else job["checked_at"])})
        sponsor_records = self.register_matches(db, job)
        evidence.extend(sponsor_records)
        if negative and positive:
            sponsorship = "RESTRICTED"
            flag("SPONSORSHIP_CONFLICT", "The vacancy evidence conflicts. Verify with the employer.")
        elif negative:
            sponsorship = "NO_SPONSORSHIP"
            quote = next(item["quote"] for item in evidence if item["kind"] == "negative")
            flag("NO_SPONSORSHIP", "The posting explicitly rules out sponsorship.", quote, "Skip", "high", True)
        elif restricted:
            sponsorship = "RESTRICTED"
            quote = next(item["quote"] for item in evidence if item["kind"] == "restricted")
            is_hard = bool(RIGHTS.search(quote) and private["needs_sponsor"](job["country"]))
            flag("LOCAL_ELIGIBILITY_RESTRICTED", "The posting requires local eligibility that needs review.",
                 quote, "Skip" if is_hard else "Verify requirement", "high", is_hard)
        elif positive:
            sponsorship = "CONFIRMED"
        elif sponsor_records:
            sponsorship = "POSSIBLE"
            flag("EMPLOYER_SPONSOR_ONLY", "A register entry supports employer capability. Ask about this vacancy.",
                 sponsor_records[0]["quote"])
        else:
            sponsorship = "UNKNOWN"
            flag("SPONSORSHIP_UNKNOWN", "Vacancy-specific sponsorship has not been verified.",
                 evidence[0]["quote"] if evidence else "", "Verify with the employer")

        if not description.strip():
            flag("JD_MISSING", "Only the link is available.", action="Review the posting manually")
        if norm(job["country"]) in self.excluded_countries:
            flag("COUNTRY_OUT_OF_SCOPE", "The vacancy is based in India and the search is for overseas work.",
                 job["country"], "Skip", "high", True)
        if not private["available"]:
            flag("PROFILE_UNAVAILABLE", "Verified candidate skills could not be loaded.", action="Review the local profile")
        if job["closed"]:
            flag("JOB_CLOSED", "This posting has been marked closed.", action="Skip", confidence="high", exclude=True)
        payment = next((line for line, _ in lines if re.search(
            r"\b(?:pay|payment|charge|fee)\b.{0,35}\b(?:to apply|before applying|required)\b|"
            r"\b(?:required|must pay|pay an?)\b.{0,35}\b(?:application|processing|training|visa) fee\b", line, re.I)
                        and not re.search(r"\b(?:no|never|do not|don't)\b", line, re.I)), None)
        if payment:
            flag("PAYMENT_REQUEST", "The posting requests payment to proceed.", payment, "Skip", "high", True)
        if job["posted_at"]:
            original = job["posted_date"]
            posted = (date.fromisoformat(original) if len(original) == 10
                      else datetime.fromisoformat(job["posted_at"]).astimezone(LOCAL).date())
            age = (today - posted).days
            if age < 0:
                flag("JOB_DATE_FUTURE", "The original posting date is in the future.")
            elif age > self.settings["maximum_age_days"]:
                flag("JOB_STALE", "The original posting date exceeds the configured freshness window.",
                     original, "Recheck availability")
        else:
            age = None
            flag("JOB_DATE_UNKNOWN", "The original posting date is unknown.", action="Verify posting date")

        unsupported = {}
        for line, required in lines:
            skills = skills_in(line)
            relevant.extend(skills)
            if not required:
                continue
            mandatory.append(line[:1600])
            for skill in skills:
                if skill not in strength:
                    unsupported.setdefault(skill, line)
        for skill, quote in unsupported.items():
            if skill in {"React", "TypeScript", "Next.js"}:
                code = {"React": "COMMERCIAL_REACT_REQUIRED", "TypeScript": "COMMERCIAL_TYPESCRIPT_REQUIRED",
                        "Next.js": "NEXTJS_REQUIRED"}[skill]
                explicit = skill == "Next.js" or bool(re.search(
                    r"\b(?:commercial|production|professional|hands.on|expert|advanced|\d+\s*\+?\s+years?)\b", quote, re.I))
                flag(code if explicit else f"{norm(skill).upper()}_REQUIREMENT_UNVERIFIED",
                     f"The required {skill} experience exceeds or needs verification against the profile.",
                     quote, "Skip" if explicit else "Review experience requirement", "high", explicit)
        other_skills = [skill for skill in unsupported if skill not in {"React", "TypeScript", "Next.js"}]
        if other_skills:
            flag("UNVERIFIED_SKILL", "Some essential skills are not verified in the profile.",
                 "\n".join(f"{skill}: {unsupported[skill]}" for skill in other_skills), "Review required skills")
        python_requirements = [line for line in mandatory if "Python" in skills_in(line)]
        python_outside_scope = "Python" in strength and any(
            not WORKFLOW_CONTEXT.search(line) or re.search(r"\b(?:Django|FastAPI|Flask|back[- ]?end|ML|data pipelines?)\b", line, re.I)
            for line in python_requirements
        )
        if python_outside_scope:
            flag("PYTHON_SCOPE_UNVERIFIED", "Verified Python experience is scoped to workflow automation.",
                 " ".join(python_requirements), "Review required Python experience")

        role = norm(job["title"])
        frontend = bool(re.search(r"\b(?:front ?end|web|ui|javascript|react|design systems|design technologist)\b", role))
        automation = bool(re.search(r"\b(?:browser|workflow|cms|web) automation\b|"
                                    r"\b(?:engineering|developer) productivity\b|\b(?:ai|agentic) workflow", role))
        excluded_role = (bool(re.search(r"\b(?:junior|intern|graduate|apprentice)\b", role))
                         or (not frontend and bool(re.search(r"\b(?:back ?end|machine learning|data scientist|account manager|ai engineer|ml engineer)\b", role))))
        if excluded_role:
            flag("ROLE_OUT_OF_SCOPE", "The title indicates a role outside the target scope.",
                 job["title"], "Skip", "high", True)
        elif (not (frontend or automation) or re.search(r"\b(?:lead|manager|principal|director)\b", role)
              or (automation and not frontend and not WORKFLOW_CONTEXT.search(description))):
            flag("ROLE_NEEDS_REVIEW", "The role scope or leadership requirement needs review.", job["title"])
        years = [int(match[1]) for line in mandatory if not skills_in(line) for match in YEARS.finditer(line)]
        if years and (private["years"] is None or max(years) > private["years"]):
            flag("EXPERIENCE_MINIMUM_UNVERIFIED", "The minimum years of experience needs verification.", str(max(years)))
        skills_years = next((line for line in mandatory if YEARS.search(line) and skills_in(line)), None)
        if skills_years:
            flag("SKILL_DURATION_UNVERIFIED", "The profile does not establish an exact duration for the named skills.",
                 skills_years)
        overlap = sorted(strength.intersection(relevant))
        if python_outside_scope:
            overlap.remove("Python")
        components = {
            "technical": min(1, len(overlap) / max(4, len(set(relevant)))) if relevant else 0,
            "sponsorship": {"CONFIRMED": 1, "POSSIBLE": .5, "UNKNOWN": .15, "RESTRICTED": .05,
                            "NO_SPONSORSHIP": 0}[sponsorship],
            "experience": (1 if years and private["years"] is not None and max(years) <= private["years"]
                           else .7 if (frontend or automation) and not years else .2),
            "freshness": (1 if age is not None and 0 <= age <= self.settings["fresh_days"] else
                          .65 if age is not None and 0 <= age <= self.settings["maximum_age_days"] else 0),
            "location": 1 if job["country"] in self.countries["priority"] else .7,
            "role": .65 if automation else (1 if frontend else .2),
        }
        scored = {key: min(self.weights[key], max(0, round(weight * self.weights[key])))
                  for key, weight in components.items()}
        score = sum(scored.values())
        identity_flags = db.execute("SELECT 1 FROM flags WHERE job_id=? AND origin='identity' AND acknowledged=0",
                                    (job_id,)).fetchone()
        status = "SKIPPED" if hard else "FLAGGED" if flags or identity_flags else "MATCHED"
        priority = ("Excluded" if hard else "High priority" if score >= self.settings["high_priority"] else
                    "Review" if score >= self.settings["review_threshold"] else "Lower priority")
        evaluation = {"version": 2, "components": scored, "sponsorship_evidence": evidence[:50],
                      "priority": priority, "age_days": age, "hard_exclusions": hard,
                      "required": mandatory[:30], "skills": sorted(set(relevant)), "matched_skills": overlap,
                      "salary": salary}
        old = {row["code"]: row for row in db.execute(
            "SELECT * FROM flags WHERE job_id=? AND origin='evaluation'", (job_id,))}
        active_codes = {item[0] for item in flags}
        for code in old.keys() - active_codes:
            db.execute("DELETE FROM flags WHERE id=?", (old[code]["id"],))
        for code, reason, quote, confidence, action in flags:
            prior = old.get(code)
            if not prior or (reason, quote, confidence, action) != (
                    prior["explanation"], prior["evidence"], prior["confidence"], prior["action"]):
                self.store.flag(db, job_id, code, reason, quote, confidence, action)
        owner_skipped = db.execute("SELECT 1 FROM events WHERE job_id=? AND kind='OWNER_SKIPPED'", (job_id,)).fetchone()
        if owner_skipped or job["status"] not in {"DISCOVERED", "FLAGGED", "SKIPPED", "MATCHED"}:
            status = job["status"]
        db.execute("UPDATE jobs SET evaluation=?,sponsorship=?,score=?,status=? WHERE id=?",
                   (json_text(evaluation), sponsorship, score, status, job_id))

    def register_matches(self, db, job):
        if job["demo"] or norm(job["country"]) not in UK_NAMES:
            return []
        rows = db.execute("""
            SELECT s.*,b.as_of FROM sponsors s JOIN sponsor_batches b ON b.id=s.batch_id
            WHERE s.batch_id=(SELECT id FROM sponsor_batches ORDER BY as_of DESC,id DESC LIMIT 1)
            AND s.employer_key=? AND lower(s.route) LIKE '%skilled worker%'
            """, (job["employer_key"],)).fetchall()
        city = norm(job["city"])
        if city:
            rows = [row for row in rows if norm(row["city"]) == city]
        elif len({norm(row["city"]) for row in rows}) > 1:
            rows = []
        return [{"kind": "register", "url": REGISTER_URL, "date": row["as_of"],
                 "quote": f"{row['employer']} · {row['city']} · {row['route']} · {row['rating']}"}
                for row in rows[:10]]

    def import_register(self, data):
        csv_text = text_field(data, "csv", 23_000_000, required=True, exact=True)
        as_of = text_field(data, "as_of", 10, required=True)
        try:
            if (date.fromisoformat(as_of).isoformat() != as_of
                    or date.fromisoformat(as_of) > self.store.clock().astimezone(LOCAL).date()):
                raise ValueError
            reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
            fields = {norm(field): field for field in reader.fieldnames or []}
            keys = [fields[name] for name in ("organisation name", "town city", "route", "type rating")]
            rows = []
            for row in reader:
                values = [(row.get(key) or "").strip() for key in keys]
                if None in row or any(len(value) > 500 for value in values):
                    raise ValueError
                if values[0] and "skilled worker" in values[2].casefold():
                    rows.append((norm(values[0]), *values))
            if not rows:
                raise ValueError
        except (KeyError, ValueError, csv.Error) as exc:
            raise InputError("Supply the official UK sponsor CSV and its publication date.") from exc
        with self.store.connection(write=True) as db:
            batch = db.execute("SELECT id FROM sponsor_batches WHERE hash=?", (digest(csv_text),)).fetchone()
            if batch:
                return {"imported": 0, "duplicate": True}
            batch_id = db.execute("INSERT INTO sponsor_batches(as_of,hash,imported_at) VALUES(?,?,?)",
                                  (as_of, digest(csv_text), self.store.now())).lastrowid
            db.executemany("INSERT OR IGNORE INTO sponsors VALUES(?,?,?,?,?,?)",
                           ((batch_id, *values) for values in rows))
            for job in db.execute("SELECT id,country FROM jobs WHERE demo=0").fetchall():
                if norm(job["country"]) in UK_NAMES:
                    self.evaluate(db, job["id"])
            return {"imported": db.execute("SELECT count(*) FROM sponsors WHERE batch_id=?",
                                           (batch_id,)).fetchone()[0], "duplicate": False}

    def add_evidence(self, job_id, demo, data):
        url = web_url(text_field(data, "url", 2048, required=True))
        quote = text_field(data, "quote", 2500, required=True)
        if data.get("verified") is not True:
            raise InputError("Confirm that you verified the vacancy evidence with the employer or recruiter.")
        if not any(regex.search(quote) for regex in (POSITIVE, NEGATIVE, RESTRICTION)):
            raise InputError("Enter the exact statement about sponsorship or eligibility.")
        with self.store.connection(write=True) as db:
            self.store.get_job(db, job_id, demo)
            db.execute("INSERT INTO evidence(job_id,kind,url,quote,at) VALUES(?,?,?,?,?)",
                       (job_id, "owner_verified_vacancy", url, quote, self.store.now()))
            self.store.event(db, job_id, "VACANCY_EVIDENCE_ADDED")
            self.evaluate(db, job_id)
        return {"saved": True}
