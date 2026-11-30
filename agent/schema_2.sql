CREATE TABLE screening_revisions (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    captured_at TEXT NOT NULL,
    content TEXT NOT NULL,
    hash TEXT NOT NULL,
    UNIQUE(job_id, hash)
);
