"""Detect CAPTCHAs / login walls. JobPilot never tries to solve or bypass them."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page

CAPTCHA_FRAME_RE = re.compile(
    r"recaptcha/(?:api2|enterprise)/(?:anchor|bframe)|hcaptcha\.com|challenges\.cloudflare\.com|turnstile|arkoselabs|funcaptcha",
    re.IGNORECASE,
)
CAPTCHA_TEXT_RE = re.compile(
    r"verify (?:that )?you are (?:a )?human|i'?m not a robot|complete the security check|are you a robot|press and hold",
    re.IGNORECASE,
)
LOGIN_TEXT_RE = re.compile(
    r"\b(sign in|log in|login|create (?:an )?account|forgot (?:your )?password)\b", re.IGNORECASE
)


def detect_captcha(page: "Page") -> Optional[str]:
    """Return a description if a CAPTCHA challenge is VISIBLE (invisible score-based ones are ignored)."""
    for fr in page.frames:
        url = fr.url or ""
        if CAPTCHA_FRAME_RE.search(url):
            # Invisible/score-based reCAPTCHA only shows a corner badge: that is not a challenge.
            if "size=invisible" in url:
                continue
            try:
                el = fr.frame_element()
                if el.evaluate("e => !!e.closest('.grecaptcha-badge')"):
                    continue
                box = el.bounding_box()
                # Idle challenge frames are parked off-screen (top: -10000px) until triggered.
                if box and box["width"] > 30 and box["height"] > 30 and box["y"] > -1000 and box["x"] > -1000 \
                        and el.is_visible():
                    return f"CAPTCHA challenge visible ({url.split('?')[0]})"
            except Exception:  # noqa: BLE001
                continue
    try:
        body = page.locator("body").inner_text(timeout=3000)[:20000]
    except Exception:  # noqa: BLE001
        body = ""
    m = CAPTCHA_TEXT_RE.search(body)
    if m:
        return f"CAPTCHA text on page: '{m.group(0)}'"
    return None


def detect_login_wall(page: "Page") -> Optional[str]:
    url = page.url.lower()
    if re.search(r"/(login|signin|sign-in|sign_in|auth|sso)\b", url):
        return f"Login page ({page.url})"
    try:
        if page.locator("input[type=password]:visible").count() > 0:
            return "Password field present (account login/creation required)"
        body = page.locator("body").inner_text(timeout=3000)[:5000]
    except Exception:  # noqa: BLE001
        return None
    fields = page.locator("input:visible, textarea:visible, select:visible").count()
    if LOGIN_TEXT_RE.search(body) and fields <= 3 and re.search(r"create account|sign in", body, re.IGNORECASE):
        return "Sign-in / create-account wall"
    return None
