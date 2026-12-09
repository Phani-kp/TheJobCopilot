import pytest

from app.adapters import JobPosting
from app.services.blocklist import matcher_from_db
from app.services.dedupe import canonicalize_url, find_duplicate, make_dedupe_key
from app.services.discovery import ingest_posting


@pytest.mark.parametrize(
    "a,b",
    [
        ("https://boards.greenhouse.io/acme/jobs/123", "http://www.boards.greenhouse.io/acme/jobs/123/"),
        ("https://jobs.lever.co/acme/abc-123", "https://jobs.lever.co/acme/abc-123/apply"),
        ("https://jobs.ashbyhq.com/acme/uuid", "https://jobs.ashbyhq.com/acme/uuid/application?utm_source=x"),
        ("https://acme.com/careers?gh_jid=55", "https://acme.com/careers?utm_campaign=y&gh_jid=55#top"),
        ("boards.greenhouse.io/acme/jobs/1", "https://boards.greenhouse.io/acme/jobs/1"),
    ],
)
def test_canonical_urls_equal(a, b):
    assert canonicalize_url(a) == canonicalize_url(b)


def test_canonical_urls_differ_for_different_jobs():
    assert canonicalize_url("https://acme.com/careers?gh_jid=1") != canonicalize_url("https://acme.com/careers?gh_jid=2")
    assert canonicalize_url("https://jobs.lever.co/acme/a") != canonicalize_url("https://jobs.lever.co/acme/b")


def test_dedupe_key_normalizes_company_and_title():
    k1 = make_dedupe_key("https://x.io/jobs/1", "Acme, Inc.", "Senior Engineer")
    k2 = make_dedupe_key("https://www.x.io/jobs/1/", "ACME", "senior  engineer")
    assert k1 == k2
    assert k1 != make_dedupe_key("https://x.io/jobs/1", "Acme", "Staff Engineer")


def _posting(url, company="Acme", title="Backend Engineer"):
    return JobPosting(source="greenhouse", url=url, title=title, company=company)


def test_same_job_is_never_queued_twice(db):
    m = matcher_from_db(db)
    out1, job1 = ingest_posting(db, _posting("https://boards.greenhouse.io/acme/jobs/1"), m)
    out2, job2 = ingest_posting(db, _posting("https://boards.greenhouse.io/acme/jobs/1?utm_source=li"), m)
    assert (out1, out2) == ("queued", "duplicate")
    assert job2.id == job1.id


def test_same_company_and_title_on_new_url_is_duplicate(db):
    m = matcher_from_db(db)
    ingest_posting(db, _posting("https://boards.greenhouse.io/acme/jobs/1"), m)
    out, _ = ingest_posting(db, _posting("https://jobs.lever.co/acme/xyz", company="ACME Inc."), m)
    assert out == "duplicate"


def test_different_title_is_not_duplicate(db):
    m = matcher_from_db(db)
    ingest_posting(db, _posting("https://boards.greenhouse.io/acme/jobs/1"), m)
    out, _ = ingest_posting(db, _posting("https://boards.greenhouse.io/acme/jobs/2", title="Frontend Engineer"), m)
    assert out == "queued"


def test_applied_job_is_found_as_duplicate(db):
    from app.models import JobStatus

    m = matcher_from_db(db)
    _, job = ingest_posting(db, _posting("https://boards.greenhouse.io/acme/jobs/9"), m)
    job.status = JobStatus.APPLIED
    db.commit()
    dup = find_duplicate(db, "https://boards.greenhouse.io/acme/jobs/9/", "Acme", "Backend Engineer")
    assert dup is not None and dup.status == JobStatus.APPLIED
    assert find_duplicate(db, "https://boards.greenhouse.io/acme/jobs/9", "Acme", "Backend Engineer",
                          exclude_id=job.id) is None
