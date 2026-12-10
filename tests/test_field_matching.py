import pytest

from app.services.field_matcher import (
    FormField,
    QAItem,
    build_profile_values,
    choose_option,
    clean_label,
    humanize,
    match_field,
    match_form,
)

PROFILE = {
    "full_name": "Jane Q Doe",
    "email": "jane@example.com",
    "phone": "+1 555 123 4567",
    "street": "1 Main St",
    "city": "Brooklyn",
    "state": "NY",
    "zip_code": "11201",
    "country": "United States",
    "linkedin_url": "https://linkedin.com/in/jane",
    "github_url": "https://github.com/jane",
    "portfolio_url": "",  # intentionally empty -> must never be guessed
    "authorized_to_work_us": "yes",
    "requires_sponsorship": "no",
    "years_experience": "6",
    "current_title": "Software Engineer",
    "current_employer": "Initech",
    "degree": "Bachelor's",
    "school": "State University",
    "major": "Computer Science",
    "graduation_year": "2018",
    "desired_salary": "150000",
    "willing_to_relocate": "no",
    "earliest_start_date": "2027-01-15",
    "notice_period": "2 weeks",
    "eeo_gender": "I prefer not to answer",
    "eeo_race": "I prefer not to answer",
    "eeo_veteran": "I prefer not to answer",
    "eeo_disability": "I prefer not to answer",
    "cover_letter_template": "Dear {company} team, I want the {job_title} role.",
}
VALUES = build_profile_values(PROFILE, company="Acme", job_title="Backend Engineer")
QA = [QAItem(1, "how did you hear about", "Company website", "contains")]


def ff(label="", ftype="text", required=True, options=None, name="", placeholder="", aria=""):
    return FormField(key=label or name or placeholder, field_type=ftype, label=label, name=name,
                     placeholder=placeholder, aria_label=aria, required=required, options=options or [])


def answer(field, qa=QA):
    return match_field(field, VALUES, qa)


@pytest.mark.parametrize(
    "label,expected",
    [
        ("First Name *", "Jane"),
        ("Legal first name", "Jane"),
        ("Last Name", "Doe"),
        ("Full Name", "Jane Q Doe"),
        ("Name", "Jane Q Doe"),
        ("Email", "jane@example.com"),
        ("E-mail Address", "jane@example.com"),
        ("Phone Number", "+1 555 123 4567"),
        ("LinkedIn Profile", "https://linkedin.com/in/jane"),
        ("GitHub URL", "https://github.com/jane"),
        ("Current Company", "Initech"),
        ("Current Title", "Software Engineer"),
        ("City", "Brooklyn"),
        ("ZIP / Postal Code", "11201"),
        ("Location (City)", "Brooklyn, NY"),
        ("School", "State University"),
        ("Field of Study", "Computer Science"),
        ("How many years of professional experience do you have?", "6"),
        ("What are your salary expectations?", "150000"),
        ("Notice period", "2 weeks"),
        ("How did you hear about this job?", "Company website"),
    ],
)
def test_text_fields_match_by_label(label, expected):
    a = answer(ff(label))
    assert a is not None, label
    assert a.value == expected


def test_matches_by_name_id_placeholder_and_aria():
    assert answer(ff(name="job_application[first_name]")).value == "Jane"
    assert answer(ff(name="lastName")).value == "Doe"
    assert answer(ff(placeholder="Email address")).value == "jane@example.com"
    assert answer(ff(aria="Phone")).value == "+1 555 123 4567"


@pytest.mark.parametrize(
    "label",
    [
        "Name of your previous manager",
        "Emergency contact name",
        "Reference phone number",
        "Preferred first name",
        "Company name of your reference",
        "Confirm email",
        "What is your favourite programming language?",
        "How many years of Python experience do you have?",
    ],
)
def test_never_guesses_unrelated_questions(label):
    assert answer(ff(label)) is None, label


def test_empty_profile_value_is_not_invented():
    assert answer(ff("Portfolio")) is None
    assert answer(ff("Website", required=False)) is None


def test_yes_no_radio_and_sponsorship_vs_authorization():
    yn = ["Yes", "No"]
    auth = answer(ff("Are you legally authorized to work in the United States?", "radio", options=yn))
    assert auth.option == "Yes"
    spons = answer(ff("Will you now or in the future require sponsorship for employment visa status (e.g. H-1B)?",
                      "radio", options=yn))
    assert spons.option == "No"
    combo = answer(ff("Are you authorized to work in the US without the need for sponsorship?", "select", options=yn))
    assert combo.option == "Yes"
    # When the facts conflict / are unknown, the combined question is left for review.
    vals = build_profile_values({**PROFILE, "requires_sponsorship": ""})
    q = ff("Are you authorized to work in the US without the need for sponsorship?", "select", options=yn)
    assert match_field(q, vals, []) is None


