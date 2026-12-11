#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

API_BASE = os.environ.get("JOBSGLITCH_API_BASE", "https://jobsglitch.com/api/public/v1").rstrip("/")
LIST_SLUG = os.environ.get("LIST_SLUG", "new-grad-tech-jobs-usa")
SITE = "https://jobsglitch.com"

DAYS = 45
PAGE_SIZE = 100
PAUSE_SECONDS = 1.1
REQUEST_TIMEOUT_SECONDS = 90
RETRY_CODES = (429, 500, 502, 503, 504)
BACKOFF_SECONDS = (10, 20, 40, 60)
RETRY_BUDGET_SECONDS = 240
MAX_WAIT_SECONDS = 120
RUN_BUDGET_SECONDS = 15 * 60

MAX_ROWS = 300
MAX_INTERN_ROWS = 200
MAX_PER_COMPANY = 8
MIN_ROWS = 25
MIN_INTERN_ROWS = 10
MAX_EXPERIENCE_YEARS = 2

ENTRY_QUERIES = [
    {"q": "new grad software engineer"},
    {"q": "new graduate engineer"},
    {"q": "entry level software engineer"},
    {"q": "junior software engineer"},
    {"q": "associate software engineer"},
    {"q": "software engineer I"},
    {"q": "early career software engineer"},
    {"q": "university graduate software engineer"},
    {"q": "junior developer"},
    {"q": "new grad data scientist"},
    {"q": "entry level data engineer"},
    {"q": "entry level data analyst"},
    {"q": "new grad machine learning engineer"},
    {"q": "entry level AI engineer"},
    {"q": "software engineer", "seniority_level": "entry"},
    {"q": "data", "seniority_level": "entry"},
    {"q": "machine learning", "seniority_level": "entry"},
]
INTERN_QUERIES = [
    {"q": "software engineer intern", "employment_type": "INTERNSHIP"},
    {"q": "software engineering internship", "employment_type": "INTERNSHIP"},
    {"q": "data science intern", "employment_type": "INTERNSHIP"},
    {"q": "data engineer intern", "employment_type": "INTERNSHIP"},
    {"q": "machine learning intern", "employment_type": "INTERNSHIP"},
    {"q": "AI intern", "employment_type": "INTERNSHIP"},
]

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
US_TEXT_RX = re.compile(
    r"(?i:\b(united states( of america)?|usa|u\.s\.a?\.?)(?!\w))|(^|[\s,(-])(US|us)($|[\s,)-])|"
    r"(^|,\s*|\s|-)(" + "|".join(US_STATES) + r")\b(?!\.)|(?i:\b(" + "|".join(US_STATES.values()) + r")\b)",
)
NON_US_TEXT_RX = re.compile(
    r"\b(canada|mexico|united kingdom|uk|england|india|germany|france|ireland|poland|netherlands|spain|"
    r"singapore|australia|brazil|china|japan|israel|toronto|vancouver|london|bangalore|bengaluru|"
    r"hyderabad|dublin|berlin|paris|amsterdam)\b", re.I)

INTERN_RX = re.compile(r"\b(intern|interns|internship|co-?op|apprentice(ship)?)\b", re.I)
ENTRY_RX = re.compile(
    r"\b(new[- ]?grads?|new[- ]graduates?|ncg|college[- ]grad(uate)?s?|university[- ]grad(uate)?s?|"
    r"recent[- ]grad(uate)?s?|graduate|entry[- ]?level|early[- ]careers?|junior|jr\.?|associate|"
    r"(engineer|developer|scientist|analyst|programmer|swe|sde)\s+i|level\s*(1|i)|rotational|residency|campus)"
    r"(?![\w])", re.I)
