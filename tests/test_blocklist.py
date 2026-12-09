import pytest

from app.services.blocklist import BlockEntry, BlockListMatcher, extract_url_parts, matcher_from_db, normalize_company
from app.services.seed import DEFAULT_BLOCK_LIST


def seeded(mode: str = "word") -> BlockListMatcher:
    return BlockListMatcher(BlockEntry(e["name"], e["aliases"], e["domains"], mode) for e in DEFAULT_BLOCK_LIST)


# ---- normalization -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("NVIDIA Corporation", "nvidia"),
        ("Amazon.com, Inc.", "amazon"),
        ("Amazon.com Services LLC", "amazon services"),
        ("Meta Platforms, Inc.", "meta platforms"),
        ("CVS Health Corp.", "cvs health"),
        ("The Google LLC", "google"),
        ("Acme Co. Ltd", "acme"),
        ("  WHOLE   FOODS market, inc ", "whole foods market"),
        ("Zappos.com", "zappos"),
        ("Company", "company"),  # a lone suffix-like word is kept
    ],
)
def test_normalize_company(raw, expected):
    assert normalize_company(raw) == expected


# ---- every blocked company and alias is rejected ----------------------------------------------
ALL_NAMES = [(e["name"], n) for e in DEFAULT_BLOCK_LIST for n in [e["name"], *e["aliases"]]]


@pytest.mark.parametrize("entry,name", ALL_NAMES)
@pytest.mark.parametrize("mode", ["exact", "word"])
def test_every_name_and_alias_blocked(entry, name, mode):
    r = seeded(mode).check(name)
    assert r.blocked, f"{name} should be blocked"
    assert r.company == entry


@pytest.mark.parametrize(
    "name",
    [
        "NVIDIA Corp.", "nvidia corporation", "Amazon Web Services, Inc.", "AWS", "Whole Foods Market Inc.",
        "Zappos.com LLC", "Audible, Inc.", "Twitch Interactive, Inc.", "Ring LLC", "Alphabet Inc.",
        "YouTube, LLC", "Google DeepMind", "Waymo LLC", "Verily Life Sciences LLC", "Fitbit LLC",
        "Meta Platforms, Inc.", "Instagram", "WhatsApp LLC", "Oculus VR", "Reality Labs", "facebook",
        "LinkedIn Corporation", "GitHub, Inc.", "Activision Blizzard, Inc.", "Nuance Communications",
        "Microsoft Corporation", "CVS Pharmacy, Inc.", "Aetna Inc.", "CVS Caremark", "Oak Street Health",
        "Signify Health", "CVS Health Corporation",
    ],
)
def test_legal_variants_blocked(name):
    assert seeded().check(name).blocked


@pytest.mark.parametrize(
    "url",
    [
        "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/123",
        "https://www.amazon.jobs/en/jobs/2345/sde",
        "https://careers.google.com/jobs/results/1",
        "https://www.metacareers.com/jobs/123",
        "https://careers.microsoft.com/us/en/job/1",
        "https://jobs.cvshealth.com/job/1",
        "https://careers.aetna.com/job/1",
        "https://www.twitch.tv/jobs/",
        "https://boards.greenhouse.io/twitch/jobs/12345",
        "https://job-boards.greenhouse.io/waymo/jobs/555",
        "https://jobs.lever.co/whole-foods/abc",
        "https://jobs.smartrecruiters.com/CVSHealth/123",
        "https://boards.greenhouse.io/embed/job_app?for=github&token=1",
        "https://deepmind.google/careers/123",
    ],
)
def test_blocked_by_url(url):
    r = seeded().check("Some Unrelated Name", url)
    assert r.blocked, url


# ---- similar-but-different names ---------------------------------------------------------------
@pytest.mark.parametrize("mode", ["exact", "word"])
@pytest.mark.parametrize(
    "name",
    [
        "Amazonas Consulting", "Googlers Club", "Metalab", "Meta Financial Group", "Ringcentral", "RingCentral",
        "Microsoftware Partners", "Nvidiana Labs", "Twitchell Corp", "Audible Magic", "Aetnas Holdings",
        "Facebooking Consultants", "GitHubbers", "Verilyx", "CVSX", "Oculus Optics", "Signify",
    ],
)
def test_similar_names_not_blocked(name, mode):
    # In both modes partial words never match, and aliases are exact-only
    # ("Audible Magic" is not Audible, "Meta Financial Group" is not Meta).
    assert not seeded(mode).check(name).blocked, name


@pytest.mark.parametrize("name", ["Amazon Logistics", "Google Cloud", "Microsoft Research", "NVIDIA Research",
                                  "CVS Health Specialty", "Facebook App"])
def test_word_mode_blocks_divisions(name):
    assert seeded("word").check(name).blocked
    assert not seeded("exact").check(name).blocked  # exact mode only blocks names/aliases


def test_non_blocked_urls_and_companies():
    m = seeded()
    assert not m.check("Stripe", "https://boards.greenhouse.io/stripe/jobs/1").blocked
    assert not m.check("Amazonas Consulting", "https://jobs.lever.co/amazonas/abc").blocked
    assert not m.check("Notamazon", "https://notamazon.com/jobs").blocked  # domain must match exactly / subdomain
    assert not m.check(None, None).blocked


def test_disabled_entry_is_ignored():
    m = BlockListMatcher([BlockEntry("Acme", [], ["acme.com"], enabled=False)])
    assert not m.check("Acme").blocked


def test_custom_entry():
    m = BlockListMatcher([BlockEntry("Acme Rockets", ["ACR"], ["acmerockets.io"], "exact")])
    assert m.check("ACME ROCKETS, INC.").blocked
    assert m.check("acr").blocked
    assert m.check("x", "https://jobs.acmerockets.io/1").blocked
    assert not m.check("Acme Rockets Europe").blocked


def test_extract_url_parts():
    assert extract_url_parts("https://boards.greenhouse.io/stripe/jobs/1") == ("boards.greenhouse.io", "stripe")
    assert extract_url_parts("https://acme.wd1.myworkdayjobs.com/en-US/Ext/job/1")[1] == "acme"
    assert extract_url_parts("https://www.example.com/x") == ("example.com", None)


def test_matcher_from_db_uses_seeded_rows(db):
    m = matcher_from_db(db)
    assert m.check("Instagram").blocked
    assert not m.check("Amazonas Consulting").blocked


def test_ingest_logs_blocked_company(db):
    from app.adapters import JobPosting
    from app.models import ActionLog, JobStatus
    from app.services.discovery import ingest_posting

    p = JobPosting(source="greenhouse", url="https://boards.greenhouse.io/twitch/jobs/1", title="SWE", company="Twitch")
    outcome, job = ingest_posting(db, p, matcher_from_db(db))
    assert outcome == "blocked"
    assert job.status == JobStatus.BLOCKED
    assert job.status_reason.startswith("Blocked company")
    log = db.query(ActionLog).filter(ActionLog.job_id == job.id, ActionLog.action == "blocklist_check").one()
    assert log.message == "Blocked company"
