import hashlib
import json
import re
import unicodedata
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


ROOT = Path(__file__).resolve().parent.parent
try:
    LOCAL = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    LOCAL = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")


class InputError(ValueError):
    pass


class Conflict(InputError):
    pass


def utc_now():
    return datetime.now(UTC)


def stamp(value=None):
    return (value or utc_now()).astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def norm(value):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold()))


def text_field(data, key, limit=300, required=False, exact=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise InputError(f"Invalid {key.replace('_', ' ')}.")
    if required and not value.strip():
        raise InputError(f"Enter {key.replace('_', ' ')}.")
    return value if exact else value.strip()


def web_url(value):
    if not value:
        return ""
    if any(ch.isspace() or ord(ch) < 32 for ch in value) or "\\" in value:
        raise InputError("Enter a valid HTTP or HTTPS URL.")
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (parts.scheme not in {"http", "https"} or not host or parts.username is not None
                or parts.password is not None or parts.port not in {None, 80, 443}
                or "." not in host or not re.fullmatch(r"[a-z0-9][a-z0-9.\-]*", host)
                or host.endswith((".localhost", ".local")) or re.fullmatch(r"[\d.]+", host)):
            raise ValueError
    except ValueError as exc:
        raise InputError("Enter a public HTTP or HTTPS URL without credentials.") from exc
    return value


def canonical_url(value):
    if not value:
        return ""
    parts = urlsplit(web_url(value))
    trackers = {"trk", "trackingid", "ref", "fbclid", "gclid", "li_fat_id"}
    query = sorted((name, val) for name, val in parse_qsl(parts.query, keep_blank_values=True)
                   if not name.casefold().startswith("utm_") and name.casefold() not in trackers)
    return urlunsplit(("https", parts.hostname, parts.path.rstrip("/") or "/", urlencode(query), ""))


def job_date(value):
    if not value:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return stamp(datetime.combine(date.fromisoformat(value), time.min, LOCAL))
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError
        return stamp(parsed)
    except ValueError as exc:
        raise InputError("Use a YYYY-MM-DD date or a timestamp with an explicit offset.") from exc


def date_bounds(preset, start="", end="", now=None):
    reference = now or utc_now()
    today = reference.astimezone(LOCAL).date()
    days = {"today": 1, "yesterday": 1, "three": 3, "week": 7, "fortnight": 14, "month": 30}
    if preset == "all":
        return None
    if preset == "24h":
        return stamp(reference - timedelta(hours=24)), stamp(reference + timedelta(seconds=1))
    try:
        if preset == "custom":
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        else:
            last = today - timedelta(days=preset == "yesterday")
            first = last - timedelta(days=days[preset] - 1)
        if first > last:
            raise ValueError
        upper = last + timedelta(days=1)
        return job_date(first.isoformat()), job_date(upper.isoformat())
    except (KeyError, ValueError, OverflowError) as exc:
        raise InputError("Choose a valid inclusive date range.") from exc


def load_config(name):
    with (ROOT / "config" / f"{name}.json").open(encoding="utf-8") as stream:
        return json.load(stream)