SENIOR_RX = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|leader|manager|management|director|head|vp|vice president|chief|"
    r"architect|distinguished|fellow|experienced|mid[- ]?level|supervisor|expert)\b|"
    r"\b(engineer|developer|scientist|analyst|programmer|swe|sde|associate|level|grade)\s*(ii|iii|iv|v|2|3|4|5)\b|"
    r"\b(l|e|ic)[4-9]\b", re.I)
SOFTWARE_RX = re.compile(
    r"\b(software|swe|sde|developer|programmer|full[- ]?stack|front[- ]?end|back[- ]?end|web|mobile|ios|"
    r"android|devops|site reliability|sre|platform engineer|infrastructure engineer|cloud engineer|"
    r"security engineer|firmware|embedded software|software test|sdet|test automation|qa engineer|"
    r"game (developer|programmer)|forward deployed engineer)\b", re.I)
DATA_AI_RX = re.compile(
    r"\b(data (engineer|engineering|scientist|science|analyst|analytics)|analytics engineer|machine learning|"
    r"ml|mlops|ai|artificial intelligence|deep learning|computer vision|nlp|llm|genai|generative ai|"
    r"research engineer|applied scientist|research scientist|quantitative (developer|researcher))\b", re.I)
OFF_TRACK_RX = re.compile(
    r"\b(sales|account (executive|manager)|recruit\w*|technician|mechanical|civil|electrical|chemical|"
    r"structural|manufacturing|process engineer|hvac|nurs\w*|clinical|pharmac\w*|teacher|tutor|marketing|"
    r"human resources|accounting|legal|customer (success|support)|help ?desk|data entry|annotat\w*|"
    r"labell?er|trainer|writer|instructor|professor|postdoc\w*|faculty|hr|people|networking|"
    r"network (engineer|administrator))\b", re.I)
JUNK_TITLE_RX = re.compile(
    r"\b(general application|talent (community|network|pool)|expression of interest|do not apply|"
    r"test (job|posting)|future opportunities|open application)\b", re.I)
REQ_SUFFIX_RX = re.compile(
    r"\s*[-–—|:(,#]\s*\(?\s*(req(uisition)?|job( id)?)?\s*[#:]?\s*([a-z]{1,4}[-_]?\d{3,}|(?<!\d)(?!(19|20)\d\d\b)\d{3,})"
    r"[\w.-]*\)?\s*$", re.I)

REPOSTER_COMPANY_RX = re.compile(
    r"^(jobgether|toward|usasurveyjob|jobs for humanity|huzzle|weekday( ai)?|mindrift|outlier|dataannotation|"
    r"ashby jobs|omegahires|right search|hudson manpower|apprenticely|clera|adidev technologies( inc)?)$|"
    r"recruit|staffing|manpower|headhunt|talent (solutions|partners|acquisition)|placement|hires$|\bjobs$|"
    r"\bcareers$|^jobs? |^corp-|corporate office$", re.I)
REPOSTER_URL_RX = re.compile(
    r"(lever\.co/(jobgether|usasurveyjob)|smartrecruiters\.com/jobsforhumanity|jobgether\.com|"
    r"jobsforhumanity\.com)", re.I)

SYMBOLS = {"USD": "$"}
PERIOD_SUFFIX = {"yearly": "", "monthly": "/mo", "weekly": "/wk", "daily": "/day", "hourly": "/hr"}
PAY_BOUNDS = {"yearly": (25_000, 1_000_000), "monthly": (2_000, 80_000), "hourly": (10, 250),
              "weekly": (400, 20_000), "daily": (80, 4_000)}
STAMP_PREFIX = "Last changed "


class ListError(RuntimeError):
    pass


class QuotaError(ListError):
    pass


