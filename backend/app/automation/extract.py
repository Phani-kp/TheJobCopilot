"""Enumerate the visible form fields on a page/frame as FormField objects."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..services.field_matcher import FormField

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Frame

# Runs in the page. Tags every field with data-jobpilot-id so Python can address it later.
EXTRACT_JS = r"""
() => {
  const txt = el => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const visible = el => {
    if (!el) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const byIds = ids => ids.split(/\s+/).map(id => txt(document.getElementById(id))).join(' ').trim();
  const labelOf = el => {
    let t = '';
    const lb = el.getAttribute('aria-labelledby');
    if (lb) t = byIds(lb);
    if (!t && el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l) t = txt(l);
    }
    if (!t) { const l = el.closest('label'); if (l) t = txt(l); }
    if (!t) {
      let c = el.parentElement;
      for (let i = 0; i < 4 && c && !t; i++, c = c.parentElement) {
        const l = c.querySelector(':scope > label, :scope > legend, :scope > .label, :scope > [class*="label" i], :scope > [class*="question" i]');
        if (l && !l.contains(el)) t = txt(l);
      }
    }
    return t;
  };
  const groupLabel = (el) => {
    const fs = el.closest('fieldset');
    if (fs) { const lg = fs.querySelector('legend'); if (lg && txt(lg)) return txt(lg); }
    const g = el.closest('[role="radiogroup"],[role="group"]');
    if (g) {
      const lb = g.getAttribute('aria-labelledby');
      if (lb && byIds(lb)) return byIds(lb);
      if (g.getAttribute('aria-label')) return g.getAttribute('aria-label');
    }
    let c = el.parentElement;
    for (let i = 0; i < 6 && c; i++, c = c.parentElement) {
      const same = el.name ? c.querySelectorAll(`input[name="${CSS.escape(el.name)}"]`).length : 0;
      if (same > 1 || i >= 2) {
        const cands = c.querySelectorAll(':scope > label, :scope > legend, :scope > div > label:not(:has(input)), :scope > [class*="label" i], :scope > [class*="question" i], :scope > p, :scope > span, :scope > h3, :scope > h4');
        for (const l of cands) { if (!l.querySelector('input') && txt(l)) return txt(l); }
      }
    }
    return labelOf(el);
  };
  const isReq = (el, label) =>
    el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label) || /\*/.test(label.slice(-3)) || /\(required\)/i.test(label);

  let n = 0;
  const tag = el => { if (!el.dataset.jobpilotId) el.dataset.jobpilotId = 'jp-' + (++n) + '-' + Math.random().toString(36).slice(2, 6); return el.dataset.jobpilotId; };
  const out = [];
  const groups = {};
  const els = document.querySelectorAll('input, textarea, select');
  for (const el of els) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'password', 'search'].includes(type)) continue;
    if (el.disabled || el.readOnly && type !== 'file') continue;
    // Shadow inputs that custom dropdowns use only for native "required" validation.
    if (type !== 'file' && (el.getAttribute('aria-hidden') === 'true' || (el.tabIndex < 0 && getComputedStyle(el).opacity === '0'))) continue;
    if (type !== 'file' && !visible(el) && !(type === 'radio' || type === 'checkbox')) continue;
    if ((type === 'radio' || type === 'checkbox') && !visible(el) && !visible(el.closest('label') || el.parentElement)) continue;
    const label = labelOf(el);
    if (type === 'radio' || (type === 'checkbox' && el.name && document.querySelectorAll(`input[type=checkbox][name="${CSS.escape(el.name)}"]`).length > 1)) {
      const gkey = type + ':' + (el.name || tag(el));
      if (!groups[gkey]) {
        const gl = groupLabel(el);
        groups[gkey] = { key: 'group:' + gkey, field_type: type === 'radio' ? 'radio' : 'checkbox_group',
          label: gl, name: el.name || '', id: '', placeholder: '', aria_label: '', required: isReq(el, gl),
          options: [], option_keys: [] };
        out.push(groups[gkey]);
      }
      groups[gkey].options.push(label || el.value);
      groups[gkey].option_keys.push(tag(el));
      if (el.required) groups[gkey].required = true;
      continue;
    }
    let ftype = type;
    if (el.tagName === 'TEXTAREA') ftype = 'textarea';
    else if (el.tagName === 'SELECT') ftype = 'select';
    else if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list' || /select__input/.test(el.className)) ftype = 'combobox';
    else if (!['text','email','tel','url','number','date','file','checkbox'].includes(type)) ftype = 'text';
    const options = ftype === 'select'
      ? Array.from(el.options).filter(o => o.value !== '' && !/^(select|choose|please select|--)/i.test(o.text.trim())).map(o => o.text.trim())
      : [];
    out.push({ key: tag(el), field_type: ftype, label, name: el.name || '', id: el.id || '',
      placeholder: el.getAttribute('placeholder') || '', aria_label: el.getAttribute('aria-label') || '',
      required: isReq(el, label), options, option_keys: [], accept: el.getAttribute('accept') || '' });
  }
  return out;
}
"""


def extract_fields(frame: "Frame") -> tuple[list[FormField], dict[str, list[str]]]:
    """Returns (fields, option_keys) where option_keys maps a group field key to its options'
    element ids (same order as FormField.options)."""
    raw = frame.evaluate(EXTRACT_JS)
    fields: list[FormField] = []
    option_keys: dict[str, list[str]] = {}
    for r in raw:
        fields.append(
            FormField(
                key=r["key"],
                field_type=r["field_type"],
                label=r.get("label", ""),
                name=r.get("name", ""),
                id=r.get("id", ""),
                placeholder=r.get("placeholder", ""),
                aria_label=r.get("aria_label", ""),
                required=bool(r.get("required")),
                options=list(r.get("options") or []),
            )
        )
        if r.get("option_keys"):
            option_keys[r["key"]] = list(r["option_keys"])
    return fields, option_keys


def load_combobox_options(frame: "Frame", fields: list[FormField]) -> None:
    """Open each custom dropdown briefly to read its options (needed to choose without guessing)."""
    for f in fields:
        if f.field_type != "combobox" or f.options:
            continue
        loc = frame.locator(f'[data-jobpilot-id="{f.key}"]')
        try:
            loc.click(timeout=3000)
            frame.wait_for_timeout(400)
            opts = frame.locator("[role=option]:visible")
            f.options = [t.strip() for t in opts.all_inner_texts() if t.strip()][:300]
            loc.press("Escape")
            frame.wait_for_timeout(150)
        except Exception:  # noqa: BLE001
            continue
