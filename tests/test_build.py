from datetime import date, datetime, timezone

import pytest

import build as b

TODAY = date(2026, 12, 11)
NOW = datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc)


def job(**changes):
    base = {
        "id": "a1", "company": "Acme", "title": "Software Engineer, New Grad", "location": "Austin, TX",
        "locations": ["Austin, TX"], "countries": ["United States"], "remote_friendly": False, "is_open": True,
        "posted_at": "2026-12-09T15:00:00", "employment_type": "FULL_TIME", "seniority_level": None,
        "experience_min_years": None, "experience_max_years": None,
        "apply_url": "https://job-boards.greenhouse.io/acme/jobs/1", "job_url": "https://jobsglitch.com/jobs/a1",
        "salary": {"min": 120000.0, "max": 150000.0, "currency": "USD", "period": "yearly", "is_estimated": False},
    }
    return {**base, **changes}


def pay(**changes):
    return {**job()["salary"], **changes}


def test_a_good_job_is_kept():
    assert b.reject_reason(job(), TODAY) is None


@pytest.mark.parametrize("changes, reason", [
    ({"is_open": False}, "closed"),
    ({"company": ""}, "missing basics"),
    ({"title": "General Application - Software Engineer"}, "junk title"),
    ({"company": "Jobgether"}, "job board or agency"),
    ({"company": "Bright Staffing"}, "job board or agency"),
    ({"apply_url": "https://jobs.lever.co/usasurveyjob/123"}, "job board or agency"),
    ({"posted_at": None}, "no posting date"),
    ({"posted_at": "2026-10-01T00:00:00"}, "too old"),
    ({"countries": ["Canada"], "locations": ["Toronto, ON"]}, "outside the US"),
    ({"title": "Mechanical Engineer, New Grad"}, "not a software, data or AI role"),
    ({"title": "Sales Engineer, Early Career"}, "not a software, data or AI role"),
    ({"title": "AI Trainer - Entry Level"}, "not a software, data or AI role"),
    ({"title": "Senior Software Engineer"}, "not entry level"),
    ({"title": "Staff Machine Learning Engineer"}, "not entry level"),
    ({"title": "Software Engineer II"}, "not entry level"),
    ({"title": "Software Engineer Associate III"}, "not entry level"),
    ({"title": "Engineering Manager, Platform"}, "not a software, data or AI role"),
    ({"title": "Software Engineer"}, "not entry level"),
    ({"title": "Junior Software Engineer", "experience_min_years": 4}, "not entry level"),
])
def test_jobs_that_do_not_belong_are_left_out(changes, reason):
    assert b.reject_reason(job(**changes), TODAY) == reason


@pytest.mark.parametrize("title", [
    "Software Engineer, New Grad", "New College Grad 2027 - Deep Learning Software Engineer",
    "Entry-Level Data Engineer", "Junior Data Scientist", "Associate Software Engineer - AWS Platform",
    "Engineer I, Software Integration", "AI Software Engineer, Early Careers", "Machine Learning Engineer (University Graduate)",
    "Software Developer I", "Data Analyst, Entry Level",
])
def test_entry_level_tech_titles_are_kept(title):
    assert b.reject_reason(job(title=title), TODAY) is None


def test_entry_level_label_or_low_years_count_without_title_words():
    assert b.level(job(title="Software Engineer", seniority_level="entry")) == "entry"
    assert b.level(job(title="Data Engineer", experience_min_years=0, experience_max_years=2)) == "entry"
    assert b.level(job(title="Software Engineer", seniority_level="junior")) is None


def test_internships_are_told_apart():
    assert b.level(job(title="Software Engineer Intern")) == "intern"
    assert b.level(job(title="Data Science Co-op")) == "intern"
    assert b.level(job(title="Software Engineer", employment_type="INTERNSHIP")) == "intern"
    assert b.level(job(title="Senior Software Engineer Intern Program Lead")) is None


@pytest.mark.parametrize("countries, places, expected", [
    (["United States"], ["Berlin"], True),
    (["United States", "Canada"], ["Toronto", "Seattle, WA"], True),
    (["Germany"], ["Remote - US"], False),
    (None, ["San Francisco, CA"], True),
    (None, ["US - North Carolina - HQ"], True),
    (None, ["Remote, USA"], True),
    (None, ["London, UK"], False),
    (None, ["Austin"], False),
])
def test_us_check_uses_countries_then_location_text(countries, places, expected):
    assert b.is_us(job(countries=countries, locations=places, location=places[0])) is expected