def api_get(path: str, params: dict, key: str, budget: float = RETRY_BUDGET_SECONDS,
            sleep=time.sleep, clock=time.monotonic) -> dict:
    url = f"{API_BASE}{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": "jobsglitch-github-list"})
    deadline = clock() + budget
    for attempt in range(1, 100):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_CODES:
                raise ListError(f"API answered {exc.code} for {path} {params}") from exc
            retry_after = str((exc.headers or {}).get("Retry-After") or "")
            if exc.code == 429 and retry_after.isdigit() and int(retry_after) > MAX_WAIT_SECONDS:
                raise QuotaError(f"API quota used up for {path}; it resets in {int(retry_after) // 60} min") from exc
            problem = f"API answered {exc.code} for {path}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            problem = f"API unreachable for {path}: {exc}"
        wait = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS)) - 1]
        if clock() + wait >= deadline:
            raise ListError(f"{problem} (gave up after {attempt} tries)")
        print(f"  {problem}; trying again in {wait}s", file=sys.stderr)
        sleep(wait)
    raise ListError(f"API gave no answer for {path}")


def fetch(queries: list[dict], key: str, get=api_get, pause: float = PAUSE_SECONDS,
          clock=time.monotonic) -> tuple[list[dict], list[str]]:
    found: dict[str, dict] = {}
    failed: list[str] = []
    deadline = clock() + RUN_BUDGET_SECONDS
    for query in queries:
        left = deadline - clock()
        if left <= 0:
            failed.append(f"{query}: out of time")
            continue
        params = {**query, "locations": "United States", "days": DAYS, "sort_by": "date",
                  "limit": PAGE_SIZE, "page": 0}
        try:
            data = get("/jobs/search", params, key, budget=min(RETRY_BUDGET_SECONDS, left))
        except QuotaError:
            raise
        except ListError as exc:
            failed.append(f"{query}: {exc}")
            continue
        for job in data.get("jobs") or []:
            if job.get("id"):
                found.setdefault(job["id"], job)
        if pause:
            time.sleep(pause)
    if len(failed) * 2 > len(queries):
        raise ListError(f"{len(failed)} of {len(queries)} searches failed: {failed[:3]}")
    return list(found.values()), failed


def _places(job: dict) -> list[str]:
    out: list[str] = []
    for place in (job.get("locations") or []) + [job.get("location")]:
        place = re.sub(r"\s+", " ", str(place or "")).strip()
        if place and place not in out:
            out.append(place)
    return out


def is_us_place(text: str) -> bool:
    return bool(US_TEXT_RX.search(text)) and not NON_US_TEXT_RX.search(text)


def is_us(job: dict) -> bool:
    countries = [str(c).strip().lower() for c in job.get("countries") or [] if c]
    if countries:
        return "united states" in countries
    return any(is_us_place(p) for p in _places(job))


def track(title: str) -> str | None:
    if OFF_TRACK_RX.search(title):
        return None
    if DATA_AI_RX.search(title):
        return "data"
    if SOFTWARE_RX.search(title):
        return "software"
    return None


def level(job: dict) -> str | None:
    title = job.get("title") or ""
    if SENIOR_RX.search(title):
        return None
    years = job.get("experience_min_years")
    if isinstance(years, (int, float)) and years > MAX_EXPERIENCE_YEARS:
        return None
    seniority = str(job.get("seniority_level") or "").lower()
    if INTERN_RX.search(title) or job.get("employment_type") == "INTERNSHIP" or seniority == "intern":
        return "intern"
    if ENTRY_RX.search(title) or seniority == "entry":
        return "entry"
    top = job.get("experience_max_years")
    if isinstance(years, (int, float)) and years <= 1 and isinstance(top, (int, float)) and top <= 2:
        return "entry"
    return None


def posted_date(job: dict) -> date | None:
    raw = job.get("posted_at")
    if not raw:
        return None
    try:
        when = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is not None:
        when = when.astimezone(timezone.utc)
    return when.date()


def age_days(job: dict, today: date) -> int | None:
    day = posted_date(job)
    return None if day is None else max(0, (today - day).days)


