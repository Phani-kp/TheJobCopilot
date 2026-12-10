import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, fmtDate, fmtPosted, STATUS } from '../api'
import { useToast } from '../App'
import { Modal, PageHeader, StatusBadge } from '../components/ui'

function Stat({ label, value, tone = 'text-slate-900', to }) {
  const body = (
    <div className="card px-4 py-3">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${tone}`}>{value ?? '–'}</div>
    </div>
  )
  return to ? <Link to={to}>{body}</Link> : body
}

function WorkerBar({ status, onAction, busy }) {
  if (!status) return null
  const stateCls = { running: 'bg-emerald-500', paused: 'bg-amber-500', stopped: 'bg-slate-400' }[status.state]
  return (
    <div className="card mb-6 flex flex-wrap items-center justify-between gap-4 px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
        <div className="flex items-center gap-2">
          <span className={`h-2.5 w-2.5 rounded-full ${stateCls}`} />
          <span className="font-semibold capitalize">{status.state}</span>
        </div>
        <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${status.dry_run ? 'bg-teal-100 text-teal-800' : 'bg-rose-100 text-rose-700'}`}>
          {status.dry_run ? 'DRY RUN — submit is never clicked' : 'LIVE — applications are submitted'}
        </span>
        <span className="text-slate-500">
          Window {status.window} ({status.timezone}) ·{' '}
          {status.in_window ? <span className="text-emerald-600">open now</span> : <span>closed, opens {status.next_window_start ? new Date(status.next_window_start).toLocaleString() : '—'}</span>}
        </span>
        {status.current_job && (
          <span className="text-blue-600">Working on: {status.current_job.company} — {status.current_job.title}</span>
        )}
        {!status.current_job && status.state === 'running' && status.last_gate_reason && status.last_gate_reason !== 'ok' && (
          <span className="text-slate-400">Idle: {status.last_gate_reason}</span>
        )}
        {status.next_application_at && status.state === 'running' && (
          <span className="text-slate-400">Next not before {fmtDate(status.next_application_at)}</span>
        )}
      </div>
      <div className="flex gap-2">
        {status.state === 'stopped' && <button className="btn-success" disabled={busy} onClick={() => onAction('start')}>▶ Start</button>}
        {status.state === 'running' && <button className="btn-secondary" disabled={busy} onClick={() => onAction('pause')}>⏸ Pause</button>}
        {status.state === 'paused' && <button className="btn-success" disabled={busy} onClick={() => onAction('resume')}>▶ Resume</button>}
        {status.state !== 'stopped' && <button className="btn-secondary" disabled={busy} onClick={() => onAction('stop')}>■ Stop</button>}
      </div>
    </div>
  )
}

