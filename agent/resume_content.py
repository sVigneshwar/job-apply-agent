import json
import re
from collections import Counter

from .core import InputError
from .evaluation import skills_in


DISPLAY_KEYWORDS = {
    "Accessibility": ("Web accessibility", r"\b(?:web accessibility|accessible (?:web|ui|front))"),
    "Responsive design": ("Responsive web design", r"\bresponsive (?:web design|web layouts|web interfaces)\b"),
    "Performance": ("Web performance", r"\b(?:web|frontend|page) performance\b"),
    "SEO": ("SEO", r"\b(?:technical SEO|SEO)\b"),
}
EXAMPLE_JD = (
    "Required: Web accessibility and responsive web design.\n"
    "Build responsive web interfaces with CSS and JavaScript.\n"
    "Improve web performance and maintain existing frontend features."
)
BLOCKED_CLAIM = re.compile(r"\b(?:Next\.?js|React(?:\.js)?|TypeScript)\b|https?://", re.I)
RESUME_KEYWORDS = {
    "AI agent creation": r"\b(?:AI agent(?:s|\s+(?:creation|development|building))?|agentic workflows?)\b",
    "Claude Code": r"\bClaude Code\b",
    "Reusable agent instructions": r"\b(?:reusable (?:agent )?instructions|agent skills)\b",
    "Workflow automation": r"\b(?:workflows? automation|automat(?:e|ing) (?:\w+ ){0,2}workflows?)\b",
    "Playwright": r"\bPlaywright\b",
    "Browser automation": r"\bbrowser automation\b",
    "Cross-browser compatibility": r"\bcross[- ]browser (?:compatibility|testing)\b|\bbrowser compatibility\b",
}


def content_from_profile(directory, employer_count):
    path = directory / "resume-content.local.json"
    try:
        if path.is_symlink() or path.stat().st_size > 80_000:
            raise ValueError
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        summary = lines(data["summary"], 1, 5)
        work = data["work"]
        if not isinstance(work, list) or len(work) != employer_count:
            raise ValueError
        work = [lines(group, 1, 12) for group in work]
        projects = data.get("projects", [])
        if not isinstance(projects, list) or len(projects) > 5:
            raise ValueError
        skills = data.get("skills", [])
        if not isinstance(skills, list):
            raise ValueError
        return {
            "summary": summary, "work": work,
            "projects": [{"title": claim(project["title"], 120), "description": claim(project["description"], 440),
                          "tech": lines(project["tech"], 1, 8, limit=50)} for project in projects],
            "certifications": lines(data.get("certifications", []), 0, 6, limit=180),
            "skills": [{"heading": claim(group["heading"], 80), "items": lines(group["items"], 1, 24, limit=100)}
                       for group in skills],
        }
    except FileNotFoundError:
        return {"summary": [], "work": [[] for _ in range(employer_count)], "projects": [], "certifications": [], "skills": []}
    except (OSError, UnicodeError, TypeError, ValueError, KeyError) as exc:
        raise InputError("The local resume content needs review. Check the summary, work history, skills, projects and certifications.") from exc


def claim(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any(ord(char) < 32 for char in value) or BLOCKED_CLAIM.search(value)):
        raise ValueError
    return value.strip()


def lines(values, minimum, maximum, limit=440):
    if not isinstance(values, list) or not minimum <= len(values) <= maximum:
        raise ValueError
    return [claim(value, limit) for value in values]


def resume_keywords(text):
    return set(skills_in(text)) | {term for term, pattern in RESUME_KEYWORDS.items() if re.search(pattern, text, re.I)}


def skill_groups(source, display_skills, relevance=None):
    groups = source["details"].get("skills") or [{"heading": "Frontend Development", "items": display_skills}]
    groups = [group | {"items": sorted(group["items"], key=relevance, reverse=True)} for group in groups] if relevance else list(groups)
    if source["knowledge"]:
        groups.insert(1, {"heading": "Knowledge and practice", "items": source["knowledge"]})
    return groups


def resume_variant(source, mode="default", description="", required=()):
    production = source["production"]
    details = source["details"]
    summary = details["summary"]
    baseline = {"summary": " ".join([source["summary"], *summary]), "skills": production, "skill_order": production,
                "skill_groups": skill_groups(source, production), "work": details["work"], "projects": details["projects"]}
    if mode == "default":
        return baseline, {"reason": "Default-only uses the complete baseline."}
    verified = set(production)
    for group in details.get("skills", []):
        for item in group["items"]:
            verified.update(resume_keywords(item))
    weights = Counter({skill: 1 for skill in resume_keywords(description) & verified})
    for line in required:
        for skill in resume_keywords(line):
            if skill in weights:
                weights[skill] = 4
    if not weights:
        return baseline, {"reason": "This posting has no verified keyword overlap, so the baseline was used."}

    def relevance(text):
        return sum(weights[skill] for skill in resume_keywords(text))

    priority_summary = sorted(summary, key=relevance, reverse=True)
    priority_skills = sorted(production, key=weights.__getitem__, reverse=True)
    display_skills = []
    for skill in priority_skills:
        label, pattern = DISPLAY_KEYWORDS.get(skill, (skill, ""))
        display_skills.append(label if weights[skill] and pattern and re.search(pattern, description, re.I) else skill)
    work = [sorted(group, key=relevance, reverse=True) for group in details["work"]]
    projects = sorted(details["projects"], key=lambda item: relevance(
        " ".join([item["title"], item["description"], *item["tech"]])), reverse=True)
    focused_summary = [sentence for sentence in priority_summary if relevance(sentence)]
    chosen_summary = focused_summary[:2] or priority_summary
    grouped = skill_groups(source, display_skills, relevance if details.get("skills") else None)
    tailored = {"summary": " ".join([source["summary"], *chosen_summary]), "skills": display_skills, "skill_groups": grouped,
                "skill_order": priority_skills, "work": work, "projects": projects}
    changes = {
        "summary_changed": tailored["summary"] != baseline["summary"],
        "skills_changed": tailored["skill_groups"] != baseline["skill_groups"],
        "work_reordered": tailored["work"] != baseline["work"],
        "projects_reordered": tailored["projects"] != baseline["projects"],
    }
    if not any(changes.values()):
        return baseline, {"reason": "The baseline already emphasizes the verified matches."}
    return tailored, changes | {
        "reason": "The job description prioritizes these verified skills and related experience.",
        "matched_skills": sorted(weights, key=lambda skill: (-weights[skill], skill.casefold())),
    }