def published_pay(job: dict) -> dict | None:
    pay = job.get("salary")
    if not isinstance(pay, dict) or pay.get("is_estimated") is not False:
        return None
    low, high, period = pay.get("min"), pay.get("max"), pay.get("period")
    if pay.get("currency") != "USD" or period not in PAY_BOUNDS or not (low or high):
        return None
    floor, ceiling = PAY_BOUNDS[period]
    if any(v and not floor <= v <= ceiling for v in (low, high)):
        return None
    if low and high and low > high:
        return None
    return {"min": low, "max": high, "currency": "USD", "period": period}


def reject_reason(job: dict, today: date) -> str | None:
    title = re.sub(r"\s+", " ", html.unescape(str(job.get("title") or ""))).strip()
    company = html.unescape(str(job.get("company") or "")).strip()
    if job.get("is_open") is False:
        return "closed"
    if not job.get("id") or not title or not company:
        return "missing basics"
    if len(title) > 150 or JUNK_TITLE_RX.search(title):
        return "junk title"
    if REPOSTER_COMPANY_RX.search(company) or REPOSTER_URL_RX.search(str(job.get("apply_url") or "")):
        return "job board or agency"
    age = age_days(job, today)
    if age is None:
        return "no posting date"
    if age > DAYS:
        return "too old"
    if not is_us(job):
        return "outside the US"
    if track(title) is None:
        return "not a software, data or AI role"
    if level(job) is None:
        return "not entry level"
    return None


def norm_title(title: str) -> str:
    title = re.sub(r"\s+", " ", title).strip()
    previous = None
    while previous != title:
        previous = title
        title = REQ_SUFFIX_RX.sub("", title).strip(" -–—|:,")
    return title.lower()


def select(jobs: list[dict], today: date, max_rows: int) -> tuple[list[dict], dict[str, int]]:
    dropped: dict[str, int] = {}

    def drop(reason: str, n: int = 1) -> None:
        dropped[reason] = dropped.get(reason, 0) + n

    kept = []
    for job in jobs:
        reason = reject_reason(job, today)
        if reason:
            drop(reason)
        else:
            kept.append(job)
    kept.sort(key=lambda j: (posted_date(j), str(j.get("posted_at")), j["id"]), reverse=True)

    rows: dict[tuple, dict] = {}
    for job in kept:
        key = (job["company"].strip().lower(), norm_title(job["title"]))
        us_places = [p for p in _places(job) if is_us_place(p)] or _places(job)
        if key in rows:
            row = rows[key]
            row["places"] += [p for p in us_places if p not in row["places"]]
            row["remote"] = row["remote"] or bool(job.get("remote_friendly"))
            if row["pay"] is None:
                row["pay"] = published_pay(job)
            drop("same job, another location")
            continue
        rows[key] = {
            "id": job["id"],
            "company": re.sub(r"\s+", " ", job["company"]).strip(),
            "title": re.sub(r"\s+", " ", job["title"]).strip(),
            "track": track(job["title"]),
            "level": level(job),
            "places": us_places,
            "remote": bool(job.get("remote_friendly")),
            "pay": published_pay(job),
            "age": age_days(job, today),
            "job_url": job.get("job_url") or f"{SITE}/jobs/{job['id']}",
        }

    per_company: dict[str, int] = {}
    result = []
    for row in rows.values():
        company = row["company"].lower()
        per_company[company] = per_company.get(company, 0) + 1
        if per_company[company] > MAX_PER_COMPANY:
            drop("company already has its share of rows")
            continue
        result.append(row)
    if len(result) > max_rows:
        drop("older than the newest rows shown", len(result) - max_rows)
    return result[:max_rows], dropped


def _amount(value: float, period: str) -> str:
    if period == "hourly":
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if value >= 1000:
        thousands = value / 1000
        return (f"{thousands:.1f}".rstrip("0").rstrip(".") if thousands < 10 else f"{round(thousands)}") + "k"
    return f"{round(value)}"


