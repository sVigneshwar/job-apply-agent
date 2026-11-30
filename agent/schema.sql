CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    demo INTEGER NOT NULL CHECK(demo IN (0,1)),
    employer TEXT NOT NULL, title TEXT NOT NULL, country TEXT NOT NULL, city TEXT NOT NULL,
    employer_key TEXT NOT NULL, identity_key TEXT NOT NULL, req_key TEXT NOT NULL,
    requisition TEXT NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL,
    posted_at TEXT, posted_date TEXT, updated_at TEXT, updated_date TEXT, discovered_at TEXT NOT NULL,
    checked_at TEXT NOT NULL, applied_at TEXT, interview_at TEXT,
    status TEXT NOT NULL DEFAULT 'DISCOVERED', closed INTEGER NOT NULL DEFAULT 0,
    sponsorship TEXT NOT NULL DEFAULT 'UNKNOWN', score INTEGER CHECK(score BETWEEN 0 AND 100),
    evaluation TEXT, channel TEXT NOT NULL DEFAULT '',
    employer_verified INTEGER NOT NULL DEFAULT 0, evidence_reviewed INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    UNIQUE(id, demo)
);
CREATE INDEX jobs_search ON jobs(demo, status, discovered_at DESC);
CREATE INDEX jobs_identity ON jobs(demo, identity_key);
CREATE UNIQUE INDEX jobs_requisition ON jobs(demo, employer_key, req_key) WHERE req_key <> '';
CREATE TABLE aliases (
    demo INTEGER NOT NULL, canonical TEXT NOT NULL, job_id INTEGER NOT NULL,
    PRIMARY KEY(demo, canonical), FOREIGN KEY(job_id, demo) REFERENCES jobs(id, demo) ON DELETE CASCADE
);
CREATE TABLE snapshots (
    id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    captured_at TEXT NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL,
    payload TEXT NOT NULL, hash TEXT NOT NULL, UNIQUE(job_id, hash)
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    at TEXT NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL
);
CREATE TABLE flags (
    id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    origin TEXT NOT NULL, code TEXT NOT NULL, explanation TEXT NOT NULL, evidence TEXT NOT NULL,
    confidence TEXT NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL, acknowledged INTEGER NOT NULL DEFAULT 0,
    UNIQUE(job_id, origin, code)
);
CREATE TABLE sponsor_batches (
    id INTEGER PRIMARY KEY, as_of TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, imported_at TEXT NOT NULL
);
CREATE TABLE sponsors (
    batch_id INTEGER NOT NULL REFERENCES sponsor_batches(id) ON DELETE CASCADE,
    employer_key TEXT NOT NULL, employer TEXT NOT NULL, city TEXT NOT NULL, route TEXT NOT NULL, rating TEXT NOT NULL,
    PRIMARY KEY(batch_id, employer, city, route, rating)
);
CREATE INDEX sponsors_name ON sponsors(batch_id, employer_key);
CREATE TABLE evidence (
    id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, url TEXT NOT NULL, quote TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE profile_approval (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL);
CREATE TABLE packages (
    id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id), created_at TEXT NOT NULL,
    mode TEXT NOT NULL, content TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE artifacts (
    id INTEGER PRIMARY KEY, package_id INTEGER REFERENCES packages(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, hash TEXT NOT NULL, bytes BLOB NOT NULL
);
CREATE TABLE applications (
    job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
    package_id INTEGER REFERENCES packages(id), evidence TEXT NOT NULL, recorded_at TEXT NOT NULL,
    payload TEXT NOT NULL, outcome TEXT NOT NULL
);
CREATE TABLE runs (
    id INTEGER PRIMARY KEY, demo INTEGER NOT NULL, status TEXT NOT NULL, start_at TEXT NOT NULL,
    deadline TEXT NOT NULL, updated_at TEXT NOT NULL, ended_at TEXT, scope TEXT NOT NULL
);
CREATE UNIQUE INDEX one_active_run ON runs((1)) WHERE status IN ('RUNNING','PAUSED');
CREATE TABLE run_tasks (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE, position INTEGER NOT NULL,
    task TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING', detail TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(run_id, position)
);
CREATE TABLE run_jobs (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE, PRIMARY KEY(run_id, job_id)
);
