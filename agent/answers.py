import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .core import InputError, norm, text_field, web_url


FIELDS = {
    "notice": "Notice period (days)", "joining": "Overseas joining availability",
    "experience": "Professional experience (completed years)",
    "work_rights": "Local work authorization", "sponsorship": "Requires sponsorship",
    "employment": "Employment type preference", "work_mode": "Work location preferences",
    "relocation": "Relocation preference", "passport": "Has a valid passport",
    "driving_licence": "Driving licence (issuing country)",
    "current_ctc": "Current annual CTC", "current_variable": "Current annual variable pay",
    "current_fixed": "Current annual fixed pay", "current_gross": "Current gross salary",
    "expected": "Expected compensation", "other": "Other question",
}


def resolve_answer(profile, job, data, today):
    field = text_field(data, "field", 40, required=True)
    if field not in FIELDS:
        raise InputError("Choose a supported screening question type.")
    required = data.get("required") is True

    def result(value=None, flag=None, explanation=None, research=None):
        return {"field": field, "label": FIELDS[field], "value": value, "flag": flag,
                "explanation": explanation, "research": research}

    if job["demo"]:
        return result(flag="DEMO_SCREENING_DISABLED", explanation="Demo records do not use private profile answers.")
    _, answers = profile.inputs()
    country = norm(job["country"])
    authorized = {norm(item) for item in answers["work_authorised_countries"]}
    if authorized.intersection({"india", "in", "ind"}):
        authorized.update({"india", "in", "ind"})
    exact_fields = {
        "notice": "notice_period_days", "joining": "joining_text", "employment": "employment_preference",
        "work_mode": "work_modes", "relocation": "relocation_preference", "passport": "valid_passport",
        "driving_licence": "driving_licence",
    }
    if field in exact_fields:
        value = answers.get(exact_fields[field])
        if value is not None:
            return result(value=value, explanation=("Overseas joining depends on immigration and relocation."
                                                    if field == "joining" else None))
    elif field == "experience":
        experience = profile.facts(today=today).get("experience")
        if experience:
            return result(experience["years"], explanation=f"{experience['days']} verified employment days as of {experience['as_of']}.")
    elif field == "work_rights":
        return result(country in authorized)
    elif field == "sponsorship":
        return result(answers["overseas_sponsorship_required"] and country not in authorized)
    elif field.startswith("current_"):
        if not required:
            return result(explanation="Leave optional current compensation blank.")
        answer_keys = {"current_ctc": "current_annual_ctc", "current_variable": "annual_variable_pay",
                       "current_fixed": "annual_fixed_pay"}
        known = answers.get(answer_keys.get(field))
        if known is None:
            return result(flag="COMPENSATION_BASIS_UNKNOWN",
                          explanation="The profile does not verify that pay basis. Keep it blank and review.")
        if (data.get("lawful_verified") is not True or data.get("currency") != answers.get("currency")
                or data.get("unit") != "annual"):
            return result(flag="COMPENSATION_DISCLOSURE_REVIEW",
                          explanation="Verify the mandatory field, lawful disclosure, currency, and annual unit.")
        return result(value=known, explanation=f"{answers['currency']} per year for the requested pay basis.")
    elif field == "expected":
        if data.get("negotiable_accepted") is True:
            return result("Negotiable")
        research = salary_research(data, job, today)
        if research:
            return result(value=research["amount"],
                          explanation=f"{research['currency']} · {research['unit']} · {research['basis']}",
                          research=research)
        return result(flag="EXPECTED_SALARY_UNCERTAIN",
                      explanation="Record reliable market evidence, the currency, pay basis, time unit and visa threshold review.")
    return result(flag="FORM_QUESTION_UNKNOWN" if required else None,
                  explanation="Review the required question manually." if required else "Leave this optional answer blank.")


def salary_research(data, job, today):
    if data.get("salary_reviewed") is not True or not job["city"]:
        return None
    fields = {key: text_field(data, key, limit) for key, limit in (
        ("amount", 60), ("currency", 3), ("unit", 20), ("basis", 30), ("market_url", 2048),
        ("advertised_url", 2048), ("market_date", 10), ("visa_url", 2048), ("rationale", 1800),
        ("employment_type", 30),
    )}
    if (not re.fullmatch(r"[A-Z]{3}", fields["currency"])
            or fields["unit"] not in {"annual", "monthly", "day", "hour"}
            or fields["basis"] not in {"gross base", "gross total", "net base", "net total"}
            or fields["employment_type"] not in {"permanent", "contract"}
            or not fields["market_url"] or not fields["rationale"]
            or data.get("visa_checked") is not True):
        return None
    try:
        amounts = fields["amount"].split("-")
        if not 1 <= len(amounts) <= 2 or any(not re.fullmatch(r"\d{1,10}(?:\.\d{1,2})?", item.strip())
                                               for item in amounts):
            return None
        values = [Decimal(item.strip()) for item in amounts]
        if not 0 < values[0] <= values[-1] or date.fromisoformat(fields["market_date"]) > today:
            return None
        for key in ("market_url", "advertised_url", "visa_url"):
            web_url(fields[key])
        if data.get("visa_threshold_applies") is True and not fields["visa_url"]:
            return None
    except (ValueError, InvalidOperation):
        return None
    return fields | {"role": job["title"], "city": job["city"], "country": job["country"], "employer": job["employer"]}
