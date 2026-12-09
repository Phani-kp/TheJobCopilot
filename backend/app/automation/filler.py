"""Apply FieldAnswers to the live form."""
from __future__ import annotations

import logging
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


def _fill_combobox(frame: "Frame", key: str, text: str) -> bool:
    loc = _loc(frame, key)
    loc.click(timeout=5000)
    loc.fill("")
    loc.type(text, delay=30)
    frame.wait_for_timeout(900)
    opts = frame.locator("[role=option]:visible")
    texts = [t.strip() for t in opts.all_inner_texts()]
    target = normalize_text(text)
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
        loc.press("Escape")
        return False
    frame.wait_for_timeout(300)
    return True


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
                if a.value is True:
                    _loc(frame, f.key).check(force=True)
                else:
                    _loc(frame, f.key).uncheck(force=True)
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