@pytest.mark.parametrize("salary, text", [
    (pay(), "$120k–$150k"),
    (pay(min=95000.0, max=95000.0), "$95k"),
    (pay(min=None, max=88000.0), "$88k"),
    (pay(min=25.0, max=32.5, period="hourly"), "$25–$32.5/hr"),
    (pay(min=7000.0, max=8000.0, period="monthly"), "$7k–$8k/mo"),
    (pay(is_estimated=True), ""),
    (pay(is_estimated=None), ""),
    (pay(currency="EUR"), ""),
    (pay(min=12.0, max=15.0), ""),
    (pay(period=None), ""),
    (None, ""),
])
def test_pay_shows_only_employer_published_usd(salary, text):
    assert b.format_pay(b.published_pay(job(salary=salary))) == text


def test_posted_age_counts_utc_calendar_days():
    assert b.age_days(job(posted_at="2026-12-11T01:00:00"), TODAY) == 0
    assert b.age_days(job(posted_at="2026-12-10T23:59:00"), TODAY) == 1
    assert b.age_days(job(posted_at="2026-12-10T20:00:00-08:00"), TODAY) == 0
    assert b.format_age(0) == "today" and b.format_age(6) == "6d"


@pytest.mark.parametrize("raw, clean", [
    ("Engineer I, Software Integration - New Grad - 6214", "engineer i, software integration - new grad"),
    ("Software Dev Engineer - AMZ10418069", "software dev engineer"),
    ("Data Analyst (R12345)", "data analyst"),
    ("Entry Level Software Engineer 2027", "entry level software engineer 2027"),
    ("Engineer 123", "engineer 123"),
])
def test_requisition_numbers_are_ignored_when_matching_titles(raw, clean):
    assert b.norm_title(raw) == clean


def test_same_job_in_several_cities_is_one_row_newest_first_and_companies_capped(monkeypatch):
    monkeypatch.setattr(b, "MAX_PER_COMPANY", 2)
    jobs = [
        job(id="1", posted_at="2026-12-10T10:00:00", locations=["Austin, TX"], salary=None),
        job(id="2", title="Software Engineer, New Grad - R2001", posted_at="2026-12-08T10:00:00",
            locations=["Seattle, WA"], remote_friendly=True),
        job(id="3", title="Data Engineer, New Grad", posted_at="2026-12-07T10:00:00"),
        job(id="4", title="Backend Engineer, New Grad", posted_at="2026-12-06T10:00:00"),
        job(id="5", company="Other Co", posted_at="2026-12-11T08:00:00"),
        job(id="6", company="Other Co", title="Senior Software Engineer"),
    ]
    rows, dropped = b.select(jobs, TODAY, 10)
    assert [r["id"] for r in rows] == ["5", "1", "3"]
    first = rows[1]
    assert first["places"] == ["Austin, TX", "Seattle, WA"] and first["remote"] is True
    assert b.format_pay(first["pay"]) == "$120k–$150k"
    assert b.format_location(first) == "Austin, TX +1 · Remote"
    assert dropped == {"not entry level": 1, "same job, another location": 1, "company already has its share of rows": 1}


def test_row_cap_keeps_the_newest():
    jobs = [job(id=str(i), company=f"Co {i}", posted_at=f"2026-12-{10 - i:02d}T10:00:00") for i in range(5)]
    rows, dropped = b.select(jobs, TODAY, 3)
    assert [r["id"] for r in rows] == ["0", "1", "2"]
    assert dropped == {"older than the newest rows shown": 2}


def test_location_text_is_short():
    row = {"places": ["New York, NY, United States", "Remote ()"], "remote": False}
    assert b.format_location(row) == "New York, NY +1"
    assert b.format_location({"places": [], "remote": True}) == "Remote"
    assert b.format_location({"places": [], "remote": False}) == "United States"


def test_cells_are_markdown_safe():
    assert b.md("C++ | Rust [Team] *new*") == "C++ \\| Rust \\[Team\\] \\*new\\*"
    assert b.md("R&D <Lab>") == "R&amp;D &lt;Lab&gt;"


