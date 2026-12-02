import json
import re
from datetime import date, timedelta
from pathlib import Path

from .core import ROOT, InputError, norm
from .evaluation import production_skills


DATE = r"\d{1,2}\s+[A-Za-z]+\s+\d{4}"
DATE_RANGE = rf"{DATE}\s*[–—-]\s*{DATE}"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def profile_table(markdown):
    return {norm(match[1]): match[2].strip().replace("**", "")
            for match in re.finditer(r"(?m)^\|[^\S\n]*([^|\n]+?)\|[^\S\n]*([^|\n]+?)\|[^\S\n]*$", markdown)}


def role_entries(fields):
    current = re.match(rf"(.+?),\s*official role\s+(.+?),\s*(?:\w+\s+)?({DATE})\b",
                       fields.get("current employer", ""), re.I)
    former = re.match(rf"(.+?),\s*{DATE_RANGE}\s*;\s*(.*)", fields.get("previous employer", ""), re.I)
    if not current or not former:
        raise InputError("Verify the official roles and employment dates in the private profile.")
    previous_roles = re.sub(r"^.*?(?:\s[-–—:]\s|:\s)", "", former[2], count=1)
    roles = re.findall(rf"(?:^|,\s*)([^(),;]+?)\s*\(({DATE_RANGE})\)", previous_roles, re.I)
    if not roles:
        raise InputError("Verify the earlier roles and dates in the private profile.")
    return [{"employer": current[1], "title": current[2], "dates": f"{current[3]} – Present"}] + [
        {"employer": former[1], "title": title.strip(), "dates": dates} for title, dates in reversed(roles)
    ]


def employment_experience(roles, today):
    def parse(value):
        day, month, year = value.split()
        return date(int(year), MONTHS.index(month[:3].title()) + 1, int(day))

    periods = []
    try:
        for role in roles:
            start, end = re.split(r"\s*[–—-]\s*", role["dates"], maxsplit=1)
            start = parse(start)
            end = today if end.casefold() == "present" else parse(end) + timedelta(days=1)
            if start > today or start > end or end > today + timedelta(days=1):
                raise ValueError
            periods.append((start, min(end, today)))
    except (KeyError, ValueError, OverflowError) as exc:
        raise InputError("Verify the employment dates in the private profile.") from exc
    if not periods:
        raise InputError("Verify the employment dates in the private profile.")
    periods.sort()
    first, end = periods[0]
    days = (end - first).days
    for start, finish in periods[1:]:
        days += max(0, (finish - max(start, end)).days)
        end = max(end, finish)
    adjusted = first + timedelta(days=days)
    completed = adjusted.year - first.year - ((adjusted.month, adjusted.day) < (first.month, first.day))
    return {"days": days, "years": completed, "as_of": today.isoformat()}


class Profile:
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else ROOT / "private" / "profile"

    def inputs(self):
        try:
            files = [self.directory / name for name in ("candidate-profile.md", "application-answers.json")]
            if (self.directory.is_symlink() or self.directory.is_junction()
                    or self.directory.parent.is_symlink() or self.directory.parent.is_junction()
                    or any(path.is_symlink() or path.stat().st_size > 1_000_000 for path in files)):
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

    def facts(self, demo=False, *, today=None):
        if demo:
            return {"production": ["JavaScript", "HTML", "CSS", "Accessibility", "Responsive design"],
                    "years": 6, "needs_sponsor": lambda country: norm(country) not in {"india", "in"},
                    "available": True}
        try:
            markdown, answers = self.inputs()
        except InputError:
            return {"production": [], "years": None, "needs_sponsor": lambda country: False, "available": False}
        skills = production_skills(markdown)
        fields = profile_table(markdown)
        headline = re.match(r"(\d{1,2})\s*\+?\s+years?\b", fields.get("experience", ""), re.I)
        try:
            experience = employment_experience(role_entries(fields), today or date.today())
        except InputError:
            experience = None
        authorized = {norm(item) for item in answers["work_authorised_countries"]}
        if authorized.intersection({"india", "in", "ind"}):
            authorized.update({"india", "in", "ind"})
        return {"production": skills, "years": experience["years"] if experience else None,
                "experience": experience, "headline_years": int(headline[1]) if headline else None,
                "available": bool(skills), "notice": answers.get("notice_period_days"),
                "personal_agent": bool(re.search(r"(?im)^- The personal AI-powered job application agent is owner-confirmed\.", markdown)),
                "needs_sponsor": lambda country: answers["overseas_sponsorship_required"] and norm(country) not in authorized}
