"""Apply FieldAnswers to the live form."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rapidfuzz import fuzz

from ..services.field_matcher import FieldAnswer, FormField
from ..utils import normalize_text

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Frame

log = logging.getLogger("jobpilot.filler")


@dataclass
class FillResult:
    answer: FieldAnswer
    ok: bool
    error: str = ""


def _loc(frame: "Frame", key: str):
    return frame.locator(f'[data-jobpilot-id="{key}"]')


_VARIANTS = [
    (r"\bSaint\b", "St."), (r"\bSt\.?(?=\s)", "Saint"),
    (r"\bMount\b", "Mt."), (r"\bMt\.?(?=\s)", "Mount"),
    (r"\s&\s", " and "), (r"\sand\s", " & "),
]


def search_variants(text: str) -> list[str]:
    """The text plus common spelling variants ("Saint Louis University" -> "St. Louis University").

    Searchable dropdowns often return "No options" unless the typed text matches their own spelling.
    """
    out = [text]
    for pattern, repl in _VARIANTS:
        alt = re.sub(pattern, repl, text, flags=re.IGNORECASE)
        if alt != text and alt not in out:
            out.append(alt)
    return out


def _read_options(frame: "Frame", opts) -> list[str]:
    # Some dropdowns (e.g. Greenhouse "School") search a server, so options can take a few seconds.
    texts: list[str] = []
    for _ in range(12):
        frame.wait_for_timeout(400)
        new = [t.strip() for t in opts.all_inner_texts()]
        if new and new == texts and not any("loading" in t.lower() for t in new):
            break
        if not new and frame.locator("[class*=menu-notice--no-options]:visible").count():
            break
        texts = new
    return texts


def _fill_combobox(frame: "Frame", key: str, text: str) -> bool:
    loc = _loc(frame, key)
    loc.click(timeout=5000)
    opts = frame.locator("[role=option]:visible")
    for variant in search_variants(text):
        loc.fill("")
        loc.type(variant, delay=30)
        texts = _read_options(frame, opts)
        target = normalize_text(variant)
        best_i, best_s = -1, 0
        for i, t in enumerate(texts):
            s = 100 if normalize_text(t) == target else fuzz.token_sort_ratio(normalize_text(t), target)
            if s > best_s:
                best_i, best_s = i, s
        if best_i >= 0 and best_s >= 85:
            opts.nth(best_i).click()
        elif len(texts) == 1 and target in normalize_text(texts[0]):
            opts.first.click()
        else:
            continue
        frame.wait_for_timeout(300)
        return True
    loc.press("Escape")
    return False


_HIDDEN_CHECKBOX_JS = """(el, want) => {
  // Ashby-style Yes/No questions: a hidden checkbox plus visible "Yes" / "No" buttons.
  let c = el.parentElement;
  for (let i = 0; i < 4 && c; i++, c = c.parentElement) {
    const btns = [...c.querySelectorAll('button')].filter(b => /^(yes|no)$/i.test(b.textContent.trim()));
    if (btns.length === 2) {
      btns.find(b => b.textContent.trim().toLowerCase() === (want ? 'yes' : 'no')).click();
      return 'button';
    }
  }
  if (el.checked !== want) el.click();
  return 'js';
}"""


def _set_checkbox(frame: "Frame", key: str, want: bool) -> None:
    loc = _loc(frame, key)
    try:
        (loc.check if want else loc.uncheck)(force=True, timeout=3000)
    except Exception:  # noqa: BLE001  - styled widgets hide the real input; fall back to JS
        loc.evaluate(_HIDDEN_CHECKBOX_JS, want)
        frame.wait_for_timeout(300)


def fill_answers(
    frame: "Frame", fields: list[FormField], answers: list[FieldAnswer], option_keys: dict[str, list[str]]
) -> list[FillResult]:
    by_key = {f.key: f for f in fields}
    results: list[FillResult] = []
    for a in answers:
        f = by_key[a.field_key]
        try:
            t = f.field_type
            if t == "file":
                _loc(frame, f.key).set_input_files(str(a.value))
                frame.wait_for_timeout(1500)  # let upload widgets process
            elif t == "select":
                _loc(frame, f.key).select_option(label=a.option or str(a.value))
            elif t in ("radio", "checkbox_group"):
                idx = f.options.index(a.option)  # type: ignore[arg-type]
                _loc(frame, option_keys[f.key][idx]).check(force=True)
            elif t == "checkbox":
                _set_checkbox(frame, f.key, a.value is True)
            elif t == "combobox":
                if not _fill_combobox(frame, f.key, a.option or str(a.value)):
                    results.append(FillResult(a, False, "no matching dropdown option"))
                    continue
            else:
                loc = _loc(frame, f.key)
                loc.fill(str(a.value))
                if t == "text" and (f.placeholder or "").lower().startswith(("mm", "dd", "yyyy")):
                    loc.press("Tab")  # close date pickers
            results.append(FillResult(a, True))
        except Exception as exc:  # noqa: BLE001
            log.warning("fill failed for %r: %s", a.question, exc)
            results.append(FillResult(a, False, str(exc)[:300]))
    return results
