async function request(method, path, body, isForm = false) {
  const opts = { method, headers: {} }
  if (body !== undefined) {
    if (isForm) opts.body = body
    else {
      opts.headers['Content-Type'] = 'application/json'
      opts.body = JSON.stringify(body)
    }
  }
  const res = await fetch(path, opts)
  const text = await res.text()
  const data = text ? (() => { try { return JSON.parse(text) } catch { return text } })() : null
  if (!res.ok) {
    const detail = data?.detail
    const msg = Array.isArray(detail) ? detail.map((d) => `${d.loc?.slice(-1)}: ${d.msg}`).join('; ') : detail || res.statusText
    throw new Error(msg)
  }
  return data
}

export const api = {
  get: (p) => request('GET', p),
  post: (p, b) => request('POST', p, b ?? {}),
  put: (p, b) => request('PUT', p, b),
  del: (p) => request('DELETE', p),
  upload: (p, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return request('POST', p, fd, true)
  },
}

export const STATUS = {
  queued: { label: 'Queued', cls: 'bg-slate-100 text-slate-700' },
  in_progress: { label: 'In progress', cls: 'bg-blue-100 text-blue-700' },
  applied: { label: 'Applied', cls: 'bg-emerald-100 text-emerald-700' },
  dry_run_complete: { label: 'Dry run done', cls: 'bg-teal-100 text-teal-700' },
  skipped_blocked: { label: 'Blocked company', cls: 'bg-rose-100 text-rose-700' },
  skipped: { label: 'Skipped', cls: 'bg-slate-100 text-slate-500' },
  needs_review: { label: 'Needs review', cls: 'bg-amber-100 text-amber-800' },
  manual_action_needed: { label: 'Manual action', cls: 'bg-orange-100 text-orange-800' },
  failed: { label: 'Failed', cls: 'bg-red-100 text-red-700' },
}

// Job posting date as "Nov 19, 2026 · 21d ago".
export function fmtPosted(v) {
  if (!v) return '—'
  const d = new Date(String(v).endsWith('Z') || String(v).includes('+') ? v : v + 'Z')
  const days = Math.floor((Date.now() - d.getTime()) / 86400000)
  const ago = days <= 0 ? 'today' : days === 1 ? '1d ago' : `${days}d ago`
  return `${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })} · ${ago}`
}

export function fmtDate(v) {
  if (!v) return ''
  const d = new Date(String(v).endsWith('Z') || String(v).includes('+') ? v : v + 'Z')
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
