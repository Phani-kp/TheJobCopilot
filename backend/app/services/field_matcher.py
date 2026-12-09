"""Match application-form fields to answers from the saved profile and Q&A bank.

Golden rule: answers come ONLY from the profile or the Q&A bank. If no confident answer
exists (or the profile value is empty), the field is left unresolved - never guessed. A
required unresolved field stops submission and sends the job to "Needs Review".
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Iterable, Optional, Sequence

from rapidfuzz import fuzz

from ..utils import normalize_text

MATCH_THRESHOLD = 0.85

TEXT_TYPES = {"text", "email", "tel", "url", "number", "textarea", "search", "date", "combobox"}
CHOICE_TYPES = {"select", "radio", "checkbox_group", "combobox"}

PREFER_NOT_PATTERNS = (
    "prefer not", "decline", "not wish", "dont wish", "do not wish", "choose not", "not to answer",
    "not to disclose", "not to say", "rather not", "not specified", "i do not want",
)


# --------------------------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------------------------
@dataclass
class FormField:
    key: str
    field_type: str  # text,email,tel,url,number,textarea,date,select,radio,checkbox,checkbox_group,file,combobox
    label: str = ""
    name: str = ""
    id: str = ""
    placeholder: str = ""
    aria_label: str = ""
    required: bool = False
    options: list[str] = field(default_factory=list)

    @property
    def question(self) -> str:
        for v in (self.label, self.aria_label, self.placeholder):
            if v and v.strip():
                return clean_label(v)
        return humanize(self.name) or humanize(self.id) or self.key

    def descriptors(self) -> list[str]:
        """Normalized texts describing the field, most trustworthy first."""
        raw = [clean_label(self.label), self.aria_label, self.placeholder, humanize(self.name), humanize(self.id)]
        out: list[str] = []
        for r in raw:
            n = normalize_text(r)
            if n and n not in out:
                out.append(n)
        return out


@dataclass
class FieldAnswer:
    field_key: str
    question: str
    value: Any  # str | bool | list[str]
    source: str  # "profile:<key>" | "qa:<id>"
    confidence: float
    option: Optional[str] = None  # chosen option text for choice fields

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MatchOutcome:
    answers: list[FieldAnswer] = field(default_factory=list)
    unresolved_required: list[FormField] = field(default_factory=list)
    unresolved_optional: list[FormField] = field(default_factory=list)

    @property
    def can_submit(self) -> bool:
        return not self.unresolved_required


@dataclass
class QAItem:
    id: int
    pattern: str
    answer: str
    match_type: str = "contains"  # contains | exact | regex


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------
_REQ_RE = re.compile(r"(\s*\*+\s*)+$|\(\s*required\s*\)|\brequired\b\s*$", re.IGNORECASE)


def clean_label(label: str | None) -> str:
    if not label:
        return ""
    s = re.sub(r"\s+", " ", label).strip()
    prev = None
    while prev != s:
        prev = s
        s = _REQ_RE.sub("", s).strip()
    return s


def humanize(identifier: str | None) -> str:
    """'firstName' / 'first_name' / 'job_application[first_name]' -> 'first name'."""
    if not identifier:
        return ""
    s = re.sub(r"[\[\]_\-.]+", " ", identifier)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    s = re.sub(r"\b(job application|question|input|field|answer|candidate)\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\d{3,}\b", " ", s)  # numeric ids
    return re.sub(r"\s+", " ", s).strip().lower()


def _is_yes(v: str) -> bool:
    return normalize_text(v) in {"yes", "y", "true", "1"}


def _is_no(v: str) -> bool:
    return normalize_text(v) in {"no", "n", "false", "0"}


def _is_prefer_not(v: str) -> bool:
    n = normalize_text(v).replace("don t", "dont")
    return any(p in n for p in PREFER_NOT_PATTERNS)


US_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california",
    "co": "colorado", "ct": "connecticut", "de": "delaware", "fl": "florida", "ga": "georgia",
    "hi": "hawaii", "id": "idaho", "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas",
    "ky": "kentucky", "la": "louisiana", "me": "maine", "md": "maryland", "ma": "massachusetts",
    "mi": "michigan", "mn": "minnesota", "ms": "mississippi", "mo": "missouri", "mt": "montana",
    "ne": "nebraska", "nv": "nevada", "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico",
    "ny": "new york", "nc": "north carolina", "nd": "north dakota", "oh": "ohio", "ok": "oklahoma",
    "or": "oregon", "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina",
    "sd": "south dakota", "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont",
    "va": "virginia", "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming",
    "dc": "district of columbia",
}
COUNTRY_ALIASES = [
    {"us", "usa", "u s", "u s a", "united states", "united states of america", "america"},
    {"uk", "u k", "united kingdom", "great britain", "gb", "england"},
]


def _equivalents(value: str) -> set[str]:
    n = normalize_text(value)
    out = {n}
    if n in US_STATES:
        out.add(US_STATES[n])
    for abbr, full in US_STATES.items():
        if n == full:
            out.add(abbr)
    for group in COUNTRY_ALIASES:
        if n in group:
            out |= group
    return out


_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|to|–|—)\s*(\d+(?:\.\d+)?)")
_PLUS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*\+|(\d+(?:\.\d+)?)\s*(?:or more|and above|and up|or greater)|(?:more than|over|at least)\s*(\d+(?:\.\d+)?)")
_LESS_RE = re.compile(r"(?:less than|under|fewer than|below)\s*(\d+(?:\.\d+)?)")


def _option_range(option: str) -> Optional[tuple[float, float]]:
    o = option.lower()
    m = _RANGE_RE.search(o)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = _LESS_RE.search(o)
    if m:
        return 0.0, float(m.group(1)) - 1e-9
    m = _PLUS_RE.search(o)
    if m:
        v = next(g for g in m.groups() if g)
        return float(v), float("inf")
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:years?|yrs?)?\s*", o)
    if m:
        return float(m.group(1)), float(m.group(1))
    return None


def choose_option(value: Any, options: Sequence[str]) -> Optional[str]:
    """Pick the option that represents `value`. Returns None unless the choice is unambiguous."""
    if value is None or not options:
        return None
    if isinstance(value, bool):
        value = "yes" if value else "no"
    v = str(value).strip()
    if not v:
        return None
    vn = normalize_text(v)
    norm_opts = [(o, normalize_text(o)) for o in options if normalize_text(o)]

    # 1. exact / equivalent (state abbreviations, country aliases)
    eq = _equivalents(v)
    exact = [o for o, n in norm_opts if n in eq]
    if exact:
        return exact[0]

    # 2. yes / no answers -> options starting with yes/no
    if _is_yes(v) or _is_no(v):
        want = "yes" if _is_yes(v) else "no"
        hits = [o for o, n in norm_opts if n == want or n.startswith(want + " ")]
        return hits[0] if len(hits) == 1 else None

    # 3. "I prefer not to answer" -> the decline-style option
    if _is_prefer_not(v):
        hits = [o for o, _ in norm_opts if _is_prefer_not(o)]
        return hits[0] if hits else None

    # 4. numeric value into range buckets ("3-5 years", "10+")
    try:
        num = float(vn.split()[0])
    except (ValueError, IndexError):
        num = None
    if num is not None:
        for o, _ in norm_opts:
            r = _option_range(o)
            if r and r[0] <= num <= r[1]:
                return o

    # 5. fuzzy - only if one clear winner
    scored = sorted(((fuzz.token_sort_ratio(vn, n), o) for o, n in norm_opts), reverse=True)
    if scored and scored[0][0] >= 90 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 5):
        return scored[0][1]

    # 6. containment, e.g. value "Bachelor's Degree" vs option "Bachelor's"; must be unique
    contained = [o for o, n in norm_opts if len(n) >= 3 and (f" {n} " in f" {vn} " or f" {vn} " in f" {n} ")]
    if len(contained) == 1:
        return contained[0]
    return None


# --------------------------------------------------------------------------------------------
# Profile rule catalog (ordered: specific before generic)
# --------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Rule:
    key: str
    synonyms: tuple[str, ...] = ()
    pattern: Optional[str] = None
    exclude: Optional[str] = None
    types: Optional[frozenset] = None  # restrict to field types
    kind: str = "text"  # text | bool | choice | file | date
    free_text_combobox: bool = False  # combobox may be typed when options can't be read


_PERSON_EXCLUDE = r"emergency|reference|referr|manager|supervisor|spouse|parent|guardian|recruiter|preferred|nick ?name|pronoun"
_FILE = frozenset({"file"})
_NOT_FILE = frozenset(TEXT_TYPES | CHOICE_TYPES | {"checkbox"})

RULES: list[Rule] = [
    # files
    Rule("cover_letter_file", pattern=r"cover ?letter", types=_FILE, kind="file"),
    Rule("resume_path", pattern=r"resume|r sum|curriculum vitae|\bcv\b", types=_FILE, kind="file"),
    # yes/no eligibility questions (sponsorship BEFORE authorization: the sponsorship question often says "work authorization")
    # "Authorized to work WITHOUT sponsorship?" combines both facts; answered only when they agree.
    Rule("authorized_without_sponsorship", pattern=r"without (?:\w+ ){0,4}sponsor", kind="bool", types=_NOT_FILE),
    Rule("requires_sponsorship", pattern=r"sponsor", exclude=r"without (?:\w+ ){0,4}sponsor", kind="bool",
         types=_NOT_FILE),
    Rule(
        "authorized_to_work_us",
        pattern=r"authori[sz]ed to work|legally (?:eligible|authori[sz]ed|permitted|able) to work|eligib\w* to work|right to work|work authori[sz]ation|authori[sz]ation to work",
        exclude=r"without (?:\w+ ){0,4}sponsor|sponsor",
        kind="bool",
        types=_NOT_FILE,
    ),
    Rule("willing_to_relocate", pattern=r"relocat", kind="bool", types=_NOT_FILE),
    # EEO
    Rule("eeo_gender", pattern=r"\bgender\b|\bsex\b", kind="choice", types=_NOT_FILE),
    Rule("eeo_race", pattern=r"\brace\b|ethnicit|hispanic|latino", kind="choice", types=_NOT_FILE),
    Rule("eeo_veteran", pattern=r"veteran", kind="choice", types=_NOT_FILE),
    Rule("eeo_disability", pattern=r"disabilit", kind="choice", types=_NOT_FILE),
    # links
    Rule("linkedin_url", pattern=r"linked ?in", types=_NOT_FILE),
    Rule("github_url", pattern=r"\bgit ?hub\b", types=_NOT_FILE),
    Rule(
        "portfolio_url",
        synonyms=("portfolio", "website", "personal website", "portfolio url", "portfolio link",
                  "personal site", "portfolio website", "other website", "website url"),
        exclude=r"linked ?in|git ?hub|company website|twitter",
        types=_NOT_FILE,
    ),
    # experience / compensation / availability
    Rule(
        "years_experience",
        pattern=r"years of (?:\w+ ){0,3}experience|how many years|total experience|experience in years",
        exclude=r"\b(?:python|java|sql|react|aws|kubernetes|go|ruby|rust|c\+\+|javascript|typescript)\b",
        types=_NOT_FILE,
    ),
    Rule(
        "desired_salary",
        pattern=r"salary|compensation expectation|desired (?:pay|compensation)|expected (?:pay|compensation)|pay expectation",
        types=_NOT_FILE,
    ),
    Rule("notice_period", pattern=r"notice period", types=_NOT_FILE),
    Rule(
        "earliest_start_date",
        pattern=r"start date|earliest\b.*\bstart|when can you start|available to start|date available|availability date",
        kind="date",
        types=_NOT_FILE,
    ),
    # cover letter as text
    Rule("cover_letter_text", pattern=r"cover ?letter", types=frozenset({"textarea", "text"})),
    # education
    Rule(
        "graduation_year",
        pattern=r"graduat\w*\b.*\b(?:year|date)|year of graduation|grad year|class of",
        types=_NOT_FILE,
    ),
    Rule(
        "degree",
        synonyms=("degree", "highest degree", "degree type", "level of education", "highest level of education",
                  "education level", "degree obtained"),
        types=_NOT_FILE,
        kind="choice",
    ),
    Rule(
        "school",
        synonyms=("school", "university", "college", "institution", "school name", "university name",
                  "college university", "educational institution"),
        types=_NOT_FILE,
        free_text_combobox=True,
    ),
    Rule(
        "major",
        synonyms=("major", "field of study", "discipline", "area of study", "concentration", "major field of study"),
        types=_NOT_FILE,
    ),
    # current job
    Rule(
        "current_title",
        synonyms=("current title", "job title", "current job title", "most recent title", "current position",
                  "current role", "most recent job title", "title"),
        exclude=r"desired|applying|position you are applying|dream|previous",
        types=_NOT_FILE,
    ),
    Rule(
        "current_employer",
        synonyms=("current employer", "current company", "employer", "most recent employer", "company",
                  "current or most recent company", "current or most recent employer", "organization",
                  "current organization"),
        exclude=r"previous|why|dream|hear about|website",
        types=_NOT_FILE,
    ),
    # names / contact
    Rule("first_name", synonyms=("first name", "given name", "fname", "legal first name", "first"),
         exclude=_PERSON_EXCLUDE, types=_NOT_FILE),
    Rule("last_name", synonyms=("last name", "family name", "surname", "lname", "legal last name", "last"),
         exclude=_PERSON_EXCLUDE, types=_NOT_FILE),
    Rule("full_name", synonyms=("full name", "name", "your name", "legal name", "full legal name", "candidate name"),
         exclude=_PERSON_EXCLUDE + r"|company|school|university|employer|first|last|middle|user ?name|file",
         types=_NOT_FILE),
    Rule("email", synonyms=("email", "email address", "e mail", "e mail address", "your email"),
         exclude=_PERSON_EXCLUDE + r"|confirm|re enter", types=_NOT_FILE),
    Rule("phone", synonyms=("phone", "phone number", "mobile", "mobile phone", "cell phone", "telephone",
                            "mobile number", "contact number", "primary phone"),
         exclude=_PERSON_EXCLUDE + r"|extension|type|country code", types=_NOT_FILE),
    # address
    Rule("street", synonyms=("address", "street address", "address line 1", "street", "address 1", "home address",
                             "mailing address"),
         exclude=r"email|e mail|web|url|line 2|address 2|ip", types=_NOT_FILE),
    Rule("zip_code", synonyms=("zip", "zip code", "postal code", "postcode", "zipcode", "zip postal code"), types=_NOT_FILE),
    Rule("city", synonyms=("city", "town", "city town"), exclude=r"state|country|birth", types=_NOT_FILE,
         free_text_combobox=True),
    Rule("state", synonyms=("state", "province", "state province", "region", "state region"),
         exclude=r"statement|country|city", types=_NOT_FILE, free_text_combobox=True),
    Rule("country", synonyms=("country", "country of residence", "country region", "nation"),
         pattern=r"(?:current |your )?country of (?:residence|current residence)|which country do you (?:live|reside)|country (?:do you|you) (?:currently )?(?:live|reside)",
         exclude=r"code|phone|citizenship|birth", types=_NOT_FILE, free_text_combobox=True),
    Rule("location", synonyms=("location", "current location", "city state", "where are you located",
                               "location city", "city and state", "your location"),
         exclude=r"preferred|desired|willing|office", types=_NOT_FILE, free_text_combobox=True),
]
RULES_BY_KEY = {r.key: r for r in RULES}


def build_profile_values(profile: Any, company: str = "", job_title: str = "") -> dict[str, Any]:
    """Flatten a Profile row (or dict) into rule-key -> value. Only facts the user entered."""
    get = (lambda k: (profile.get(k) or "")) if isinstance(profile, dict) else (lambda k: getattr(profile, k, "") or "")
    full = get("full_name").strip()
    parts = full.split()
    values: dict[str, Any] = {
        "full_name": full,
        # Splitting the user's own full name is derivation, not invention.
        "first_name": parts[0] if len(parts) >= 2 else "",
        "last_name": parts[-1] if len(parts) >= 2 else "",
        "location": ", ".join(x for x in (get("city"), get("state")) if x),
        "cover_letter_text": "",
        "cover_letter_file": "",
    }
    for k in (
        "email", "phone", "street", "city", "state", "zip_code", "country", "linkedin_url", "github_url",
        "portfolio_url", "resume_path", "authorized_to_work_us", "requires_sponsorship", "years_experience",
        "current_title", "current_employer", "degree", "school", "major", "graduation_year", "desired_salary",
        "willing_to_relocate", "earliest_start_date", "notice_period", "eeo_gender", "eeo_race", "eeo_veteran",
        "eeo_disability",
    ):
        values[k] = str(get(k)).strip()
    if values["resume_path"] and not os.path.isfile(values["resume_path"]):
        values["resume_path"] = ""
    auth, spons = normalize_text(values["authorized_to_work_us"]), normalize_text(values["requires_sponsorship"])
    if auth == "no" or spons == "yes":
        values["authorized_without_sponsorship"] = "no"
    elif auth == "yes" and spons == "no":
        values["authorized_without_sponsorship"] = "yes"
    else:
        values["authorized_without_sponsorship"] = ""  # unknown -> never guessed
    clp = str(get("cover_letter_path")).strip()
    if clp and os.path.isfile(clp):
        values["cover_letter_file"] = clp
    tmpl = str(get("cover_letter_template")).strip()
    if tmpl:
        values["cover_letter_text"] = tmpl.replace("{company}", company or "your company").replace(
            "{job_title}", job_title or "this role"
        )
    return values


# --------------------------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------------------------
def _phrase_in(phrase: str, text: str) -> bool:
    return bool(phrase) and f" {phrase} " in f" {text} "


def score_rule(rule: Rule, f: FormField) -> float:
    if rule.types is not None and f.field_type not in rule.types:
        return 0.0
    descs = f.descriptors()
    if not descs:
        return 0.0
    combined = " | ".join(descs)
    if rule.exclude and re.search(rule.exclude, combined):
        return 0.0
    best = 0.0
    if rule.pattern:
        # Regex rules are matched on the human-visible text first (label/aria/placeholder).
        if any(re.search(rule.pattern, d) for d in descs):
            best = 0.95
    for syn in rule.synonyms:
        syn_n = normalize_text(syn)
        for i, d in enumerate(descs):
            weight = 1.0 if i == 0 else 0.97  # label beats name/id
            if d == syn_n:
                best = max(best, 1.0 * weight)
                continue
            r = fuzz.ratio(d, syn_n) / 100.0
            if r >= 0.9:
                best = max(best, r * weight)
            syn_tokens = syn_n.split()
            d_tokens = d.split()
            if len(syn_tokens) >= 2 and _phrase_in(syn_n, d) and len(syn_tokens) / len(d_tokens) >= 0.6:
                best = max(best, 0.9 * weight)
    return best


def score_qa(item: QAItem, f: FormField) -> float:
    pat = item.pattern.strip()
    if not pat:
        return 0.0
    descs = f.descriptors()
    if not descs:
        return 0.0
    q = descs[0]
    if item.match_type == "regex":
        try:
            return 0.97 if any(re.search(pat, d, re.IGNORECASE) for d in descs[:3]) else 0.0
        except re.error:
            return 0.0
    pn = normalize_text(pat)
    if not pn:
        return 0.0
    if pn == q:
        return 1.0
    if item.match_type == "exact":
        r = fuzz.ratio(pn, q) / 100.0
        return r if r >= 0.95 else 0.0
    # contains
    if any(_phrase_in(pn, d) for d in descs[:3]):
        return 0.93
    r = fuzz.token_sort_ratio(pn, q) / 100.0
    return r if r >= 0.9 else 0.0


# --------------------------------------------------------------------------------------------
# Resolution
# --------------------------------------------------------------------------------------------
def _resolve_value(f: FormField, raw: Any, rule: Optional[Rule]) -> tuple[Optional[Any], Optional[str]]:
    """Convert a raw answer to what the field needs. Returns (value, option) or (None, None)."""
    if raw is None:
        return None, None
    if isinstance(raw, str) and not raw.strip():
        return None, None
    t = f.field_type
    if t == "file":
        return (raw, None) if isinstance(raw, str) and os.path.isfile(raw) else (None, None)
    if t == "checkbox":
        s = str(raw)
        if _is_yes(s):
            return True, None
        if _is_no(s):
            return False, None
        return None, None
    if t in ("select", "radio", "checkbox_group") or (t == "combobox" and f.options):
        opt = choose_option(raw, f.options)
        if opt is not None:
            return opt, opt
        if t == "combobox" and rule is not None and rule.free_text_combobox:
            return str(raw), None
        return None, None
    if t == "combobox":
        # Options unknown: free-text rules and Q&A answers may be typed; yes/no/choice rules may not.
        if rule is None or rule.kind in ("text", "date") or rule.free_text_combobox:
            return str(raw), None
        return None, None
    # Plain text-ish inputs
    s = str(raw)
    if rule is not None and rule.kind == "bool":
        s = "Yes" if _is_yes(s) else "No" if _is_no(s) else s
    if rule is not None and rule.kind == "date":
        s = format_date_for_field(s, f)
    return s, None


def format_date_for_field(iso: str, f: FormField) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    if f.field_type == "date":
        return d.isoformat()
    ph = (f.placeholder or "").lower()
    if "dd/mm" in ph:
        return d.strftime("%d/%m/%Y")
    if "mm/dd" in ph or "mm-dd" in ph:
        return d.strftime("%m/%d/%Y") if "/" in ph else d.strftime("%m-%d-%Y")
    if "yyyy-mm-dd" in ph:
        return d.isoformat()
    return d.strftime("%m/%d/%Y")


def match_field(f: FormField, profile_values: dict[str, Any], qa: Iterable[QAItem]) -> Optional[FieldAnswer]:
    candidates: list[tuple[float, str, Any, Optional[Rule]]] = []
    for item in qa:
        s = score_qa(item, f)
        if s >= MATCH_THRESHOLD:
            candidates.append((s + 0.02, f"qa:{item.id}", item.answer, None))  # user answers win ties
    for rule in RULES:
        s = score_rule(rule, f)
        if s >= MATCH_THRESHOLD:
            candidates.append((s, f"profile:{rule.key}", profile_values.get(rule.key, ""), rule))
    candidates.sort(key=lambda c: c[0], reverse=True)
    for score, source, raw, rule in candidates:
        value, option = _resolve_value(f, raw, rule)
        if value is not None:
            return FieldAnswer(f.key, f.question, value, source, round(min(score, 1.0), 3), option)
    return None


def match_form(fields: Sequence[FormField], profile_values: dict[str, Any], qa: Sequence[QAItem]) -> MatchOutcome:
    out = MatchOutcome()
    for f in fields:
        ans = match_field(f, profile_values, qa)
        if ans is not None:
            out.answers.append(ans)
        elif f.required:
            out.unresolved_required.append(f)
        else:
            out.unresolved_optional.append(f)
    return out