def test_relocation_text_answer():
    assert answer(ff("Are you willing to relocate?")).value == "No"


def test_eeo_defaults_pick_decline_option():
    g = answer(ff("Gender", "select", options=["Male", "Female", "Non-binary", "Decline To Self Identify"]))
    assert g.option == "Decline To Self Identify"
    v = answer(ff("Veteran Status", "select", options=[
        "I am not a protected veteran", "I identify as one or more of the classifications of protected veteran",
        "I don't wish to answer"]))
    assert v.option == "I don't wish to answer"
    d = answer(ff("Disability Status", "radio", options=[
        "Yes, I have a disability (or previously had a disability)", "No, I do not have a disability",
        "I do not want to answer"]))
    assert d.option == "I do not want to answer"
    h = answer(ff("Are you Hispanic/Latino?", "select", options=["Yes", "No", "Decline to self-identify"]))
    assert h.option == "Decline to self-identify"


def test_eeo_without_decline_option_goes_to_review():
    assert answer(ff("Gender", "select", options=["Male", "Female"])) is None


def test_select_state_abbreviation_and_country_alias():
    s = answer(ff("State", "select", options=["New Jersey", "New York", "Ohio"]))
    assert s.option == "New York"
    c = answer(ff("Country", "select", options=["Canada", "United States of America", "Mexico"]))
    assert c.option == "United States of America"


def test_years_into_range_options():
    a = answer(ff("Years of experience", "select", options=["0-2 years", "3-5 years", "6-9 years", "10+ years"]))
    assert a.option == "6-9 years"


def test_date_formats():
    assert answer(ff("Earliest start date", "date")).value == "2027-01-15"
    assert answer(ff("When can you start?", placeholder="MM/DD/YYYY")).value == "01/15/2027"


def test_cover_letter_template_placeholders():
    a = answer(ff("Cover Letter", "textarea"))
    assert a.value == "Dear Acme team, I want the Backend Engineer role."


def test_file_upload_needs_real_file(tmp_path):
    f = ff("Resume/CV", "file")
    assert answer(f) is None  # no resume uploaded -> unresolved
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    vals = build_profile_values({**PROFILE, "resume_path": str(pdf)})
    assert match_field(f, vals, []).value == str(pdf)


def test_qa_bank_exact_and_regex_and_priority():
    qa = [
        QAItem(5, "Why do you want to work here?", "I like your mission.", "exact"),
        QAItem(6, r"^are you (at least )?18", "Yes", "regex"),
        QAItem(7, "current company", "Initrode (override)", "contains"),
    ]
    assert match_field(ff("Why do you want to work here? *", "textarea"), VALUES, qa).value == "I like your mission."
    assert match_field(ff("Are you at least 18 years of age?", "radio", options=["Yes", "No"]), VALUES, qa).option == "Yes"
    # user Q&A wins over the profile on ties
    assert match_field(ff("Current Company"), VALUES, qa).value == "Initrode (override)"


def test_checkbox_consent_requires_explicit_answer():
    f = ff("I agree to the privacy policy", "checkbox")
    assert answer(f) is None
    qa = [QAItem(9, "privacy policy", "Yes")]
    assert match_field(f, VALUES, qa).value is True


def test_match_form_flags_required_unknowns():
    fields = [
        ff("First Name"),
        ff("Describe a time you failed", "textarea"),
        ff("Twitter handle", required=False),
    ]
    out = match_form(fields, VALUES, QA)
    assert [a.value for a in out.answers] == ["Jane"]
    assert [f.label for f in out.unresolved_required] == ["Describe a time you failed"]
    assert [f.label for f in out.unresolved_optional] == ["Twitter handle"]
    assert not out.can_submit


def test_choose_option_is_conservative():
    assert choose_option("yes", ["Yes", "No"]) == "Yes"
    assert choose_option("no", ["Yes, I will", "No, I won't"]) == "No, I won't"
    assert choose_option("yes", ["Yes - full time", "Yes - part time", "No"]) is None  # ambiguous
    assert choose_option("Banana", ["Apple", "Cherry"]) is None
    assert choose_option("", ["Apple"]) is None


def test_helpers():
    assert clean_label("First Name *") == "First Name"
    assert clean_label("Email (required)") == "Email"
    assert humanize("job_application[first_name]") == "first name"
    assert humanize("firstName") == "first name"


def test_country_of_residence_question():
    f = ff("What is your current country of residence?", "combobox", options=["Canada", "United States", "Mexico"])
    assert answer(f).option == "United States"


def test_combobox_search_variants():
    from app.automation.filler import search_variants

    assert search_variants("Saint Louis University") == ["Saint Louis University", "St. Louis University"]
    assert "Saint Louis University" in search_variants("St. Louis University")
    assert search_variants("Stanford University") == ["Stanford University"]  # no false "St" match
    assert "Arts and Sciences" in search_variants("Arts & Sciences")
