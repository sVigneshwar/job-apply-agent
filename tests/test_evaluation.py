import unittest
from pathlib import Path

from agent.evaluation import Evaluator, REGISTER_URL
from agent.profile import Profile
from agent.store import Store
from test_core import JOB, NOW, disposable_workspace


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = disposable_workspace()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "jobs.sqlite3", clock=lambda: NOW)
        self.store.evaluator = Evaluator(self.store, Profile(Path(self.temp.name) / "missing"))

    def job(self, jd, demo=True, **fields):
        entry = JOB | {"description": jd, "employer_verified": True, "evidence_reviewed": True} | fields
        return self.store.detail(self.store.import_job(entry, demo)["id"], demo)

    def test_evidence_and_role_gates(self):
        choice = self.job("We provide work visa sponsorship. Required: Next.js.\nBuild with JavaScript.")
        self.assertEqual(choice["sponsorship"], "CONFIRMED")
        self.assertEqual(choice["status"], "SKIPPED")
        self.assertIn("NEXTJS_REQUIRED", choice["evaluation"]["hard_exclusions"])
        self.assertEqual(choice["score"], sum(choice["evaluation"]["components"].values()))
        self.assertLessEqual(choice["score"], 100)
        choice = self.job("No visa sponsorship is available. Minimum 5 years of commercial React and TypeScript.",
                          requisition="FE-2", url="")
        self.assertEqual(choice["sponsorship"], "NO_SPONSORSHIP")
        self.assertIn("COMMERCIAL_REACT_REQUIRED", choice["evaluation"]["hard_exclusions"])
        self.assertIn("COMMERCIAL_TYPESCRIPT_REQUIRED", choice["evaluation"]["hard_exclusions"])

    def test_ambiguity_optional_skills_dates_and_confirmation(self):
        choice = self.job("Visa sponsorship may be available. React is nice to have.",
                          posted_date="", updated_date="2026-12-01")
        self.assertEqual(choice["sponsorship"], "UNKNOWN")
        self.assertEqual({item["code"] for item in choice["flags"]}, {"SPONSORSHIP_UNKNOWN", "JOB_DATE_UNKNOWN"})
        self.store.evaluator.add_evidence(choice["id"], True, {
            "url": "https://example.com/confirmation", "quote": "We provide visa sponsorship for this role.",
            "verified": True,
        })
        choice = self.store.detail(choice["id"], True)
        self.assertEqual(choice["sponsorship"], "CONFIRMED")
        stale = self.job("We provide visa sponsorship for this role.", requisition="FE-3", url="",
                         posted_date="2026-10-29", updated_date="2026-12-01")
        self.assertIn("JOB_STALE", [flag["code"] for flag in stale["flags"]])

    def test_official_register_is_only_employer_evidence(self):
        self.job("JavaScript delivery.", demo=False)
        register = "Organisation Name,Town/City,County,Type & Rating,Route\nExample Birch,Example City,,Worker (A rating),Skilled Worker\n"
        result = self.store.evaluator.import_register({"csv": register, "as_of": "2026-12-01"})
        self.assertEqual(result["imported"], 1)
        job = self.store.detail(1, False)
        self.assertEqual(job["sponsorship"], "POSSIBLE")
        self.assertEqual(job["evaluation"]["sponsorship_evidence"][0]["url"], REGISTER_URL)
        separate = self.job("Build interfaces.", title="UI Developer", demo=False,
                            url="", requisition="FE-4", city="Different City")
        self.assertEqual(separate["sponsorship"], "UNKNOWN")