def test_readme_links_go_to_jobsglitch_with_utm_never_to_the_employer():
    rows, _ = b.select([job(), job(id="d1", title="Junior Data Scientist")], TODAY, 10)
    text = b.render_readme(rows, None, "demo-list", NOW)
    assert "https://jobsglitch.com/jobs/a1?utm_source=github&utm_medium=list&utm_campaign=demo-list" in text
    assert "greenhouse.io" not in text
    assert "| Company | Role | Location | Pay | Posted | Link |" in text
    assert "## Software engineering" in text and "## Data, machine learning and AI" in text
    assert "INTERNSHIPS.md" not in text
    assert "utm_campaign=demo-list&utm_content=footer" in text
    assert " AI-powered" not in text and "AI tool" not in text


def test_internship_file_is_linked_when_present():
    rows, _ = b.select([job()], TODAY, 10)
    interns, _ = b.select([job(id="i1", title="Software Engineer Intern")], TODAY, 10)
    assert "[Internships (1)](INTERNSHIPS.md)" in b.render_readme(rows, interns, "demo", NOW)
    assert "Software Engineer Intern" in b.render_interns(interns, "demo", NOW)


def test_build_splits_internships_from_entry_jobs():
    rows, interns, _, _ = b.build([job(), job(id="i1", title="Data Science Intern")], NOW)
    assert [r["id"] for r in rows] == ["a1"] and [r["id"] for r in interns] == ["i1"]


def test_file_is_rewritten_only_when_more_than_the_stamp_changed(tmp_path):
    rows, _ = b.select([job()], TODAY, 10)
    path = tmp_path / "README.md"
    assert b.write_if_changed(path, b.render_readme(rows, None, "demo", NOW)) is True
    later = datetime(2026, 12, 11, 10, 30, tzinfo=timezone.utc)
    assert b.write_if_changed(path, b.render_readme(rows, None, "demo", later)) is False
    assert "9:30 UTC" in path.read_text() or "09:30 UTC" in path.read_text()
    more, _ = b.select([job(), job(id="z", company="Zed")], TODAY, 10)
    assert b.write_if_changed(path, b.render_readme(more, None, "demo", later)) is True


def test_fetch_skips_a_failed_search_but_fails_when_most_fail():
    calls = []

    def get(path, params, key, budget):
        calls.append(params)
        if params["q"] == "bad":
            raise b.ListError("503")
        return {"jobs": [job(id=params["q"])]}

    jobs, failed = b.fetch([{"q": "x"}, {"q": "bad"}, {"q": "y"}], "k", get=get, pause=0)
    assert sorted(j["id"] for j in jobs) == ["x", "y"] and len(failed) == 1
    assert calls[0]["locations"] == "United States" and calls[0]["sort_by"] == "date"
    assert calls[0]["limit"] == 100 and calls[0]["days"] == b.DAYS
    with pytest.raises(b.ListError):
        b.fetch([{"q": "bad"}, {"q": "bad"}, {"q": "x"}], "k", get=get, pause=0)


def test_api_get_retries_busy_answers_then_gives_up(monkeypatch):
    import urllib.error

    tries = []

    def fail(request, timeout):
        tries.append(request.full_url)
        raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, None)

    monkeypatch.setattr(b.urllib.request, "urlopen", fail)
    clock = iter(range(0, 10_000, 5))
    with pytest.raises(b.ListError):
        b.api_get("/jobs/search", {"q": "x"}, "k", budget=60, sleep=lambda s: None, clock=lambda: next(clock))
    assert len(tries) >= 2

    def unauthorized(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, None)

    monkeypatch.setattr(b.urllib.request, "urlopen", unauthorized)
    with pytest.raises(b.ListError, match="401"):
        b.api_get("/jobs/search", {}, "k", sleep=lambda s: None)


def test_a_used_up_daily_quota_stops_the_run_at_once(monkeypatch):
    import urllib.error

    def quota(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 429, "limit", {"Retry-After": "40000"}, None)

    monkeypatch.setattr(b.urllib.request, "urlopen", quota)
    with pytest.raises(b.QuotaError):
        b.api_get("/jobs/search", {}, "k", sleep=lambda s: pytest.fail("must not wait"))
    with pytest.raises(b.QuotaError):
        b.fetch([{"q": "x"}, {"q": "y"}], "k", pause=0)
