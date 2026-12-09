import { useEffect, useState } from 'react'
import { api } from '../api'
import { useToast } from '../App'
import { Field, ListInput, PageHeader } from '../components/ui'

const LEVELS = ['intern', 'entry', 'mid', 'senior', 'staff', 'manager']
const WORKPLACE = ['remote', 'hybrid', 'onsite']

function Checks({ options, value, onChange }) {
  const v = value || []
  return (
    <div className="flex flex-wrap gap-3">
      {options.map((o) => (
        <label key={o} className="flex items-center gap-1.5 text-sm capitalize">
          <input type="checkbox" checked={v.includes(o)} onChange={(e) => onChange(e.target.checked ? [...v, o] : v.filter((x) => x !== o))} />
          {o}
        </label>
      ))}
    </div>
  )
}

export default function Search() {
  const notify = useToast()
  const [s, setS] = useState(null)
  const [sources, setSources] = useState([])
  const [urls, setUrls] = useState('')
  const [results, setResults] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.get('/api/settings').then(setS); api.get('/api/sources').then(setSources) }, [])
  if (!s) return null
  const search = s.search || {}
  const setSearch = (k, v) => setS({ ...s, search: { ...search, [k]: v } })

  const save = async (silent) => {
    try { const r = await api.put('/api/settings', s); setS(r); if (!silent) notify('Search settings saved'); return true } catch (e) { notify(e.message, 'error'); return false }
  }
  const discover = async () => {
    setBusy(true)
    if (await save(true)) {
      try {
        const r = await api.post('/api/discovery/run')
        notify(`Discovery: ${r.found} found, ${r.matched} matched filters, ${r.queued} queued, ${r.blocked} blocked, ${r.duplicate} duplicates`)
        if (r.errors?.length) notify(`Errors: ${r.errors.join(' | ')}`, 'error')
      } catch (e) { notify(e.message, 'error') }
    }
    setBusy(false)
  }
  const queueUrls = async () => {
    setBusy(true)
    try {
      const r = await api.post('/api/jobs/manual', { urls: urls.split(/\s+/).filter(Boolean) })
      setResults(r.results); setUrls('')
    } catch (e) { notify(e.message, 'error') }
    setBusy(false)
  }

  return (
    <div>
      <PageHeader title="Search & Queue" subtitle="Where JobPilot looks for jobs and what it keeps.">
        <button className="btn-secondary" onClick={() => save(false)}>Save</button>
        <button className="btn-primary" disabled={busy} onClick={discover}>{busy ? 'Working…' : 'Save & discover now'}</button>
      </PageHeader>

      <div className="card mb-5 p-5">
        <h2 className="mb-4 font-semibold">Filters</h2>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Job titles (any of; matched against the title)"><ListInput value={search.titles} onChange={(v) => setSearch('titles', v)} placeholder="software engineer, backend engineer" /></Field>
          <Field label="Keywords (any of; title or description)"><ListInput value={search.keywords} onChange={(v) => setSearch('keywords', v)} placeholder="python, fastapi" /></Field>
          <Field label="Locations (any of; add “remote” to include remote jobs anywhere)"><ListInput value={search.locations} onChange={(v) => setSearch('locations', v)} placeholder="New York, remote" /></Field>
          <Field label="Exclude title words"><ListInput value={search.exclude_keywords} onChange={(v) => setSearch('exclude_keywords', v)} placeholder="clearance, sales" /></Field>
          <Field label="Workplace type (none = all)"><Checks options={WORKPLACE} value={search.workplace_types} onChange={(v) => setSearch('workplace_types', v)} /></Field>
          <Field label="Experience level (inferred from title; none = all)"><Checks options={LEVELS} value={search.experience_levels} onChange={(v) => setSearch('experience_levels', v)} /></Field>
          <Field label="Posted within (days, blank = any)">
            <input type="number" min="0" className="input w-32" value={search.posted_within_days ?? ''} onChange={(e) => setSearch('posted_within_days', e.target.value === '' ? null : Number(e.target.value))} />
          </Field>
        </div>
      </div>

      <div className="card mb-5 p-5">
        <h2 className="font-semibold">Sources & company boards</h2>
        <p className="mb-4 text-sm text-slate-500">
          ATS job boards are per company, so list the companies you want JobPilot to watch. Only public job-board APIs are used. Turn a source off to stop both discovery and applying through it.
        </p>
        <div className="space-y-4">
          {sources.map((src) => (
            <div key={src.name} className="grid items-start gap-3 md:grid-cols-[180px_1fr]">
              <label className="flex items-center gap-2 pt-1.5 text-sm font-medium">
                <input type="checkbox" checked={!!s.sources_enabled?.[src.name]} onChange={(e) => setS({ ...s, sources_enabled: { ...s.sources_enabled, [src.name]: e.target.checked } })} />
                {src.display_name}
              </label>
              <Field label={src.board_help}>
                <ListInput value={s.source_boards?.[src.name] || []} onChange={(v) => setS({ ...s, source_boards: { ...s.source_boards, [src.name]: v } })} placeholder="comma or newline separated" />
              </Field>
            </div>
          ))}
        </div>
        {s.sources_enabled?.workday && <p className="mt-3 text-xs text-amber-700">Workday almost always requires creating an account. JobPilot never logs in for you, so Workday jobs usually end as “Manual action needed”.</p>}
      </div>

      <div className="card p-5">
        <h2 className="font-semibold">Paste job URLs</h2>
        <p className="mb-3 text-sm text-slate-500">One per line. Supported: Greenhouse, Lever, Ashby, SmartRecruiters, Workday. Filters are skipped for pasted URLs; the block list is not.</p>
        <textarea className="input font-mono" rows={5} value={urls} onChange={(e) => setUrls(e.target.value)} placeholder="https://job-boards.greenhouse.io/acme/jobs/123456" />
        <button className="btn-primary mt-3" disabled={busy || !urls.trim()} onClick={queueUrls}>Add to queue</button>
        {results && (
          <ul className="mt-4 space-y-1 text-sm">
            {results.map((r, i) => (
              <li key={i} className={r.outcome === 'queued' ? 'text-emerald-700' : r.outcome === 'blocked' ? 'text-rose-700' : 'text-slate-500'}>
                <b>{r.outcome}</b> — {r.url} {r.detail && `(${r.detail})`}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
