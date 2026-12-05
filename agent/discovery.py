import html
import json
import re
import threading
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .core import LOCAL, ROOT, Conflict, InputError, json_text, load_config, norm, stamp, text_field, web_url


LEVER_POLICY = "https://github.com/lever/postings-api"
ACTIVE = ("RUNNING", "PAUSED")


class ProviderStop(InputError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class PostingText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "div", "li", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def board_permission(raw, today):
    if not isinstance(raw, dict) or raw.get("public_read_approved") is not True:
        raise InputError("A Lever board needs documented owner review and permission.")
    board = {key: text_field(raw, key, limit, required=True) for key, limit in (
        ("site", 100), ("employer", 300), ("country", 300), ("region", 10),
        ("employer_careers_url", 2048), ("permission_url", 2048), ("checked_on", 10),
    )}
    try:
        if (board["region"] not in {"global", "eu"}
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}", board["site"])
                or date.fromisoformat(board["checked_on"]) > today):
            raise ValueError
        for key in ("employer_careers_url", "permission_url"):
            if not web_url(board[key]).startswith("https://"):
                raise ValueError
    except ValueError as exc:
        raise InputError("The Lever board permission entry is invalid.") from exc
    locations = raw.get("locations", [])
    if (not isinstance(locations, list) or len(locations) > 50
            or any(not isinstance(value, str) or not norm(value) or len(value) > 300 for value in locations)):
        raise InputError("The Lever board location scope is invalid.")
    if locations:
        board["locations"] = [norm(value) for value in locations]
    return board | {"id": board["region"] + ":" + board["site"], "terms": LEVER_POLICY}


class LeverReader:
    def __init__(self, opener=None):
        self.opener = opener or build_opener(ProxyHandler({}), NoRedirect()).open

    def read(self, board, active):
        host = "api.eu.lever.co" if board["region"] == "eu" else "api.lever.co"
        path = f"https://{host}/v0/postings/{quote(board['site'], safe='')}?mode=json"
        request = Request(path, headers={"Accept": "application/json", "User-Agent": "Job-Apply-Agent/1.0"})
        for attempt in range(2):
            if not active():
                raise Conflict("Run paused or stopped.")
            try:
                with self.opener(request, timeout=8) as response:
                    if response.geturl() != path:
                        raise ProviderStop("The provider redirected the request.")
                    if response.headers.get_content_type() != "application/json":
                        raise ProviderStop("The provider returned an unexpected page or access challenge.")
                    raw = response.read(15_000_001)
                    if len(raw) > 15_000_000:
                        raise ProviderStop("The provider response exceeded the size limit.")
                break
            except HTTPError as exc:
                if exc.code == 403 or exc.code == 429:
                    raise ProviderStop("The provider denied or rate-limited access.") from exc
                if exc.code in {401, 404, 410}:
                    raise ProviderStop("The employer board is closed, unavailable, or requires login.") from exc
                if 300 <= exc.code < 400:
                    raise ProviderStop("The provider redirected the request.") from exc
                if attempt or exc.code not in {502, 503, 504}:
                    raise ProviderStop("The provider read failed.") from exc
            except (URLError, TimeoutError) as exc:
                if attempt:
                    raise ProviderStop("The provider did not respond within the retry limit.") from exc
        try:
            postings = json.loads(raw)
            if not isinstance(postings, list):
                raise ValueError
        except (ValueError, UnicodeError) as exc:
            raise ProviderStop("The provider response could not be read.") from exc
        for item in postings:
            entry = self.posting(board, item)
            if entry:
                yield entry

    def posting(self, board, item):
        if not isinstance(item, dict):
            return None
        requisition, title, posted_url = (item.get(key) for key in ("id", "text", "hostedUrl"))
        if not all(isinstance(value, str) and value for value in (requisition, title, posted_url)):
            return None
        if not re.fullmatch(r"[a-zA-Z0-9-]{1,150}", requisition):
            return None
        host = "jobs.eu.lever.co" if board["region"] == "eu" else "jobs.lever.co"
        if posted_url != f"https://{host}/{board['site']}/{requisition}":
            return None
        components = [value for value in (item.get("descriptionPlain"), item.get("additionalPlain"))
                      if isinstance(value, str)]
        if isinstance(item.get("lists"), list):
            for group in item["lists"]:
                if not isinstance(group, dict):
                    continue
                parser = PostingText()
                if isinstance(group.get("content"), str):
                    parser.feed(group["content"])
                paragraph = "".join(parser.parts)
                components.append("\n".join(part for part in (group.get("text"), paragraph)
                                            if isinstance(part, str) and part.strip()))
        categories = item.get("categories")
        location = categories.get("location", "") if isinstance(categories, dict) else ""
        if not isinstance(location, str):
            location = ""
        if board.get("locations") and norm(location) not in board["locations"]:
            return None
        return {"employer": board["employer"], "country": board["country"], "title": html.unescape(title),
                "requisition": requisition, "provider": "lever", "url": posted_url,
                "description": "\n\n".join(components), "employer_verified": True,
                "evidence_reviewed": False, "city": "", "source_location": location}


