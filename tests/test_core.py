import json
import tempfile
import threading
import unittest
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from agent.core import ROOT, Conflict, date_bounds, job_date
from agent.server import LocalServer
from agent.store import Store


NOW = datetime(2026, 12, 1, 20, tzinfo=UTC)
JOB = {
    "employer": "Example Birch", "title": "Senior Frontend Developer", "country": "United Kingdom",
    "city": "Example City", "description": "  JavaScript and CSS.\n\n  Original spacing.\n",
    "url": "https://example.com/jobs/FE-1?utm_source=board", "requisition": "FE-1", "posted_date": "2026-12-01",
}


def disposable_workspace():
    parent = ROOT / "data"
    parent.mkdir(exist_ok=True)
    return tempfile.TemporaryDirectory(dir=parent)


class LocalTest(unittest.TestCase):
    def setUp(self):
        self.temp = disposable_workspace()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "jobs.sqlite3", clock=lambda: NOW)

    def test_snapshot_dedupe_and_restart(self):
        first = self.store.import_job(JOB)
        again = self.store.import_job(JOB)
        alias = self.store.import_job(JOB | {"url": "https://jobs.example.com/another", "provider": "lever"})
        changed = self.store.import_job(JOB | {"description": "Updated", "updated_date": "2026-12-02"})
        self.assertEqual([first["id"]] * 4, [entry["id"] for entry in (first, again, alias, changed)])
        self.assertFalse(again["snapshot_added"])
        restored = Store(self.store.path)
        result = restored.detail(first["id"], False)
        self.assertEqual(result["snapshots"][-1]["payload"]["description"], JOB["description"])
        self.assertEqual(len(result["snapshots"]), 3)
        self.assertEqual(restored.list_jobs({"provider": "lever"}, False)["total"], 1)
        self.assertEqual(restored.list_jobs({"period": "custom", "from": "2026-12-01", "to": "2026-12-01",
                                             "date_field": "posted"}, False)["total"], 1)
        with self.assertRaises(Conflict):
            restored.import_job(JOB | {"requisition": "FE-2"})

    def test_demo_isolation_and_dates(self):
        self.store.seed_demo()
        self.store.seed_demo()
        self.assertEqual(self.store.list_jobs({}, True)["total"], 3)
        self.assertEqual(self.store.list_jobs({}, False)["total"], 0)
        self.assertEqual(date_bounds("today", now=NOW), ("2026-12-01T18:30:00Z", "2026-12-02T18:30:00Z"))
        self.assertEqual(job_date("2026-12-01T14:00:00+01:00"), "2026-12-01T13:00:00Z")

    def test_date_sort_page_sizes_and_multiple_job_sites(self):
        providers = ["linkedin", "lever", "indeed"]
        for i in range(1, 26):
            self.store.import_job(JOB | {"requisition": str(i), "url": f"https://example.com/jobs/{i}",
                                         "provider": providers[(i - 1) % len(providers)],
                                         "posted_date": f"2026-11-{i:02}" if i < 25 else ""})
        for size, expected in (("10", 10), ("20", 20), ("50", 25), ("all", 25)):
            self.assertEqual(len(self.store.list_jobs({"page_size": size}, False)["jobs"]), expected)
        self.assertEqual(len(self.store.list_jobs({"page": "3"}, False)["jobs"]), 5)
        filters = {"provider": ["linkedin", "indeed"], "date_field": "posted", "page_size": "all"}
        ascending = self.store.list_jobs(filters | {"sort": "date_asc"}, False)["jobs"]
        descending = self.store.list_jobs(filters | {"sort": "date_desc"}, False)["jobs"]
        self.assertEqual({job["provider"] for job in ascending}, {"linkedin", "indeed"})
        self.assertEqual(ascending[0]["requisition"], "1")
        self.assertEqual(descending[0]["requisition"], "24")
        self.assertEqual(ascending[-1]["requisition"], "25")
        self.assertEqual(descending[-1]["requisition"], "25")

    def test_loopback_origin_and_static_routes(self):
        with LocalServer(self.store, 0) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                self.assertEqual(server.server_address[0], "127.0.0.1")
                with urlopen(server.origin, timeout=3) as response:
                    self.assertIn(b"Job Apply Agent", response.read())
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                with self.assertRaises(HTTPError) as invalid:
                    urlopen(Request(server.origin + "/api/workspace", headers={"Host": "example.org"}), timeout=3)
                self.assertEqual(invalid.exception.code, 403)
                with self.assertRaises(HTTPError) as file:
                    urlopen(server.origin + "/private/profile/application-answers.json", timeout=3)
                self.assertEqual(file.exception.code, 404)
                request = Request(server.origin + "/api/jobs", data=json.dumps(JOB).encode(),
                                  headers={"Content-Type": "application/json", "Origin": server.origin})
                with self.assertRaises(HTTPError) as header:
                    urlopen(request, timeout=3)
                self.assertEqual(header.exception.code, 403)
                request.add_header("X-CSRF-Token", server.token)
                with urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 201)
                with urlopen(server.origin + "/api/export.json", timeout=3) as response:
                    exported = json.load(response)
                    self.assertEqual(exported[0]["id"], 1)
                    self.assertNotIn("description", exported[0])
            finally:
                server.shutdown()
                worker.join()
