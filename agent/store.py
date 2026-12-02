import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .core import (
    LOCAL, Conflict, InputError, canonical_url, date_bounds, digest, job_date, json_text, load_config,
    norm, stamp, text_field, web_url,
)


DATE_FIELDS = {
    "posted": "posted_at", "discovered": "discovered_at", "applied": "applied_at",
    "updated": "updated_at", "checked": "checked_at", "interview": "interview_at",
}
SORTS = {
    "newest": "j.discovered_at DESC, j.id DESC", "score": "j.score DESC, j.id DESC",
    "oldest": "j.discovered_at, j.id", "posted": "j.posted_at DESC, j.id DESC",
}
COUNTER_STATES = (
    "MATCHED", "FLAGGED", "SKIPPED", "PREPARING", "READY_FOR_REVIEW", "SUBMITTED",
    "FAILED", "SUBMISSION_UNKNOWN", "INTERVIEW", "REJECTED",
)


class Store:
    def __init__(self, path, clock=None):
        self.path = Path(path)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.providers = {row["id"]: row for row in load_config("providers")}
        self.preferences = load_config("preferences")
        self.evaluator = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            migrations = ("schema.sql", "schema_2.sql")
            if version > len(migrations):
                raise RuntimeError("Unsupported local database version.")
            for target in range(version + 1, len(migrations) + 1):
                sql = Path(__file__).with_name(migrations[target - 1]).read_text(encoding="utf-8")
                db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={target};\nCOMMIT;")

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def now(self):
        return stamp(self.clock())

    def event(self, db, job_id, kind, **details):
        db.execute("INSERT INTO events(job_id,at,kind,details) VALUES(?,?,?,?)",
                   (job_id, self.now(), kind, json_text(details)))

    def flag(self, db, job_id, code, explanation, evidence="", confidence="medium",
             action="Review evidence", origin="evaluation"):
        db.execute(
            """INSERT INTO flags(job_id,origin,code,explanation,evidence,confidence,action,at)
               VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(job_id,origin,code) DO UPDATE SET
               explanation=excluded.explanation,evidence=excluded.evidence,confidence=excluded.confidence,
               action=excluded.action,at=excluded.at,acknowledged=0""",
            (job_id, origin, code, explanation, evidence, confidence, action, self.now()),
        )

    def import_job(self, data, demo=False, run_id=None, *, trusted_public_board=False):
        entry = {key: text_field(data, key, required=key in {"employer", "title", "country"})
                 for key in ("employer", "title", "country", "city", "requisition", "posted_date", "updated_date")}
        entry["url"] = web_url(text_field(data, "url", 2048))
        entry["provider"] = text_field(data, "provider") or "manual"
        if entry["provider"] not in self.providers:
            raise InputError("Choose a known source.")
        entry["description"] = text_field(data, "description", 150_000, exact=True)
        entry["source_location"] = text_field(data, "source_location", 1000)
        entry["closed"] = data.get("closed") is True
        entry["employer_verified"] = data.get("employer_verified") is True
        entry["evidence_reviewed"] = data.get("evidence_reviewed") is True and entry["employer_verified"]
        if trusted_public_board and not demo and entry["provider"] == "lever" and entry["employer_verified"]:
            entry["verified_board"] = True
        entry["url"] = web_url(entry["url"])
        canonical = canonical_url(entry["url"])
        employer_key = norm(entry["employer"])
        req_key = entry["requisition"].casefold()
        identity = "|".join(norm(entry[key]) for key in ("employer", "title", "country", "city"))
        posted, updated = job_date(entry["posted_date"]), job_date(entry["updated_date"])
        if not (entry["description"].strip() or canonical):
            raise InputError("Paste the permitted job description or enter the original URL.")
        raw_entry = json_text(entry)
        now = self.now()
        with self.connection(write=True) as db:
            if run_id is None:
                active = db.execute("SELECT id FROM runs WHERE demo=? AND status='RUNNING' AND deadline>?",
                                    (int(demo), now)).fetchone()
                run_id = active["id"] if active else None
            elif not db.execute("SELECT 1 FROM runs WHERE id=? AND demo=? AND status='RUNNING' AND deadline>?",
                                (run_id, int(demo), now)).fetchone():
                raise Conflict("The run is no longer active.")
            by_req = (db.execute("SELECT id,req_key FROM jobs WHERE demo=? AND employer_key=? AND req_key=?",
                                 (int(demo), employer_key, req_key)).fetchone() if req_key else None)
            by_url = (db.execute(
                "SELECT j.id,j.req_key FROM aliases a JOIN jobs j ON j.id=a.job_id WHERE a.demo=? AND a.canonical=?",
                (int(demo), canonical)).fetchone() if canonical else None)
            if by_url and req_key and by_url["req_key"] and by_url["req_key"] != req_key:
                raise Conflict("The URL is already saved with a different requisition. Review the existing record.")
            if by_req and by_url and by_req["id"] != by_url["id"]:
                raise Conflict("The URL and requisition identify different records. Review both records.")
            existing = by_req or by_url
            if not existing:
                same = db.execute("SELECT id,req_key FROM jobs WHERE demo=? AND identity_key=?",
                                  (int(demo), identity)).fetchall()
                possible = [item["id"] for item in same if not (req_key and item["req_key"])]
                # A repeat of an identical URL-less import is safe to collapse.
                if not canonical and not req_key and len(possible) == 1:
                    if db.execute("SELECT 1 FROM snapshots WHERE job_id=? AND hash=?",
                                  (possible[0], digest(raw_entry))).fetchone():
                        existing = {"id": possible[0], "req_key": ""}
            else:
                possible = []
            if existing:
                job_id = existing["id"]
                db.execute("""
                    UPDATE jobs SET checked_at=?, posted_at=COALESCE(posted_at, ?),
                    posted_date=COALESCE(posted_date, ?),
                    updated_at=CASE WHEN ?>COALESCE(updated_at,'') THEN ? ELSE updated_at END,
                    updated_date=CASE WHEN ?>COALESCE(updated_at,'') THEN ? ELSE updated_date END,
                    requisition=CASE WHEN req_key='' THEN ? ELSE requisition END,
                    req_key=CASE WHEN req_key='' THEN ? ELSE req_key END,
                    closed=MAX(closed,?), employer_verified=MAX(employer_verified,?),
                    evidence_reviewed=MAX(evidence_reviewed,?) WHERE id=?
                    """, (now, posted, entry["posted_date"] or None, updated, updated, updated, entry["updated_date"] or None,
                          entry["requisition"], req_key, entry["closed"], entry["employer_verified"],
                          entry["evidence_reviewed"], job_id))
            else:
                job_id = db.execute("""
                    INSERT INTO jobs(demo,employer,title,country,city,employer_key,identity_key,req_key,
                    requisition,provider,url,posted_at,posted_date,updated_at,updated_date,discovered_at,checked_at,
                    closed,employer_verified,evidence_reviewed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (int(demo), entry["employer"], entry["title"], entry["country"], entry["city"],
                          employer_key, identity, req_key, entry["requisition"], entry["provider"], entry["url"],
                          posted, entry["posted_date"] or None, updated, entry["updated_date"] or None, now, now,
                          entry["closed"], entry["employer_verified"], entry["evidence_reviewed"])).lastrowid
            if canonical:
                db.execute("INSERT OR IGNORE INTO aliases VALUES(?,?,?)", (int(demo), canonical, job_id))
                db.execute("UPDATE jobs SET url=? WHERE id=? AND url=''", (entry["url"], job_id))
            captured = db.execute(
                "INSERT OR IGNORE INTO snapshots(job_id,captured_at,provider,url,payload,hash) VALUES(?,?,?,?,?,?)",
                (job_id, now, entry["provider"], entry["url"], raw_entry, digest(raw_entry)),
            ).rowcount
            if captured:
                self.event(db, job_id, "SNAPSHOT_IMPORTED", provider=entry["provider"])
                db.execute("UPDATE jobs SET status='PREPARING' WHERE id=? AND status='READY_FOR_REVIEW'", (job_id,))
            if not existing and possible:
                self.flag(db, job_id, "DUPLICATE", "A similar record needs review before handoff.",
                          ", ".join(str(item) for item in possible), origin="identity")
            if run_id:
                db.execute("INSERT OR IGNORE INTO run_jobs VALUES(?,?)", (run_id, job_id))
            if self.evaluator:
                self.evaluator.evaluate(db, job_id)
        return {"id": job_id, "duplicate": bool(existing), "snapshot_added": bool(captured)}

    def _query(self, filters, demo):
        clauses, args = ["j.demo=?"], [int(demo)]
        for key in ("status", "country", "city", "sponsorship", "channel"):
            if filters.get(key):
                clauses.append(f"j.{key}=? COLLATE NOCASE")
                args.append(filters[key])
        if filters.get("provider"):
            providers = filters["provider"]
            if isinstance(providers, str):
                providers = [providers]
            if not isinstance(providers, list) or any(provider not in self.providers for provider in providers):
                raise InputError("Choose valid job sites.")
            binds = ",".join("?" for _ in providers)
            clauses.append(f"EXISTS(SELECT 1 FROM snapshots s WHERE s.job_id=j.id AND s.provider IN ({binds}))")
            args.extend(providers)
        if filters.get("keyword"):
            term = filters["keyword"].strip()
            clauses.append("(instr(lower(j.title),lower(?))>0 OR instr(lower(j.employer),lower(?))>0 OR "
                           "EXISTS(SELECT 1 FROM snapshots s WHERE s.job_id=j.id AND instr(lower(s.payload),lower(?))>0))")
            args.extend([term] * 3)
        if filters.get("role"):
            clauses.append("instr(lower(j.title),lower(?))>0")
            args.append(filters["role"])
        if filters.get("flagged") == "1":
            clauses.append("EXISTS(SELECT 1 FROM flags f WHERE f.job_id=j.id AND f.acknowledged=0)")
        if filters.get("applications") == "1":
            clauses.append("(j.applied_at IS NOT NULL OR j.status IN ('PREPARING','READY_FOR_REVIEW',"
                           "'SUBMISSION_UNKNOWN','FAILED'))")
        if filters.get("min_score"):
            clauses.append("j.score>=?")
            args.append(self._integer(filters["min_score"], 0, 100))
        if filters.get("run"):
            clauses.append("EXISTS(SELECT 1 FROM run_jobs r WHERE r.job_id=j.id AND r.run_id=?)")
            args.append(self._integer(filters["run"], 1, 2**63 - 1))
        field = DATE_FIELDS.get(filters.get("date_field", "discovered"))
        if not field:
            raise InputError("Choose a valid date field.")
        if filters.get("unknown_date") == "1":
            clauses.append(f"j.{field} IS NULL")
        else:
            bounds = date_bounds(filters.get("period", "all"), filters.get("from", ""),
                                 filters.get("to", ""), self.clock())
            if bounds:
                clauses.append(f"j.{field}>=? AND j.{field}<?")
                args.extend(bounds)
        return " AND ".join(clauses), args

    def _integer(self, value, minimum, maximum):
        try:
            if type(value) not in {str, int}:
                raise ValueError
            value = int(value)
            if minimum <= value <= maximum:
                return value
        except (ValueError, TypeError):
            pass
        raise InputError("Choose a number within the allowed range.")

    def list_jobs(self, filters, demo, export=False):
        where, args = self._query(filters, demo)
        order = SORTS.get(filters.get("sort"), SORTS["newest"])
        if filters.get("sort") in {"date_asc", "date_desc"}:
            field = DATE_FIELDS[filters.get("date_field", "discovered")]
            direction = "ASC" if filters["sort"] == "date_asc" else "DESC"
            order = f"j.{field} IS NULL, j.{field} {direction}, j.id {direction}"
        page = self._integer(filters.get("page", "1"), 1, 1_000_000)
        size = filters.get("page_size", "10")
        if size not in {"10", "20", "50", "all"}:
            raise InputError("Choose 10, 20, 50, or All jobs per page.")
        page_size = 0 if size == "all" else int(size)
        if not page_size:
            page = 1
        limit = "" if export or not page_size else f" LIMIT {page_size} OFFSET {(page - 1) * page_size}"
        fields = ("j.id,j.employer,j.title,j.country,j.city,j.provider,j.url,j.requisition,j.posted_at,j.posted_date,"
                  "j.discovered_at,j.checked_at,j.applied_at,j.interview_at,j.updated_at,j.updated_date,"
                  "j.sponsorship,j.score,j.status,j.channel")
        with self.connection() as db:
            db.execute("BEGIN")
            rows = db.execute(f"""SELECT {fields},
                (SELECT f.code FROM flags f WHERE f.job_id=j.id AND f.acknowledged=0 ORDER BY f.id LIMIT 1) flag,
                COALESCE((SELECT NULLIF(json_extract(a.payload,'$.reason'),'') FROM applications a WHERE a.job_id=j.id),
                         (SELECT f.explanation FROM flags f WHERE f.job_id=j.id AND f.acknowledged=0 ORDER BY f.id LIMIT 1),
                         (SELECT json_extract(p.content,'$.reason') FROM packages p WHERE p.job_id=j.id ORDER BY p.id DESC LIMIT 1),
                         json_extract(j.evaluation,'$.priority')) reason
                FROM jobs j WHERE {where} ORDER BY {order}{limit}""", args).fetchall()
            count = db.execute(f"SELECT count(*) FROM jobs j WHERE {where}", args).fetchone()[0]
            counts = dict.fromkeys(COUNTER_STATES, 0)
            counts.update(dict(db.execute(f"SELECT status,count(*) FROM jobs j WHERE {where} GROUP BY status", args)))
            counts.update(
                discovered=count,
                evaluated=db.execute(f"SELECT count(*) FROM jobs j WHERE {where} AND j.evaluation IS NOT NULL", args).fetchone()[0],
                prepared=db.execute(f"SELECT count(*) FROM jobs j WHERE {where} AND EXISTS("
                                    "SELECT 1 FROM packages p WHERE p.job_id=j.id)", args).fetchone()[0],
                submitted=db.execute(f"SELECT count(*) FROM jobs j WHERE {where} AND j.applied_at IS NOT NULL",
                                     args).fetchone()[0],
            )
            breakdown = {field: [dict(row) for row in db.execute(
                f"SELECT j.{field} label,count(*) value FROM jobs j WHERE {where} GROUP BY j.{field} "
                "ORDER BY value DESC,label", args)] for field in ("country", "provider")}
        return {"jobs": [dict(row) for row in rows], "total": count, "page": page, "page_size": page_size,
                "counts": counts, "breakdown": breakdown}

    def get_job(self, db, job_id, demo):
        job = db.execute("SELECT * FROM jobs WHERE id=? AND demo=?", (job_id, int(demo))).fetchone()
        if not job:
            raise LookupError
        return job

    def detail(self, job_id, demo):
        with self.connection() as db:
            db.execute("BEGIN")
            job = dict(self.get_job(db, job_id, demo))
            job["evaluation"] = json.loads(job["evaluation"]) if job["evaluation"] else None
            for table, order in (("snapshots", "id DESC"), ("events", "id"), ("flags", "id"), ("evidence", "id")):
                job[table] = [dict(row) for row in db.execute(f"SELECT * FROM {table} WHERE job_id=? ORDER BY {order}",
                                                             (job_id,))]
            for row in job["snapshots"]:
                row["payload"] = json.loads(row["payload"])
            for row in job["events"]:
                row["details"] = json.loads(row["details"])
            job["packages"] = [dict(row) for row in db.execute(
                "SELECT id,created_at,mode,approved,snapshot_id FROM packages WHERE job_id=? ORDER BY id DESC", (job_id,))]
            application = db.execute("SELECT evidence,recorded_at,outcome,package_id FROM applications WHERE job_id=?",
                                     (job_id,)).fetchone()
            job["application"] = dict(application) if application else None
            return job

    def seed_demo(self):
        for title, employer, req, text in (
            ("Senior Frontend Engineer", "Example Harbour", "DEMO-101",
             "Build accessible JavaScript, HTML and CSS interfaces. We provide work visa sponsorship for this role."),
            ("Frontend Developer", "Example Cedar", "DEMO-102",
             "Required: 5 years of commercial React and TypeScript experience. No visa sponsorship is available."),
            ("UI Engineer", "Example Ridge", "DEMO-103",
             "Build accessible interfaces with CSS. Relocation assistance may be available."),
        ):
            self.import_job({"title": title, "employer": employer, "requisition": req, "country": "United Kingdom",
                             "city": "Example City", "posted_date": self.clock().astimezone(LOCAL).date().isoformat(),
                             "description": text, "employer_verified": True, "evidence_reviewed": True}, True)