def format_pay(pay: dict | None) -> str:
    if not pay:
        return ""
    period = pay["period"]
    low, high = pay.get("min"), pay.get("max")
    if low and high and round(low) != round(high):
        text = f"${_amount(low, period)}–${_amount(high, period)}"
    else:
        text = f"${_amount(low or high, period)}"
    return text + PERIOD_SUFFIX[period]


def format_age(age: int) -> str:
    return "today" if age == 0 else f"{age}d"


def short_place(place: str) -> str:
    text = re.sub(r",?\s*(united states( of america)?|usa)\b", "", place, flags=re.I)
    text = re.sub(r"\(\s*\)", "", text).strip(" ,-")
    return text or place


def format_location(row: dict) -> str:
    places = [short_place(p) for p in row["places"]]
    seen: list[str] = []
    for p in places:
        if p and p not in seen:
            seen.append(p)
    text = seen[0] if seen else ""
    if len(seen) > 1:
        text += f" +{len(seen) - 1}"
    if row["remote"] and "remote" not in text.lower():
        text = f"{text} · Remote" if text else "Remote"
    return text or "United States"


def md(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text)).strip()
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\|*_`\[\]])", r"\\\1", text)


def utm_url(url: str, slug: str, content: str | None = None) -> str:
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qsl(parts.query)
    query += [("utm_source", "github"), ("utm_medium", "list"), ("utm_campaign", slug)]
    if content:
        query.append(("utm_content", content))
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def table(rows: list[dict], slug: str) -> list[str]:
    lines = ["| Company | Role | Location | Pay | Posted | Link |", "|---|---|---|---|---|---|"]
    for row in rows:
        lines.append(
            f"| {md(row['company'])} | {md(row['title'])} | {md(format_location(row))} | {format_pay(row['pay'])} "
            f"| {format_age(row['age'])} | [View]({utm_url(row['job_url'], slug)}) |")
    return lines


def _summary(rows: list[dict]) -> str:
    companies = len({r["company"].lower() for r in rows})
    with_pay = sum(1 for r in rows if r["pay"])
    share = round(100 * with_pay / len(rows)) if rows else 0
    return f"**{len(rows)} roles at {companies} companies.** {share}% show the pay the employer published."


def stamp(now: datetime) -> str:
    return f"{STAMP_PREFIX}{now.strftime('%-d %b %Y, %H:%M')} UTC."


SECTIONS = (("software", "Software engineering"), ("data", "Data, machine learning and AI"))


def _anchor(title: str) -> str:
    return re.sub(r"[^a-z0-9 -]", "", title.lower()).replace(" ", "-")


def render_readme(rows: list[dict], interns: list[dict] | None, slug: str, now: datetime) -> str:
    home = utm_url(SITE + "/", slug, "footer")
    lines = [
        "# New grad and entry-level tech jobs in the US",
        "",
        "Software, data and AI jobs for new graduates and early-career engineers in the United States. "
        "Every job is read from the employer's own hiring system (Greenhouse, Lever, Workday, Ashby and others), "
        "and the list is rebuilt every hour. When an employer closes a job, it leaves the list at the next update.",
        "",
        f"{_summary(rows)} {stamp(now)}",
        "",
    ]
    sections = [(key, title, [r for r in rows if r["track"] == key]) for key, title in SECTIONS]
    jump = [f"[{title} ({len(part)})](#{_anchor(title)})" for _, title, part in sections if part]
    if interns:
        jump.append(f"[Internships ({len(interns)})](INTERNSHIPS.md)")
    lines += [" · ".join(jump), ""]
    lines += [
        "Newest jobs are at the top. Posted is the employer's own posting date. Pay appears only when the "
        "employer published it. Each link opens the job on JobsGlitch, which links to the employer's application.",
        "",
    ]
    for _, title, part in sections:
        if part:
            lines += [f"## {title}", "", *table(part, slug), ""]
    lines += _footer(home)
    return "\n".join(lines)


def render_interns(rows: list[dict], slug: str, now: datetime) -> str:
    home = utm_url(SITE + "/", slug, "footer")
    lines = [
        "# Software, data and AI internships in the US",
        "",
        "Internships and co-ops read from employers' own hiring systems and rebuilt every hour. "
        "Closed internships leave the list at the next update. "
        "New grad and entry-level jobs are in the [main list](README.md).",
        "",
        f"{_summary(rows)} {stamp(now)}",
        "",
        *table(rows, slug),
        "",
        *_footer(home),
    ]
    return "\n".join(lines)


def _footer(home: str) -> list[str]:
    return [
        "## How this list is built",
        "",
        "- Jobs posted in the last 45 days at US locations, with a software, data, machine learning or AI title.",
        "- Senior, staff, lead and manager roles are left out, and so are jobs asking for more than two years "
        "of experience.",
        "- Job boards, staffing agencies and reposters are left out. A job posted in several cities is one row.",
        "- Found a wrong row? Open an issue.",
        "",
        "---",
        "",
        f"Built by [JobsGlitch]({home}), where you can check how well a job fits your resume and get alerts "
        "for new roles like these.",
        "",
    ]


def without_stamp(text: str) -> str:
    return re.sub(re.escape(STAMP_PREFIX) + r"[^\n]*? UTC\.", "", text)


def write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and without_stamp(path.read_text()) == without_stamp(text):
        return False
    path.write_text(text)
    return True


def load_input(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    return data["jobs"] if isinstance(data, dict) else data


def build(jobs: list[dict], now: datetime) -> tuple[list[dict], list[dict], dict, dict]:
    today = now.date()
    entry = [j for j in jobs if level(j) != "intern"]
    intern = [j for j in jobs if level(j) == "intern"]
    rows, dropped = select(entry, today, MAX_ROWS)
    intern_rows, intern_dropped = select(intern, today, MAX_INTERN_ROWS)
    return rows, intern_rows, dropped, intern_dropped


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild the US new grad tech jobs list from the JobsGlitch API.")
    parser.add_argument("--dir", default=".", help="folder to write README.md and INTERNSHIPS.md into")
    parser.add_argument("--input", help="read jobs from this JSON file instead of the API")
    parser.add_argument("--min-rows", type=int, default=MIN_ROWS)
    args = parser.parse_args()
    folder = Path(args.dir)
    now = datetime.now(timezone.utc)
    try:
        if args.input:
            jobs, failed = load_input(Path(args.input)), []
        else:
            key = os.environ.get("JOBSGLITCH_API_KEY", "")
            if not key:
                print("JOBSGLITCH_API_KEY is not set", file=sys.stderr)
                return 2
            jobs, failed = fetch(ENTRY_QUERIES + INTERN_QUERIES, key)
        rows, intern_rows, dropped, intern_dropped = build(jobs, now)
        if len(rows) < args.min_rows:
            raise ListError(f"only {len(rows)} rows passed the rules (minimum {args.min_rows}); left out: {dropped}")
    except ListError as exc:
        print(f"List not rebuilt: {exc}", file=sys.stderr)
        return 1
    for problem in failed:
        print(f"  skipped search {problem}", file=sys.stderr)
    interns = intern_rows if len(intern_rows) >= MIN_INTERN_ROWS else None
    changed = write_if_changed(folder / "README.md", render_readme(rows, interns, LIST_SLUG, now))
    intern_path = folder / "INTERNSHIPS.md"
    if interns:
        changed = write_if_changed(intern_path, render_interns(interns, LIST_SLUG, now)) or changed
    elif intern_path.exists():
        intern_path.unlink()
        changed = True
    print(f"{len(jobs)} jobs read; {len(rows)} entry-level rows, {len(intern_rows)} internship rows; "
          f"{'changed' if changed else 'unchanged'}.")
    print(f"  left out (entry): {dropped}")
    print(f"  left out (internships): {intern_dropped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
