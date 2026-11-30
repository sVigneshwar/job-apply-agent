import json
import re
from pathlib import Path

from .core import ROOT, InputError, norm
from .evaluation import production_skills


class Profile:
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else ROOT / "private" / "profile"

    def inputs(self):
        try:
            files = [self.directory / name for name in ("candidate-profile.md", "application-answers.json")]
            if self.directory.is_symlink() or any(path.is_symlink() or path.stat().st_size > 1_000_000 for path in files):
                raise ValueError
            markdown = files[0].read_text(encoding="utf-8-sig")
            answers = json.loads(files[1].read_text(encoding="utf-8-sig"))
            authorized = answers["work_authorised_countries"]
            if (not isinstance(authorized, list) or any(not isinstance(item, str) for item in authorized)
                    or type(answers["overseas_sponsorship_required"]) is not bool):
                raise ValueError
            return markdown, answers
        except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
            raise InputError("The local profile or confirmed answers could not be loaded.") from exc

    def facts(self, demo=False):
        if demo:
            return {"production": ["JavaScript", "HTML", "CSS", "Accessibility", "Responsive design"],
                    "years": 6, "needs_sponsor": lambda country: norm(country) not in {"india", "in"},
                    "available": True}
        try:
            markdown, answers = self.inputs()
        except InputError:
            return {"production": [], "years": None, "needs_sponsor": lambda country: False, "available": False}
        skills = production_skills(markdown)
        summary = re.split(r"(?m)^### ", markdown, maxsplit=1)[0]
        experience = re.search(r"(?im)^.*?\b(?:experience|years)\b.*$", summary)
        years = (re.search(r"\b(\d{1,2})\s*\+?\s+years?\b", experience[0], re.I) if experience else None)
        authorized = {norm(item) for item in answers["work_authorised_countries"]}
        if authorized.intersection({"india", "in", "ind"}):
            authorized.update({"india", "in", "ind"})
        return {"production": skills, "years": int(years[1]) if years else None, "available": bool(skills),
                "needs_sponsor": lambda country: answers["overseas_sponsorship_required"] and norm(country) not in authorized}