export function JobDetail({ jobId, onClose, onChanged }) {
  const [job, setJob] = useState(null)
  const notify = useToast()
  useEffect(() => {
    if (jobId) api.get(`/api/jobs/${jobId}`).then(setJob)
    else setJob(null)
  }, [jobId])
  const act = async (fn, msg) => {
    try { await fn(); notify(msg); onChanged?.(); onClose() } catch (e) { notify(e.message, 'error') }
  }
  return (
    <Modal open={!!jobId} onClose={onClose} title={job ? `${job.company} — ${job.title || '(untitled)'}` : 'Loading…'} wide>
      {job && (
        <div className="space-y-5 text-sm">
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={job.status} />
            <span className="text-slate-500">{job.status_reason}</span>
          </div>
          <div className="flex flex-wrap gap-2">
            <a className="btn-secondary" href={job.url} target="_blank" rel="noreferrer">Open job posting ↗</a>
            {['failed', 'manual_action_needed', 'needs_review', 'skipped', 'dry_run_complete'].includes(job.status) && (
              <button className="btn-secondary" onClick={() => act(() => api.post(`/api/jobs/${job.id}/requeue`), 'Re-queued')}>Re-queue</button>
            )}
            {job.status === 'manual_action_needed' && (
              <button className="btn-success" onClick={() => act(() => api.post(`/api/jobs/${job.id}/mark?status=applied`), 'Marked as applied')}>I finished it manually</button>
            )}
            {!['applied', 'skipped_blocked', 'in_progress'].includes(job.status) && (
              <button className="btn-secondary" onClick={() => act(() => api.post(`/api/jobs/${job.id}/mark?status=skipped`), 'Skipped')}>Skip</button>
            )}
          </div>
          {job.screenshots?.length > 0 && (
            <div>
              <h3 className="mb-2 font-semibold">Screenshots</h3>
              <div className="flex flex-wrap gap-3">
                {job.screenshots.map((s) => (
                  <a key={s.file} href={`/screenshots/${s.file}`} target="_blank" rel="noreferrer" className="block w-40">
                    <img src={`/screenshots/${s.file}`} className="h-28 w-40 rounded border object-cover object-top" />
                    <div className="mt-1 text-xs text-slate-500">{s.stage}</div>
                  </a>
                ))}
              </div>
            </div>
          )}
          {job.filled_fields?.length > 0 && (
            <div>
              <h3 className="mb-2 font-semibold">Fields filled</h3>
              <table className="w-full">
                <tbody>
                  {job.filled_fields.map((f, i) => (
                    <tr key={i} className="border-t border-slate-100">
                      <td className="td w-1/2">{f.question}</td>
                      <td className="td">{String(f.value)}</td>
                      <td className="td text-xs text-slate-400">{f.source}</td>
                      <td className="td">{f.ok ? '✓' : <span className="text-rose-600" title={f.error}>✗</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div>
            <h3 className="mb-2 font-semibold">Activity</h3>
            <div className="max-h-72 overflow-y-auto rounded border border-slate-100">
              {job.logs.map((l, i) => (
                <div key={i} className="flex gap-3 border-b border-slate-50 px-3 py-1.5 text-xs">
                  <span className="shrink-0 text-slate-400">{fmtDate(l.ts)}</span>
                  <span className="shrink-0 font-medium text-slate-600">{l.action}</span>
                  <span className={l.level === 'WARNING' ? 'text-amber-700' : 'text-slate-600'}>{l.message}{l.details?.detail ? ` — ${l.details.detail}` : ''}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </Modal>
  )
}

export default function Dashboard() {
  const notify = useToast()
  const [status, setStatus] = useState(null)
  const [stats, setStats] = useState(null)
  const [jobs, setJobs] = useState({ total: 0, items: [] })
  const [filters, setFilters] = useState({ status: '', date_from: '', date_to: '', q: '' })
  const [page, setPage] = useState(0)
  const [busy, setBusy] = useState(false)
  const [detail, setDetail] = useState(null)
  const PAGE = 50

  const qs = () => {
    const p = new URLSearchParams()
    Object.entries(filters).forEach(([k, v]) => v && p.set(k, v))
    return p
  }
  const load = async () => {
    const p = qs()
    p.set('limit', PAGE)
    p.set('offset', page * PAGE)
    const [s, st, j] = await Promise.all([api.get('/api/worker/status'), api.get('/api/stats/today'), api.get(`/api/jobs?${p}`)])
    setStatus(s); setStats(st); setJobs(j)
  }
  useEffect(() => { load().catch((e) => notify(e.message, 'error')) }, [JSON.stringify(filters), page])
  useEffect(() => {
    const t = setInterval(() => load().catch(() => {}), 10000)
    return () => clearInterval(t)
  }, [JSON.stringify(filters), page])

  const action = async (a) => {
    setBusy(true)
    try { setStatus(await api.post(`/api/worker/${a}`)); notify(`Worker: ${a}`) } catch (e) { notify(e.message, 'error') }
    setBusy(false)
  }
  const discover = async () => {
    setBusy(true)
    try {
      const r = await api.post('/api/discovery/run')
      notify(r.error ? `Discovery error: ${r.error}` : `Discovery: ${r.found} found, ${r.queued} queued, ${r.blocked} blocked, ${r.duplicate} duplicates${r.errors?.length ? `, ${r.errors.length} errors` : ''}`, r.error ? 'error' : 'info')
      load()
    } catch (e) { notify(e.message, 'error') }
    setBusy(false)
  }
  const setF = (k, v) => { setPage(0); setFilters({ ...filters, [k]: v }) }

  return (
    <div>
      <PageHeader title="Dashboard" subtitle="Today's activity and every job JobPilot has seen.">
        <button className="btn-secondary" disabled={busy} onClick={discover}>🔎 Discover now</button>
        <a className="btn-secondary" href={`/api/jobs/export.csv?${qs()}`}>⬇ Export CSV</a>
      </PageHeader>

      <WorkerBar status={status} onAction={action} busy={busy} />

      {stats && (
        <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
          <Stat label="Applied today" value={stats.applied} tone="text-emerald-600" />
          <Stat label="Dry runs today" value={stats.dry_run} tone="text-teal-600" />
          <Stat label="Blocked today" value={stats.skipped_blocked} tone="text-rose-600" />
          <Stat label="Needs review" value={stats.needs_review} tone="text-amber-600" to="/review" />
          <Stat label="Manual action" value={stats.manual_action} tone="text-orange-600" to="/review" />
          <Stat label="Failed today" value={stats.failed} tone="text-red-600" />
          <Stat label="Quota left" value={`${stats.remaining_quota}/${stats.daily_cap}`} />
        </div>
      )}

      <div className="card">
        <div className="flex flex-wrap items-end gap-3 border-b border-slate-100 p-4">
          <div>
            <span className="label">Status</span>
            <select className="input" value={filters.status} onChange={(e) => setF('status', e.target.value)}>
              <option value="">All</option>
              {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
            </select>
          </div>
          <div><span className="label">From</span><input type="date" className="input" value={filters.date_from} onChange={(e) => setF('date_from', e.target.value)} /></div>
          <div><span className="label">To</span><input type="date" className="input" value={filters.date_to} onChange={(e) => setF('date_to', e.target.value)} /></div>
          <div className="min-w-48 flex-1"><span className="label">Search</span><input className="input" placeholder="Company, title, location" value={filters.q} onChange={(e) => setF('q', e.target.value)} /></div>
          <div className="text-sm text-slate-500">{jobs.total} jobs</div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-slate-50">
              <tr>
                <th className="th">Company</th><th className="th">Title</th><th className="th">Location</th><th className="th">Source</th>
                <th className="th">Status</th><th className="th">Posted</th><th className="th">Updated</th><th className="th">Link</th><th className="th">Shot</th>
              </tr>
            </thead>
            <tbody>
              {jobs.items.map((j) => (
                <tr key={j.id} className="cursor-pointer border-t border-slate-100 hover:bg-slate-50" onClick={() => setDetail(j.id)}>
                  <td className="td font-medium">{j.company}</td>
                  <td className="td">{j.title}</td>
                  <td className="td text-slate-500">{j.location}{j.workplace_type ? ` · ${j.workplace_type}` : ''}</td>
                  <td className="td text-slate-500">{j.source}</td>
                  <td className="td"><StatusBadge status={j.status} /></td>
                  <td className="td whitespace-nowrap text-slate-700" title={j.posted_at ? 'Posted on the company job board' : 'The job board did not publish a date'}>{fmtPosted(j.posted_at)}</td>
                  <td className="td whitespace-nowrap text-slate-500">{fmtDate(j.finished_at || j.discovered_at)}</td>
                  <td className="td"><a className="text-indigo-600 hover:underline" href={j.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>open ↗</a></td>
                  <td className="td">
                    {j.screenshots?.length > 0 && (
                      <a className="text-indigo-600 hover:underline" href={`/screenshots/${j.screenshots[j.screenshots.length - 1].file}`} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>view</a>
                    )}
                  </td>
                </tr>
              ))}
              {jobs.items.length === 0 && (
                <tr><td className="td py-10 text-center text-slate-400" colSpan={8}>No jobs yet. Add company boards on “Search & Queue”, then click Discover now.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {jobs.total > PAGE && (
          <div className="flex items-center justify-end gap-2 border-t border-slate-100 p-3 text-sm">
            <button className="btn-secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</button>
            <span>Page {page + 1} / {Math.ceil(jobs.total / PAGE)}</span>
            <button className="btn-secondary" disabled={(page + 1) * PAGE >= jobs.total} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </div>
      <JobDetail jobId={detail} onClose={() => setDetail(null)} onChanged={load} />
    </div>
  )
}