class Runs:
    def __init__(self, store, permission_file=None, reader=None, prepare=None):
        self.store = store
        self.permission_file = permission_file or ROOT / "private" / "provider-permissions.local.json"
        self.reader = reader or LeverReader()
        self.prepare = prepare
        self.use_reviewed_defaults = permission_file is None
        self.countries = load_config("countries")
        self.keywords = load_config("keywords")
        self.roles = self.keywords["roles"] + self.keywords["secondary_roles"]
        self.workers = {}
        self.closing = False
        self.lock = threading.Lock()
        self.wake = threading.Event()
        with self.store.connection(write=True) as db:
            self.expire(db)
            db.execute("UPDATE runs SET status='PAUSED',updated_at=? WHERE status='RUNNING'", (self.store.now(),))
            db.execute("UPDATE run_tasks SET status='PENDING' WHERE status='READING' AND run_id IN "
                       "(SELECT id FROM runs WHERE status='PAUSED')")

    def options(self):
        if not self.store.providers.get("lever", {}).get("read"):
            return {"boards": [], "notice": "Lever reading is disabled by the provider registry."}
        try:
            if self.permission_file.is_symlink():
                raise InputError("The provider permission file must be local to the project.")
            entries = json.loads(self.permission_file.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            entries = load_config("agent-boards") if self.use_reviewed_defaults else []
        except (ValueError, OSError):
            return {"boards": [], "notice": "The Lever permissions file is invalid. Review provider configuration."}
        if not isinstance(entries, list):
            return {"boards": [], "notice": "The Lever permissions file needs a list of reviewed employer boards."}
        boards, invalid = {}, False
        for entry in entries:
            try:
                board = board_permission(entry, self.store.clock().astimezone(LOCAL).date())
                if norm(board["country"]) in {norm(country) for country in self.countries["excluded"]}:
                    continue
                if board["id"] in boards:
                    invalid = True
                boards[board["id"]] = board
            except InputError:
                invalid = True
        return {"boards": [] if invalid else list(boards.values()),
                "notice": "Review incomplete or duplicated permissions." if invalid else ""}

    def select(self, data, key, options, default=()):
        values = data.get(key, list(default))
        if (not isinstance(values, list) or any(not isinstance(item, str) or item not in options for item in values)
                or len(values) != len(set(values))):
            raise InputError(f"Choose valid {key.replace('_', ' ')}.")
        return values

    def scope(self, data):
        providers = self.select(data, "providers", self.store.providers, ["linkedin"])
        countries = self.select(data, "countries", self.countries["priority"] + self.countries["additional"],
                                self.countries["priority"] + self.countries["additional"])
        roles = self.select(data, "roles", self.roles, self.roles)
        boards = {board["id"]: board for board in self.options()["boards"] if "lever" in providers}
        chosen = self.select(data, "boards", boards)
        if not countries or not roles or not providers:
            raise InputError("Choose at least one source, country and role.")
        if any(boards[key]["country"] not in countries for key in chosen):
            raise InputError("Choose employer boards inside the selected country scope.")
        minutes = self.store._integer(data.get("minutes", self.store.preferences["run_minutes"]), 1, 720)
        providers.sort(key=lambda source: self.store.providers[source]["priority"])
        return {"mode": "dry-run", "providers": providers, "countries": countries, "roles": roles,
                "minutes": minutes, "submission_cap": 0, "boards": [boards[key] for key in chosen],
                "domains": sorted({"api.eu.lever.co" if boards[key]["region"] == "eu" else "api.lever.co"
                                   for key in chosen})}

    def expire(self, db):
        now = self.store.now()
        db.execute("UPDATE runs SET status='TIMED_OUT',updated_at=?,ended_at=? "
                   "WHERE status IN ('RUNNING','PAUSED') AND deadline<=?", (now, now, now))

    def agent_scope(self):
        priority = set(self.countries["priority"])
        boards = sorted(self.options()["boards"], key=lambda board: board["country"] not in priority)
        return {"mode": "agent", "providers": ["lever"],
                "countries": list(dict.fromkeys(board["country"] for board in boards)),
                "roles": self.roles, "minutes": 60, "submission_cap": 0, "boards": boards,
                "domains": sorted({"api.eu.lever.co" if board["region"] == "eu" else "api.lever.co" for board in boards})}

    def start(self, demo, data, *, resume_hash=None):
        if data.get("approved") is not True:
            raise InputError("Review and approve the run scope.")
        autonomous = resume_hash is not None
        scope = self.agent_scope() if autonomous else self.scope(data)
        if autonomous:
            if demo or not scope["boards"]:
                raise InputError("Start Agent needs a reviewed public employer board in the live workspace.")
            loaded = [board["id"] for board in scope["boards"]]
            if data.get("boards") != loaded:
                raise Conflict("The reviewed board list changed. Refresh the run scope before starting.")
            scope["resume_hash"] = resume_hash
        if demo and scope["boards"]:
            raise InputError("Demo runs use local data only.")
        with self.store.connection(write=True) as db:
            self.expire(db)
            if db.execute("SELECT 1 FROM runs WHERE status IN ('RUNNING','PAUSED')").fetchone():
                raise Conflict("A run is already active. Stop it or resume it.")
            index = db.execute("SELECT count(*) FROM runs WHERE demo=?", (int(demo),)).fetchone()[0]
            country_list, roles, providers = (scope[key] for key in ("countries", "roles", "providers"))
            def tiered(values, primary):
                for group in ([v for v in values if v in primary], [v for v in values if v not in primary]):
                    if group:
                        offset = index % len(group)
                        yield group[offset:] + group[:offset]
            phrases = self.keywords["sponsorship"]
            now = self.store.now()
            deadline = stamp(self.store.clock() + timedelta(minutes=scope["minutes"]))
            run_id = db.execute("INSERT INTO runs(demo,status,start_at,deadline,updated_at,scope) VALUES(?,?,?,?,?,?)",
                                (int(demo), "RUNNING", now, deadline, now, json_text(scope))).lastrowid
            tasks = [{"kind": "lever", "provider": "lever", "country": board["country"], "board": board,
                      "roles": scope["roles"], "not_before": stamp(self.store.clock() + timedelta(minutes=offset))}
                     for offset in (range(0, 60, 15) if autonomous else (0,)) for board in scope["boards"]]
            if not autonomous:
                for countries in tiered(country_list, self.countries["priority"]):
                    for role_group in tiered(roles, self.keywords["roles"]):
                        for role_index, role in enumerate(role_group):
                            for country_index, country in enumerate(countries):
                                term = phrases[(index + role_index + country_index) % len(phrases)]
                                for provider in providers:
                                    for variant in (f'"{role}" {country}', f'"{role}" "{term}" {country}'):
                                        tasks.append({"kind": "manual", "provider": provider, "country": country,
                                                      "keyword": role, "query": variant})
            db.executemany("INSERT INTO run_tasks(run_id,position,task) VALUES(?,?,?)",
                           ((run_id, i, json_text(task)) for i, task in enumerate(tasks)))
        if scope["boards"]:
            self.launch_worker(run_id)
        return {"id": run_id}

    def get(self, demo):
        with self.store.connection(write=True) as db:
            self.expire(db)
            rows = db.execute("SELECT * FROM runs WHERE demo=? ORDER BY id DESC LIMIT 15", (int(demo),)).fetchall()
            runs = []
            for row in rows:
                run_id = row["id"]
                counts = dict(db.execute("SELECT status,count(*) FROM run_tasks WHERE run_id=? GROUP BY status",
                                         (run_id,)))
                task = db.execute("""
                    SELECT position,task,status,detail FROM run_tasks WHERE run_id=? AND status IN ('PENDING','READING')
                    ORDER BY position LIMIT 1
                    """, (run_id,)).fetchone()
                jobs = dict(db.execute("""
                    SELECT j.status,count(*) FROM run_jobs r JOIN jobs j ON j.id=r.job_id
                    WHERE r.run_id=? GROUP BY j.status
                    """, (run_id,)))
                coverage = {}
                last_scan = None
                if not runs:
                    for item in db.execute("SELECT task,status,detail FROM run_tasks WHERE run_id=? AND status!='PENDING' ORDER BY position",
                                           (run_id,)):
                        task_data = json.loads(item["task"])
                        key = f"{task_data['provider']} · {task_data['country']}"
                        summary = coverage.setdefault(key, {"checked": 0, "blocked": 0, "skipped": 0, "errors": []})
                        state = item["status"].lower()
                        if state in summary:
                            summary[state] += 1
                        if item["detail"] and item["status"] == "BLOCKED":
                            summary["errors"].append(item["detail"])
                        if task_data["kind"] == "lever" and item["detail"] and item["status"] == "CHECKED":
                            last_scan = {"employer": task_data["board"]["employer"], "detail": item["detail"],
                                         "scheduled_at": task_data.get("not_before", row["start_at"])}
                runs.append(dict(row) | {"scope": json.loads(row["scope"]), "counts": counts, "jobs": jobs,
                                        "coverage": coverage, "last_scan": last_scan, "next_task": dict(task) | {
                                            "task": json.loads(task["task"])} if task else None})
            active = db.execute("SELECT id FROM runs WHERE status IN ('RUNNING','PAUSED')").fetchone()
            return {"runs": runs, "active_id": active["id"] if active else None,
                    "now": self.store.now(), "options": self.options() if not demo else {"boards": [], "notice": ""},
                    "roles": self.roles}

    def current(self):
        with self.store.connection(write=True) as db:
            self.expire(db)
            row = db.execute("SELECT id,demo,status,deadline FROM runs WHERE status IN ('RUNNING','PAUSED')").fetchone()
        return {"active_id": row["id"] if row else None, "demo": bool(row["demo"]) if row else False,
                "status": row["status"] if row else None, "deadline": row["deadline"] if row else None,
                "now": self.store.now()}

    def action(self, demo, data):
        action = data.get("action")
        run_id = self.store._integer(data.get("id"), 1, 2**63 - 1)
        result = {"id": run_id}
        with self.store.connection(write=True) as db:
            self.expire(db)
            row = db.execute("SELECT * FROM runs WHERE id=? AND demo=?", (run_id, int(demo))).fetchone()
            if not row:
                raise LookupError
            status = row["status"]
            now = self.store.now()
            if action == "pause" and status == "RUNNING":
                db.execute("UPDATE runs SET status='PAUSED',updated_at=? WHERE id=?", (now, run_id))
            elif action == "resume" and status == "PAUSED":
                db.execute("UPDATE runs SET status='RUNNING',updated_at=? WHERE id=?", (now, run_id))
            elif action == "stop" and status in ACTIVE:
                db.execute("UPDATE runs SET status='STOPPED',updated_at=?,ended_at=? WHERE id=?", (now, now, run_id))
            elif action in {"checked", "skip"} and status == "RUNNING":
                pos = self.store._integer(data.get("position"), 0, 2**31 - 1)
                task = db.execute("SELECT * FROM run_tasks WHERE run_id=? AND position=? AND status='PENDING'",
                                  (run_id, pos)).fetchone()
                if not task or json.loads(task["task"])["kind"] != "manual":
                    raise Conflict("The manual search task is unavailable.")
                db.execute("UPDATE run_tasks SET status=? WHERE run_id=? AND position=?",
                           ("CHECKED" if action == "checked" else "SKIPPED", run_id, pos))
                db.execute("UPDATE runs SET updated_at=? WHERE id=?", (now, run_id))
                self.finish(db, run_id)
            else:
                raise Conflict("This action is unavailable for the current run status.")
        self.wake.set()
        if action == "resume" and json.loads(row["scope"])["boards"]:
            self.launch_worker(run_id)
        return result

    def finish(self, db, run_id):
        if not db.execute("SELECT 1 FROM run_tasks WHERE run_id=? AND status IN ('PENDING','READING')",
                          (run_id,)).fetchone():
            db.execute("UPDATE runs SET status='COMPLETED',updated_at=?,ended_at=? WHERE id=? AND status='RUNNING'",
                       (self.store.now(), self.store.now(), run_id))

    def launch_worker(self, run_id):
        with self.lock:
            if self.closing or run_id in self.workers:
                return
            worker = threading.Thread(target=self.work, args=(run_id,), daemon=True)
            self.workers[run_id] = worker
            worker.start()

    def close(self):
        with self.lock:
            self.closing = True
            workers = list(self.workers.values())
        with self.store.connection(write=True) as db:
            db.execute("UPDATE runs SET status='PAUSED',updated_at=? WHERE status='RUNNING'", (self.store.now(),))
        self.wake.set()
        for worker in workers:
            worker.join(timeout=20)

    def active(self, run_id):
        with self.store.connection() as db:
            return bool(db.execute("SELECT 1 FROM runs WHERE id=? AND status='RUNNING' AND deadline>?",
                                   (run_id, self.store.now())).fetchone())

    def work(self, run_id):
        try:
            while True:
                with self.store.connection(write=True) as db:
                    self.expire(db)
                    row = db.execute("SELECT * FROM runs WHERE id=? AND status='RUNNING'", (run_id,)).fetchone()
                    if not row:
                        return
                    scope = json.loads(row["scope"])
                    task = db.execute("""
                        SELECT * FROM run_tasks WHERE run_id=? AND status='PENDING'
                        AND json_extract(task,'$.kind')='lever'
                        AND COALESCE(json_extract(task,'$.not_before'),'')<=? ORDER BY position LIMIT 1
                        """, (run_id, self.store.now())).fetchone()
                    if not task:
                        if scope["mode"] != "agent":
                            self.finish(db, run_id)
                            return
                    else:
                        db.execute("UPDATE run_tasks SET status='READING' WHERE run_id=? AND position=?",
                                   (run_id, task["position"]))
                if not task:
                    self.wake.wait(1)
                    self.wake.clear()
                    continue
                task_data = json.loads(task["task"])
                board = task_data["board"]
                state, detail = self.read_board(run_id, board, task_data.get("roles", self.roles),
                                                scope.get("resume_hash"))
                with self.store.connection(write=True) as db:
                    db.execute("UPDATE run_tasks SET status=?, detail=? WHERE run_id=? AND position=?",
                               (state, detail, run_id, task["position"]))
                    if state == "BLOCKED":
                        db.execute("""
                            UPDATE run_tasks SET status='BLOCKED',detail=? WHERE run_id=? AND status='PENDING'
                            AND json_extract(task,'$.kind')='lever'
                            """, ("Paused further Lever reads after a provider stop.", run_id))
                    db.execute("UPDATE runs SET updated_at=? WHERE id=?", (self.store.now(), run_id))
        finally:
            # Resume can race a worker leaving after a pause.
            with self.lock:
                resume = False
                if not self.closing and self.active(run_id):
                    with self.store.connection() as db:
                        resume = bool(db.execute("SELECT 1 FROM run_tasks WHERE run_id=? AND status='PENDING' "
                                                 "AND json_extract(task,'$.kind')='lever'", (run_id,)).fetchone())
                self.workers.pop(run_id, None)
            if resume:
                self.launch_worker(run_id)

    def read_board(self, run_id, board, roles, resume_hash=None):
        if board not in self.options()["boards"]:
            return "BLOCKED", "The employer board permission changed or was removed."
        count = 0
        read = 0
        rejected = 0
        normalized = [norm(role).replace("front end", "frontend") for role in roles]
        try:
            for entry in self.reader.read(board, lambda: self.active(run_id)):
                if not self.active(run_id):
                    raise Conflict("Run paused or stopped.")
                read += 1
                title = norm(entry["title"]).replace("front end", "frontend")
                if any(f" {role} " in f" {title} " or set(role.split()).issubset(title.split()) for role in normalized):
                    try:
                        record = self.store.import_job(entry, run_id=run_id, trusted_public_board=resume_hash is not None)
                    except InputError:
                        if not self.active(run_id):
                            raise Conflict("Run paused or stopped.")
                        rejected += 1
                        continue
                    if resume_hash and self.prepare:
                        if not self.active(run_id):
                            raise Conflict("Run paused or stopped.")
                        self.prepare(record["id"], run_id, resume_hash)
                    count += 1
        except Conflict:
            return "PENDING", "Read interrupted. Existing imports are retained."
        except ProviderStop as exc:
            return "BLOCKED", str(exc)
        except InputError:
            return "BLOCKED", "A provider posting did not pass validation."
        except Exception:
            return "BLOCKED", "The local provider operation failed."
        detail = f"{read} postings read, {count} matched the selected roles."
        if rejected:
            detail += f" {rejected} postings had invalid or conflicting records."
        return "CHECKED", detail
