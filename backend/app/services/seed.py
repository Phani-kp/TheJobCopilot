"""Default data inserted on first start (only when the tables are empty)."""
from __future__ import annotations

from sqlalchemy.orm import Session

DEFAULT_BLOCK_LIST: list[dict] = [
    {
        "name": "NVIDIA",
        "aliases": ["NVIDIA Corporation", "Nvidia Corp"],
        "domains": ["nvidia.com", "nvidia.wd5.myworkdayjobs.com"],
    },
    {
        "name": "Amazon",
        "aliases": [
            "Amazon.com", "Amazon.com Services", "Amazon Web Services", "AWS", "Whole Foods Market",
            "Whole Foods", "Zappos", "Zappos.com", "Audible", "Twitch", "Twitch Interactive", "Ring",
        ],
        "domains": [
            "amazon.jobs", "amazon.com", "aws.amazon.com", "amazon.science", "wholefoodsmarket.com",
            "zappos.com", "audible.com", "audiblecareers.com", "twitch.tv", "ring.com",
        ],
    },
    {
        "name": "Google",
        "aliases": [
            "Alphabet", "Google LLC", "YouTube", "DeepMind", "Google DeepMind", "Waymo", "Verily",
            "Verily Life Sciences", "Fitbit",
        ],
        "domains": [
            "google.com", "careers.google.com", "abc.xyz", "youtube.com", "deepmind.com",
            "deepmind.google", "waymo.com", "verily.com", "fitbit.com",
        ],
    },
    {
        "name": "Facebook",
        "aliases": [
            "Meta", "Meta Platforms", "Instagram", "WhatsApp", "Oculus", "Oculus VR", "Reality Labs",
        ],
        "domains": [
            "facebook.com", "metacareers.com", "meta.com", "instagram.com", "whatsapp.com", "oculus.com",
        ],
    },
    {
        "name": "Microsoft",
        "aliases": [
            "LinkedIn", "LinkedIn Corporation", "GitHub", "Activision Blizzard", "Activision",
            "Blizzard Entertainment", "Nuance", "Nuance Communications",
        ],
        "domains": [
            "microsoft.com", "careers.microsoft.com", "linkedin.com", "github.com",
            "activisionblizzard.com", "activision.com", "blizzard.com", "nuance.com",
        ],
    },
    {
        "name": "CVS Health",
        "aliases": [
            "CVS", "CVS Pharmacy", "Aetna", "CVS Caremark", "Caremark", "Oak Street Health", "Signify Health",
        ],
        "domains": [
            "cvshealth.com", "cvs.com", "aetna.com", "caremark.com", "oakstreethealth.com", "signifyhealth.com",
        ],
    },
]

DEFAULT_QA: list[dict] = [
    {"pattern": "how did you hear about", "answer": "Company website", "match_type": "contains"},
]


def seed_defaults(db: Session) -> None:
    from ..models import AppSettings, BlockedCompany, Profile, QAEntry

    if db.get(AppSettings, 1) is None:
        db.add(AppSettings(id=1))
    if db.get(Profile, 1) is None:
        db.add(Profile(id=1))
    if db.query(BlockedCompany).count() == 0:
        for e in DEFAULT_BLOCK_LIST:
            db.add(BlockedCompany(match_mode="word", notes="default", **e))
    if db.query(QAEntry).count() == 0:
        for q in DEFAULT_QA:
            db.add(QAEntry(source="seed", **q))
    db.flush()
